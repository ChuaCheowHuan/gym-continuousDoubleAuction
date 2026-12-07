"""Mode 3's opponent-pool hygiene: a behaviour fingerprint per bot, and the vetting that uses it.

Every bot plays `EPISODES` seeded episodes in the panel's training market (its first
validation edge regime, the dial market since panel version 5) in seat 0, beside the panel's
`mm_tight` and `momentum_fast`, one uniformly random seat (the reference) and the protocol's
two noise seats. Its fingerprint:

- `trade_rate`: trades per step; `maker_share`: the share of its fills that were passive;
- `pass`, `market`, `limit`, `cancel`: the share of steps it did each;
- `abs_position`: mean |position| over the episode, as a share of the seat's limit;
- `flow_4`, `flow_16`: the correlation of the side it traded (+1 buy, -1 sell, 0) with the mid's
  move over the next 4 and 16 steps: positive for a bot that trades ahead of moves, negative for
  one that trades into them.

A bot is **rejected** when the guard refuses it, it is disqualified (time budget, crash) or more
than 5% of its steps fall back, it never trades, it loses more than `max(2 x the random seat's
loss, LOSS_FLOOR)` (it gives money away), or it is within `DUPLICATE_DISTANCE` of a bot accepted
before it (the root-mean-square difference of the fingerprints' features). Accepted bots go into
the manifest that `curriculum.vetted_bots` reads.
"""

from __future__ import annotations

import datetime as _dt
import glob
import json
import math
import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import play
from cda_rsi.llm_agents import botguard, seats as seats_mod

EPISODES = 8
BASE_SEED = 20261207
LOSS_FLOOR = -0.002
DUPLICATE_DISTANCE = 0.05
FEATURES = (
    "trade_rate",
    "maker_share",
    "pass",
    "market",
    "limit",
    "cancel",
    "abs_position",
    "flow_4",
    "flow_16",
)
#: Seats 1-3 of every fingerprint episode; seat 3 is the reference for "gives money away".
COMPANIONS = ("mm_tight", "momentum_fast", "random")


def training_regime(panel: Mapping[str, Any]) -> Dict[str, Any]:
    regs = panel_mod.regimes(dict(panel), "validation")
    return next(r for r in regs if r.get("role", "edge") == "edge")


