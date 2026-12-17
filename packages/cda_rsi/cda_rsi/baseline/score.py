"""Baseline scores: official records from the evaluator, and tuning on dataset seeds.

`panel_score` is the evaluator's own `score` on the validation split, with the baseline in the
candidate seat: the baselines are evaluator seats (Approval 1, given 2026-12-04), so the record
carries the evaluator's digest and `sanity_gate.decide` reads it like any candidate's. The oracle
reads the hidden fundamental; its record says `reads_hidden_state` and the gate never passes it.

`tune` chooses a rule's settings on the dataset's validation seeds (exogenous market, panel
opponents), never on panel cells, so the panel score is not tuned on itself.
"""

from __future__ import annotations

import itertools
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.baseline import dataset, episodes, rules
from cda_rsi.evaluator.stats import summary


def panel_score(candidate: Dict[str, Any], workers: int = 1) -> Dict[str, Any]:
    """The evaluator's official record of a baseline on the validation split."""
    from cda_rsi.evaluator.score import score as evaluator_score

    return evaluator_score(dict(candidate, name=rules.describe(candidate)), "validation", workers)


def _slim_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    params = dict(spec.get("params") or {})
    if isinstance(params.get("model"), dict):
        params["model"] = {"lambda": params["model"].get("lambda"), "fitted": True}
    return {"kind": spec["kind"], "params": params}


def versus_baselines(
    record: Dict[str, Any], workers: int = 1, cache: Optional[str] = None
) -> Dict[str, Any]:
    """`sanity_gate.decide` against passive and random (scored, or read from `cache`)."""
    from cda_rsi import sanity_gate

    base = sanity_gate.score_baselines(workers, cache)
    return sanity_gate.decide(record, base)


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
