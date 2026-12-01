"""The statistics a calibrated market must reproduce (plan §7.1.2): stylized facts of a book.

Each is a scalar computed from a `Series` (prices in ticks, sizes in contracts, one sample per
step), so a recorded day and a simulated episode are compared number for number. A statistic
that a series cannot define (a correlation of a constant, trade sizes with no trades) is `None`
and is left out of the comparison.

| Name | What it measures |
|---|---|
| `spread_mean`, `spread_p90` | the touch spread, ticks |
| `depth_k` (k = 1..5) | mean size at the k-th level a side, contracts (a missing level is 0) |
| `gap_mean` | mean distance between adjacent levels in the top five, ticks (a sparse book) |
| `add_k`, `cancel_k` (k = 1..3) | size added to and cancelled from the k-th level per step, from the change between samples at each price; a cancel is a fall not explained by trades at that price (needs trades) |
| `trade_rate`, `volume_rate` | trades and contracts per step (needs trades) |
| `trade_size_mean`, `trade_size_p90` | contracts per trade (needs trades) |
| `ret_std_h`, `ret_kurt_h` (h = 1, 10, 60) | the mid's change over h steps: standard deviation (ticks) and excess kurtosis |
| `absret_acf_1`, `absret_acf_10` | autocorrelation of the one-step absolute mid change (volatility clustering) |
| `ret_acf_1` | lag-one autocorrelation of the mid change (bid-ask bounce) |
| `ofi_corr_0`, `ofi_corr_1` | correlation of the touch's order-flow imbalance (Cont, Kukanov and Stoikov) with this step's and the next step's mid change |

These are the stylized facts LOB-Bench and Vyetrenko et al. use, cut to what an L2 feed with
trades can define.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.calibrate.series import Series

DEPTH_LEVELS = 5
FLOW_LEVELS = 3
HORIZONS = (1, 10, 60)
NEEDS_TRADES = [f"cancel_{k}" for k in range(1, FLOW_LEVELS + 1)] + [
    "trade_rate",
    "volume_rate",
    "trade_size_mean",
    "trade_size_p90",
]


def names() -> List[str]:
    out = ["spread_mean", "spread_p90"]
    out += [f"depth_{k}" for k in range(1, DEPTH_LEVELS + 1)]
    out += ["gap_mean"]
    out += [f"add_{k}" for k in range(1, FLOW_LEVELS + 1)]
    out += [f"cancel_{k}" for k in range(1, FLOW_LEVELS + 1)]
    out += ["trade_rate", "volume_rate", "trade_size_mean", "trade_size_p90"]
    for h in HORIZONS:
        out += [f"ret_std_{h}", f"ret_kurt_{h}"]
    out += ["absret_acf_1", "absret_acf_10", "ret_acf_1", "ofi_corr_0", "ofi_corr_1"]
    return out


def _f(x) -> Optional[float]:
    if x is None:
        return None
    x = float(x)
    return x if np.isfinite(x) else None


def _corr(a: np.ndarray, b: np.ndarray) -> Optional[float]:
    if a.size < 3 or np.std(a) == 0 or np.std(b) == 0:
        return None
    return _f(np.corrcoef(a, b)[0, 1])


def _kurt(x: np.ndarray) -> Optional[float]:
    if x.size < 4:
        return None
    s = x.std()
    if s == 0:
        return None
    return _f(np.mean(((x - x.mean()) / s) ** 4) - 3.0)


def _pairs(seg: np.ndarray, lag: int) -> np.ndarray:
    """Indices i with i + lag in the same segment (segments are contiguous runs)."""
    n = seg.size
    if n <= lag:
        return np.zeros(0, int)
    i = np.arange(n - lag)
    return i[seg[i] == seg[i + lag]]


def compute(s: Series) -> Dict[str, Optional[float]]:
    out: Dict[str, Optional[float]] = {k: None for k in names()}
    n = len(s)
    if n == 0:
        return out
    bb, ba = s.bid_px[:, 0], s.ask_px[:, 0]
    two = np.isfinite(bb) & np.isfinite(ba)
    spread = (ba - bb)[two]
    if spread.size:
        out["spread_mean"] = _f(spread.mean())
        out["spread_p90"] = _f(np.percentile(spread, 90))

    # Depth by level position, a missing level as 0, over samples where the side exists.
    for k in range(1, DEPTH_LEVELS + 1):
        vals = []
        for px, sz in ((s.bid_px, s.bid_sz), (s.ask_px, s.ask_sz)):
            have = np.isfinite(px[:, 0])
            if k <= px.shape[1]:
                col = np.where(np.isfinite(sz[:, k - 1]), sz[:, k - 1], 0.0)
            else:
                col = np.zeros(n)
            vals.append(col[have])
        allv = np.concatenate(vals)
        out[f"depth_{k}"] = _f(allv.mean()) if allv.size else None
    gaps = []
    top = min(DEPTH_LEVELS, s.levels)
    for px in (s.bid_px, s.ask_px):
        d = np.abs(np.diff(px[:, :top], axis=1))
        gaps.append(d[np.isfinite(d)])
    g = np.concatenate(gaps)
    out["gap_mean"] = _f(g.mean()) if g.size else None

    out.update(_flow(s))

    if s.has_trades:
        out["trade_rate"] = _f(s.trade_i.size / n)
        out["volume_rate"] = _f(s.trade_sz.sum() / n)
        if s.trade_sz.size:
            out["trade_size_mean"] = _f(s.trade_sz.mean())
            out["trade_size_p90"] = _f(np.percentile(s.trade_sz, 90))

    mid = np.where(two, (bb + ba) / 2.0, np.nan)
    seg = np.where(two, s.segment, -1 - np.arange(n))  # a sample with no mid joins nothing
    for h in HORIZONS:
        i = _pairs(seg, h)
        r = mid[i + h] - mid[i]
        if r.size >= 2:
            out[f"ret_std_{h}"] = _f(r.std())
            out[f"ret_kurt_{h}"] = _kurt(r)
    i1 = _pairs(seg, 1)
    r1 = np.full(n, np.nan)
    r1[i1 + 1] = mid[i1 + 1] - mid[i1]  # r1[j]: the change into sample j
    for lag, name, f in ((1, "ret_acf_1", None), (1, "absret_acf_1", np.abs)):
        a, b = _lagged(r1, seg, lag)
        out[name] = _corr(f(a), f(b)) if f else _corr(a, b)
    a, b = _lagged(r1, seg, 10)
    out["absret_acf_10"] = _corr(np.abs(a), np.abs(b))

    ofi = _ofi(s, two, i1)
    a, b = ofi[np.isfinite(ofi) & np.isfinite(r1)], r1[np.isfinite(ofi) & np.isfinite(r1)]
    out["ofi_corr_0"] = _corr(a, b)
    x, y = _lagged_two(ofi, r1, seg, 1)
    out["ofi_corr_1"] = _corr(x, y)
    return out


def _lagged(x: np.ndarray, seg: np.ndarray, lag: int):
    i = _pairs(seg, lag)
    a, b = x[i], x[i + lag]
    ok = np.isfinite(a) & np.isfinite(b)
    return a[ok], b[ok]


def _lagged_two(x: np.ndarray, y: np.ndarray, seg: np.ndarray, lag: int):
    i = _pairs(seg, lag)
    a, b = x[i], y[i + lag]
    ok = np.isfinite(a) & np.isfinite(b)
    return a[ok], b[ok]


def _ofi(s: Series, two: np.ndarray, i1: np.ndarray) -> np.ndarray:
    """Cont-Kukanov-Stoikov order-flow imbalance at the touch, into each sample."""
    out = np.full(len(s), np.nan)
    p, c = i1, i1 + 1
    ok = two[p] & two[c]
    p, c = p[ok], c[ok]
    pb, cb = s.bid_px[p, 0], s.bid_px[c, 0]
    pa, ca = s.ask_px[p, 0], s.ask_px[c, 0]
    qb_p, qb_c = s.bid_sz[p, 0], s.bid_sz[c, 0]
    qa_p, qa_c = s.ask_sz[p, 0], s.ask_sz[c, 0]
    e = (cb >= pb) * qb_c - (cb <= pb) * qb_p - (ca <= pa) * qa_c + (ca >= pa) * qa_p
    out[c] = e
    return out


def _flow(s: Series) -> Dict[str, Optional[float]]:
    """Added and cancelled size per step by level position, from consecutive samples."""
    add = np.zeros(FLOW_LEVELS)
    cancel = np.zeros(FLOW_LEVELS)
    pairs = _pairs(s.segment, 1)
    if pairs.size == 0:
        return {}
    traded: Dict[int, Dict[tuple, float]] = {}
    if s.has_trades:
        for i, px, sz, sign in zip(s.trade_i, s.trade_px, s.trade_sz, s.trade_sign):
            # A buyer takes the ask; a seller hits the bid.
            side = "ask" if sign > 0 else "bid"
            key = (side, round(float(px), 6))
            d = traded.setdefault(int(i), {})
            d[key] = d.get(key, 0.0) + float(sz)
    for i in pairs:
        j = i + 1
        for side, px, sz in (("bid", s.bid_px, s.bid_sz), ("ask", s.ask_px, s.ask_sz)):
            prev = _level_map(px[i], sz[i])
            cur = _level_map(px[j], sz[j])
            if not prev or not cur:
                continue
            # Only prices inside both samples' visible range are known in both.
            dk = _depth_key(side)
            far = min(max(dk(p) for p in prev), max(dk(p) for p in cur))
            known = [p for p in set(prev) | set(cur) if dk(p) <= far]
            rank_cur = _ranks(cur, side)
            rank_prev = _ranks(prev, side)
            t = traded.get(int(j), {})
            for p in known:
                k = rank_cur.get(p, rank_prev.get(p))
                if k is None or k >= FLOW_LEVELS:
                    continue
                delta = cur.get(p, 0.0) - prev.get(p, 0.0)
                if delta > 0:
                    add[k] += delta
                elif delta < 0:
                    cancel[k] += max(-delta - t.get((side, round(p, 6)), 0.0), 0.0)
    steps = float(pairs.size)
    out: Dict[str, Optional[float]] = {}
    for k in range(FLOW_LEVELS):
        out[f"add_{k + 1}"] = _f(add[k] / steps)
        out[f"cancel_{k + 1}"] = _f(cancel[k] / steps) if s.has_trades else None
    return out


def _level_map(px: np.ndarray, sz: np.ndarray) -> Dict[float, float]:
    ok = np.isfinite(px) & np.isfinite(sz)
    return {round(float(p), 6): float(q) for p, q in zip(px[ok], sz[ok])}


def _depth_key(side: str):
    """Distance from the touch grows with this key: bids go down, asks go up."""
    return (lambda p: -p) if side == "bid" else (lambda p: p)


def _ranks(levels: Dict[float, float], side: str) -> Dict[float, int]:
    order = sorted(levels, key=_depth_key(side))
    return {p: i for i, p in enumerate(order)}


def mean_stats(rows: Sequence[Dict[str, Optional[float]]]) -> Dict[str, Optional[float]]:
    """Per statistic, the mean of the rows that define it (episodes of one simulation)."""
    out: Dict[str, Optional[float]] = {}
    for k in names():
        vals = [r[k] for r in rows if r.get(k) is not None]
        out[k] = float(np.mean(vals)) if vals else None
    return out


__all__ = [
    "DEPTH_LEVELS",
    "FLOW_LEVELS",
    "HORIZONS",
    "NEEDS_TRADES",
    "compute",
    "mean_stats",
    "names",
]
