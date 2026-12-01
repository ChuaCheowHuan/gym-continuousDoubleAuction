"""Market states of a shadow window, for per-state reports and live feedback (plan §7.1.4).

A window is cut into fixed blocks of `block_s` seconds of decisions. Each block gets three
features from the book the shadow runner saw at its decisions:

- `vol`: the standard deviation of the log mid change from one decision to the next;
- `spread`: the mean quoted spread, relative to the mid;
- `trend`: the efficiency ratio of the mid, |net move| / sum of |moves| (1 is a straight line,
  near 0 a mid that goes back and forth).

Each feature is split at a threshold, by default its median over the window's blocks, so a
block is `quiet` or `volatile`, `tight` or `wide`, `reverting` or `trending`, and its state is
the three words joined, such as `volatile-wide-trending`. A block with fewer than three
decisions, or a mid that never moved, has no state. The thresholds are written into the report,
so a later window can be labelled with the same cuts.

A lane's return in a state is the sum, over the blocks in that state, of its NAV change from
the block's first decision to the next block's first decision, over the capital: the blocks
partition the window, so the per-state returns add up to the lane's marked return.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

FEATURES = ("vol", "spread", "trend")
WORDS = {
    "vol": ("quiet", "volatile"),
    "spread": ("tight", "wide"),
    "trend": ("reverting", "trending"),
}
MIN_DECISIONS = 3


def blocks(points: Sequence[Tuple[int, float, float]], block_s: float) -> List[Dict[str, Any]]:
    """`[(t_ns, mid, spread)]` per decision -> blocks of `block_s` seconds with their features.

    Each block holds decision indices `[i0, i1)` and the time span `[t0, t1)`; `t1` is the next
    block's start (the last block ends `block_s` after it starts).
    """
    if not points:
        return []
    step = int(block_s * 1e9)
    if step <= 0:
        raise ValueError("block_s must be positive")
    t_start = points[0][0]
    out: List[Dict[str, Any]] = []
    i0 = 0
    for i in range(1, len(points) + 1):
        if (
            i < len(points)
            and (points[i][0] - t_start) // step == (points[i0][0] - t_start) // step
        ):
            continue
        k = (points[i0][0] - t_start) // step
        out.append(_block(points, i0, i, t_start + k * step, t_start + (k + 1) * step))
        i0 = i
    for a, b in zip(out, out[1:]):
        a["t1"] = b["t0"]
    return out


def _block(points, i0: int, i1: int, t0: int, t1: int) -> Dict[str, Any]:
    mids = np.asarray([p[1] for p in points[i0:i1]], float)
    spreads = np.asarray([p[2] for p in points[i0:i1]], float)
    feats: Dict[str, Optional[float]] = {"vol": None, "spread": None, "trend": None}
    if mids.size >= MIN_DECISIONS and np.all(mids > 0):
        r = np.diff(np.log(mids))
        moved = float(np.abs(r).sum())
        feats["vol"] = float(r.std())
        feats["spread"] = float(np.mean(spreads / mids))
        feats["trend"] = abs(float(r.sum())) / moved if moved > 0 else None
    return {"t0": int(t0), "t1": int(t1), "i0": int(i0), "i1": int(i1), **feats}


def thresholds(bl: Sequence[Mapping[str, Any]]) -> Dict[str, Optional[float]]:
    """Each feature's median over the blocks where it is defined."""
    out: Dict[str, Optional[float]] = {}
    for f in FEATURES:
        vals = [b[f] for b in bl if b.get(f) is not None]
        out[f] = float(np.median(vals)) if vals else None
    return out


def label(b: Mapping[str, Any], cuts: Mapping[str, Optional[float]]) -> Optional[str]:
    words = []
    for f in FEATURES:
        v, c = b.get(f), cuts.get(f)
        if v is None or c is None:
            return None
        words.append(WORDS[f][1] if v > c else WORDS[f][0])
    return "-".join(words)


def label_all(
    bl: List[Dict[str, Any]], cuts: Optional[Mapping[str, Optional[float]]] = None
) -> Dict[str, Optional[float]]:
    """Label every block in place (`state`); return the thresholds used."""
    cuts = dict(cuts) if cuts is not None else thresholds(bl)
    for b in bl:
        b["state"] = label(b, cuts)
    return cuts


def lane_returns(
    navs: Sequence[Tuple[int, float]], bl: Sequence[Mapping[str, Any]], capital: float
) -> Dict[str, Dict[str, float]]:
    """{state: {"return", "decisions", "blocks"}} of one lane; `navs` are one per decision."""
    out: Dict[str, Dict[str, float]] = {}
    n = len(navs)
    if n == 0:
        return out
    for b in bl:
        if b.get("state") is None:
            continue
        a = navs[min(b["i0"], n - 1)][1]
        z = navs[min(b["i1"], n - 1)][1]
        e = out.setdefault(b["state"], {"return": 0.0, "decisions": 0, "blocks": 0})
        e["return"] += (z - a) / capital
        e["decisions"] += b["i1"] - b["i0"]
        e["blocks"] += 1
    return out


def intervals(bl: Sequence[Mapping[str, Any]]) -> Dict[str, List[Tuple[int, int]]]:
    """{state: [(t0, t1)]}, adjacent blocks of one state merged."""
    out: Dict[str, List[Tuple[int, int]]] = {}
    for b in bl:
        s = b.get("state")
        if s is None:
            continue
        runs = out.setdefault(s, [])
        if runs and runs[-1][1] == b["t0"]:
            runs[-1] = (runs[-1][0], b["t1"])
        else:
            runs.append((b["t0"], b["t1"]))
    return out


def complement(
    keep: Sequence[Tuple[int, int]], start: int = 0, end: int = 2**63 - 1
) -> List[Tuple[int, int]]:
    """The spans of `[start, end)` outside `keep` (sorted, non-overlapping)."""
    out, t = [], start
    for a, b in sorted(keep):
        if a > t:
            out.append((t, a))
        t = max(t, b)
    if t < end:
        out.append((t, end))
    return out


def summary(
    points: Sequence[Tuple[int, float, float]],
    lane_navs: Mapping[str, Sequence[Tuple[int, float]]],
    capital: float,
    block_s: float,
    cuts: Optional[Mapping[str, Optional[float]]] = None,
) -> Dict[str, Any]:
    """The report's `states` section: thresholds, each state's share, per-lane returns, and
    the state intervals (what live feedback cuts the recording with)."""
    bl = blocks(points, block_s)
    used = label_all(bl, cuts)
    labelled = [b for b in bl if b["state"] is not None]
    total = sum(b["i1"] - b["i0"] for b in labelled) or 1
    share: Dict[str, float] = {}
    for b in labelled:
        share[b["state"]] = share.get(b["state"], 0.0) + (b["i1"] - b["i0"]) / total
    return {
        "block_s": float(block_s),
        "thresholds": used,
        "blocks": len(bl),
        "unlabelled_blocks": len(bl) - len(labelled),
        "share": dict(sorted(share.items())),
        "lanes": {k: lane_returns(v, bl, capital) for k, v in lane_navs.items()},
        "intervals": {k: [list(x) for x in v] for k, v in sorted(intervals(bl).items())},
    }


def all_states() -> List[str]:
    out = [""]
    for f in FEATURES:
        out = [f"{p}-{w}" if p else w for p in out for w in WORDS[f]]
    return out


__all__ = [
    "FEATURES",
    "WORDS",
    "all_states",
    "blocks",
    "complement",
    "intervals",
    "label",
    "label_all",
    "lane_returns",
    "summary",
    "thresholds",
]