def _corr(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def fingerprint(
    seat: seats_mod.ExternalSeat,
    panel: Optional[Dict[str, Any]] = None,
    episodes: int = EPISODES,
    max_step: Optional[int] = None,
) -> Dict[str, Any]:
    """Play `seat` (with `trace` on) and return its fingerprint and returns."""
    panel = panel or panel_mod.load_panel()
    regime = training_regime(panel)
    env = panel_mod.env_for(panel, regime)
    if max_step is not None:
        env["max_step"] = int(max_step)
    opps = {o["name"]: o for o in panel["opponents"]}
    companions = [opps[n] for n in COMPANIONS] + panel_mod.noise_seats(panel)
    seat.trace_on = True
    returns, ref, rows, sides, moves4, moves16, abspos = [], [], [], [], [], [], []
    for e in range(int(episodes)):
        players = [seat] + [panel_mod.build_policy(s, False) for s in companions]
        rec = play.play_episode(
            env, players, BASE_SEED + e, float(panel["protocol"]["liquidation_haircut"])
        )
        rows.append(rec["seats"][0])
        returns.append(rec["seats"][0]["nav_return"])
        ref.append(rec["seats"][3]["nav_return"])
        tr = seat.trace
        mids = np.array([x[1] for x in tr], dtype=float)
        side = np.array([x[2] for x in tr], dtype=float)
        tick = float(env.get("tick_size", 1) or 1)
        for k, out in ((4, moves4), (16, moves16)):
            if len(mids) > k:
                out.append((side[:-k], (mids[k:] - mids[:-k]) / tick))
        sides.append(side)
        abspos.append(np.mean([abs(x[0]) for x in tr]) / seat.max_position if tr else 0.0)
    stats = seat.stats()
    steps = sum(r["steps"] for r in rows) or 1
    calls = max(1, stats["calls"])
    makers = [r["maker_share"] for r in rows if r["maker_share"] is not None]

    def flow(pairs):
        if not pairs:
            return 0.0
        return _corr(np.concatenate([p[0] for p in pairs]), np.concatenate([p[1] for p in pairs]))

    fp = {
        "trade_rate": float(sum(r["trades"] for r in rows) / steps),
        "maker_share": float(np.mean(makers)) if makers else 0.0,
        "pass": stats["pass"] / calls,
        "market": stats["market"] / calls,
        "limit": stats["limit"] / calls,
        "cancel": stats["cancel"] / calls,
        "abs_position": float(np.mean(abspos)),
        "flow_4": flow(moves4),
        "flow_16": flow(moves16),
    }
    return {
        "fingerprint": fp,
        "return_mean": float(np.mean(returns)),
        "returns": returns,
        "reference_return_mean": float(np.mean(ref)),
        "trades": int(sum(r["trades"] for r in rows)),
        "seat": {k: v for k, v in stats.items() if k != "identity"},
        "regime": regime["name"],
        "episodes": int(episodes),
    }


def distance(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    """Root-mean-square difference over `FEATURES` (trade rate clipped to 1)."""
    total = 0.0
    for k in FEATURES:
        x, y = float(a[k]), float(b[k])
        if k == "trade_rate":
            x, y = min(x, 1.0), min(y, 1.0)
        total += (x - y) ** 2
    return math.sqrt(total / len(FEATURES))


def family_of(source: str) -> str:
    for line in source.splitlines():
        line = line.strip().strip("\"'")
        if line.startswith("Family:"):
            return line.split(":", 1)[1].split(".")[0].strip()
    return "unknown"


def vet(
    paths: Sequence[str],
    panel: Optional[Dict[str, Any]] = None,
    episodes: int = EPISODES,
    max_step: Optional[int] = None,
    seat_factory=None,
) -> Dict[str, Any]:
    """Vet bots in the order given; returns the manifest document (`bots`, `rules`)."""
    panel = panel or panel_mod.load_panel()
    out: List[Dict[str, Any]] = []
    accepted: List[Dict[str, Any]] = []
    for path in paths:
        with open(path) as fh:
            source = fh.read()
        name = os.path.splitext(os.path.basename(path))[0]
        entry: Dict[str, Any] = {
            "name": name,
            "file": os.path.basename(path),
            "sha256": botguard.sha256(source),
            "family": family_of(source),
        }
        try:
            botguard.check(source)
        except botguard.BotRejected as exc:
            out.append(dict(entry, status="rejected", reason=f"guard: {exc}"))
            continue
        spec = {
            "name": name,
            "kind": "llm_bot",
            "params": {"path": path, "sha256": entry["sha256"]},
        }
        seat = seat_factory(spec) if seat_factory else seats_mod.build(spec, "eval")
        try:
            res = fingerprint(seat, panel, episodes, max_step)
        finally:
            seat.close()
        entry.update(res)
        st = res["seat"]
        loss_limit = min(2.0 * res["reference_return_mean"], LOSS_FLOOR)
        reason = None
        if st.get("disqualified"):
            reason = f"disqualified: {st['disqualified']}"
        elif st.get("invalid"):
            reason = f"{st['fallback_share']:.1%} of steps fell back"
        elif res["trades"] == 0:
            reason = "never trades"
        elif res["return_mean"] < loss_limit:
            reason = f"gives money away: mean return {res['return_mean']:.4%} < {loss_limit:.4%}"
        else:
            near = [(distance(res["fingerprint"], a["fingerprint"]), a["name"]) for a in accepted]
            if near and min(near)[0] < DUPLICATE_DISTANCE:
                d, other = min(near)
                reason = f"duplicate of {other} (distance {d:.3f})"
        entry["status"] = "rejected" if reason else "accepted"
        if reason:
            entry["reason"] = reason
        else:
            accepted.append(entry)
        out.append(entry)
    return {
        "manifest": 1,
        "vetted": _dt.date.today().isoformat(),
        "panel_version": panel.get("version"),
        "rules": {
            "episodes": int(episodes),
            "max_step": max_step,
            "loss_floor": LOSS_FLOOR,
            "duplicate_distance": DUPLICATE_DISTANCE,
            "companions": list(COMPANIONS),
            "features": list(FEATURES),
        },
        "bots": out,
    }


def bot_files(folder: str) -> List[str]:
    return sorted(glob.glob(os.path.join(folder, "*.py")))


def write(doc: Mapping[str, Any], path: str) -> None:
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=False, default=float)
        fh.write("\n")
