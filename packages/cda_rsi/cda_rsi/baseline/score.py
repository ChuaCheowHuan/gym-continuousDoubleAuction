"""Unofficial scores: a baseline in the panel's validation cells, and tuning on dataset seeds.

`panel_score` plays exactly the tasks the evaluator's `score` would (same cells, seeds, seat
rotation, noise seats, haircut) with the baseline in the candidate seat, and aggregates them the
same way, so `sanity_gate.decide` can compare the record with the cached passive and random
baselines. It is marked `"unofficial": true`: the evaluator does not know these seats, so the
record cannot open the gate or be cited as an evaluator score (Approval 1, not given). The
evaluator's files are only read; `freeze.verify` still runs, so a record carries the digest of
the evaluator whose cells it played.

`tune` chooses a rule's settings on the dataset's validation seeds (exogenous market, panel
opponents), never on panel cells, so the panel score is not tuned on itself.
"""

from __future__ import annotations

import itertools
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.baseline import dataset, episodes, rules
from cda_rsi.evaluator.stats import summary

ACTIVITY = ("pass_fraction", "trades")


def panel_tasks(candidate: Dict[str, Any], split: str = "validation") -> List[Dict[str, Any]]:
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.evaluator.score import tasks_for

    if split != "validation":
        raise ValueError(
            "unofficial scores use the validation split only (the test split is sealed)"
        )
    placeholder = {"name": "candidate", "kind": "idle"}
    tasks = tasks_for(placeholder, panel_mod.load_panel(), split)
    for t in tasks:
        t["seats"][t["labels"]["candidate_seat"]] = candidate
    return tasks


def aggregate(records: Sequence[Dict[str, Any]], candidate: Dict[str, Any], digest) -> Dict:
    """The evaluator's record shape (cells, score, status) from played tasks."""
    cells: Dict[tuple, List[dict]] = {}
    hits = 0
    for rec in records:
        lab = rec["labels"]
        cells.setdefault((lab["opponent"], lab["regime"]), []).append(
            rec["seats"][lab["candidate_seat"]]
        )
        hits += sum(rec["invariants"]["hits"].values())
    rows = []
    for (opp, reg), seats in cells.items():
        rets = [s["nav_return"] for s in seats]
        row = {
            "opponent": opp,
            "regime": reg,
            **{f"return_{k}": v for k, v in summary(rets).items()},
            "marked_return_mean": float(np.mean([s["marked_return"] for s in seats])),
        }
        for k in ACTIVITY:
            row[k] = float(np.mean([s[k] for s in seats]))
        rows.append(row)
    means = [c["return_mean"] for c in rows]
    return {
        "unofficial": True,
        "evaluator": {"digest": digest},
        "candidate": {"name": rules.describe(candidate), **_slim_spec(candidate)},
        "split": "validation",
        "status": "ok" if hits == 0 else "rejected",
        "score": float(np.mean(means)) if means else None,
        "score_sem": summary([s["nav_return"] for v in cells.values() for s in v])["sem"],
        "marked_score": float(np.mean([c["marked_return_mean"] for c in rows])) if rows else None,
        "episodes": sum(len(v) for v in cells.values()),
        "invariant_hits": hits,
        "cells": rows,
    }


def _slim_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    params = dict(spec.get("params") or {})
    if isinstance(params.get("model"), dict):
        params["model"] = {"lambda": params["model"].get("lambda"), "fitted": True}
    return {"kind": spec["kind"], "params": params}


def panel_score(candidate: Dict[str, Any], workers: int = 1) -> Dict[str, Any]:
    from cda_rsi.evaluator import freeze

    digest = freeze.verify()
    return aggregate(episodes.run_all(panel_tasks(candidate), workers), candidate, digest)


def versus_baselines(
    record: Dict[str, Any], workers: int = 1, cache: Optional[str] = None
) -> Dict[str, Any]:
    """`sanity_gate.decide` against passive and random (scored, or read from `cache`)."""
    from cda_rsi import sanity_gate

    base = sanity_gate.score_baselines(workers, cache)
    out = sanity_gate.decide(record, base)
    out["unofficial"] = True
    return out


def grid(space: Dict[str, Sequence[Any]]) -> List[Dict[str, Any]]:
    keys = sorted(space)
    return [dict(zip(keys, vals)) for vals in itertools.product(*(space[k] for k in keys))]


def tune(
    kind: str,
    space: Dict[str, Sequence[Any]],
    seeds: Sequence[int],
    fixed: Optional[Dict[str, Any]] = None,
    steps: Optional[int] = None,
    workers: int = 1,
) -> Dict[str, Any]:
    """Each point of `space` on `seeds` (seat 0, exogenous market); the best mean return wins.

    Passive earns exactly 0 in a settled market (no trades, no fees), so the mean return is
    already the paired difference against passive.
    """
    env = episodes.exo_env(steps)
    opps = episodes.validation_opponents()
    trials = []
    for point in grid(space):
        cand = rules.spec(kind, **(fixed or {}), **point)
        tasks = [
            {
                "env": env,
                "seats": episodes.panel_seats(cand, opps[i % len(opps)]),
                "seed": int(s),
                "labels": {"seat": 0},
            }
            for i, s in enumerate(seeds)
        ]
        recs = episodes.run_all(tasks, workers)
        rets = [r["seats"][0]["nav_return"] for r in recs]
        trials.append(
            {
                "params": point,
                **summary(rets),
                "trades": float(np.mean([r["seats"][0]["trades"] for r in recs])),
            }
        )
    best = max(trials, key=lambda t: t["mean"])
    return {
        "kind": kind,
        "fixed": _slim_spec({"kind": kind, "params": fixed})["params"],
        "trials": trials,
        "best": best,
    }


def dataset_validation_seeds(n_seeds: int) -> List[int]:
    return dataset.split_seeds(n_seeds)["validation"]
