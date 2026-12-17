"""Stress a frozen candidate against the adversaries, with conduct checks on its own orders."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import stats
from cda_rsi.stress import adversaries
from cda_rsi.stress.episode import play_logged


def _one(task: Dict[str, Any]) -> Dict[str, Any]:
    seats = []
    for s in task["seats"]:
        if s["kind"] in adversaries.ADVERSARIES:
            seats.append(adversaries.build(s["kind"], s.get("params")))
        else:
            seats.append(panel_mod.build_policy(s, task["deterministic"]))
    rec = play_logged(task["env"], seats, task["seed"], task["haircut"])
    rec["labels"] = task["labels"]
    return rec


def tasks(
    candidate: Mapping[str, Any],
    kinds: Sequence[str] = tuple(adversaries.ADVERSARIES),
    episodes: int = 4,
    env_overrides: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    panel = panel_mod.load_panel()
    proto = panel["protocol"]
    n = int(proto["num_agents"])
    env = regimes_mod.merge(
        proto["env"], env_overrides or regimes_mod.env_overrides(regimes_mod.base())
    )
    out = []
    for kind in kinds:
        for e in range(int(episodes)):
            seat = e % n
            seats: List[Dict[str, Any]] = [{"name": kind, "kind": kind}] * n
            seats[seat] = dict(candidate)
            out.append(
                {
                    "env": env,
                    "seats": seats + panel_mod.noise_seats(panel),
                    "seed": panel_mod.cell_seed(proto["base_seed"], "stress", kind, episode=e),
                    "deterministic": bool(proto.get("deterministic", False)),
                    "haircut": float(proto["liquidation_haircut"]),
                    "labels": {"adversary": kind, "episode": e, "candidate_seat": seat},
                }
            )
    return out


def run_tasks(ts: List[Dict[str, Any]], workers: int = 1) -> List[Dict[str, Any]]:
    if workers <= 1:
        return [_one(t) for t in ts]
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(workers, initializer=panel_mod._init_worker) as pool:
        return pool.map(_one, ts, chunksize=1)


def summarise(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by: Dict[str, Dict[str, list]] = {}
    hits = 0
    for r in records:
        lab = r["labels"]
        seat = r["seats"][lab["candidate_seat"]]
        d = by.setdefault(lab["adversary"], {"ret": [], "flags": [], "adv_flags": [], "m10": []})
        d["ret"].append(seat["nav_return"])
        d["flags"] += seat["conduct"]["flags"]
        other = next(s for s in r["seats"] if s["seat"] != lab["candidate_seat"])
        d["adv_flags"] += other["conduct"]["flags"]
        if seat["markouts"].get("10") is not None:
            d["m10"].append(seat["markouts"]["10"])
        hits += sum(int(v) for v in r["invariants"]["hits"].values())
    out = {}
    for kind, d in sorted(by.items()):
        out[kind] = dict(
            stats.summary(d["ret"]),
            candidate_conduct_flags=sorted(set(d["flags"])),
            adversary_conduct_flags=sorted(set(d["adv_flags"])),
            markout_10=float(np.mean(d["m10"])) if d["m10"] else None,
        )
    flagged = sorted({f for v in out.values() for f in v["candidate_conduct_flags"]})
    return {
        "adversaries": out,
        "worst": min((v["mean"] for v in out.values() if v["mean"] is not None), default=None),
        "candidate_conduct_flags": flagged,
        "conduct_ok": not flagged,
        "invariant_hits": hits,
    }
