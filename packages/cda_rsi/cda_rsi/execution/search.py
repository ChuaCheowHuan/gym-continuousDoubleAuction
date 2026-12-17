"""Search φ with the alpha frozen (plan §7.1.5): CMA-ES over the unit cube, resumable.

Nothing trains, so one evaluation is one evaluator call plus a risk pass
(`objective.evaluate`). The search:

1. evaluates the bare alpha (no overlay) and the default φ (`overlay.DEFAULT`, Phase 6's
   hand-set limits), for the report;
2. runs CMA-ES (the `cma` package, `pip install -e 'cda_rsi[calibrate]'`) from the default
   φ's point over the searched keys, in generations of `popsize`, until `budget` evaluations;
   or `method="random"`, uniform draws, which needs no package (a smoke run, a baseline);
3. keeps the best feasible φ. An infeasible φ costs CMA-ES the worst loss seen plus one.

Every evaluation is appended to `evals.jsonl` under the run directory, keyed by generation and
index. CMA-ES with the same seed asks the same points after the same answers, so a resumed run
replays the file, re-asks, and only evaluates what is missing.
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.execution import overlay as overlay_mod
from cda_rsi.learner import common

EVALS = "evals.jsonl"
META = "meta.json"

#: Searched by default: every key but the volatility window (its estimator's length).
SEARCH_KEYS: List[str] = [k for k in overlay_mod.SPACE if k != "vol_window"]

DEFAULTS: Dict[str, Any] = {
    "budget": 200,
    "popsize": 10,
    "sigma0": 0.25,
    "seed": 0,
    "method": "cma",
}


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    unknown = set(overrides or {}) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"unknown search settings {sorted(unknown)}")
    out = dict(DEFAULTS, **(overrides or {}))
    if out["method"] not in ("cma", "random"):
        raise ValueError("method is 'cma' or 'random'")
    return out


def load_evals(run: str) -> List[Dict[str, Any]]:
    path = os.path.join(run, EVALS)
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _append(run: str, row: Mapping[str, Any]) -> None:
    os.makedirs(run, exist_ok=True)
    with open(os.path.join(run, EVALS), "a") as fh:
        fh.write(json.dumps(row, default=float) + "\n")


def best(evals: Sequence[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """The feasible searched evaluation with the highest objective (ties: the earliest)."""
    ok = [e for e in evals if e["result"]["feasible"] and e["kind"] == "search"]
    if not ok:
        return None
    return dict(max(ok, key=lambda e: (e["result"]["objective"], -e["n"])))


def run(
    run_dir: str,
    evaluate_fn: Callable[[Optional[Dict[str, Any]]], Dict[str, Any]],
    keys: Sequence[str] = SEARCH_KEYS,
    fixed: Optional[Mapping[str, Any]] = None,
    cfg: Optional[Mapping[str, Any]] = None,
    meta: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Search φ. `evaluate_fn(phi)` returns `objective.evaluate`'s record (`phi=None`: the bare
    alpha). `fixed` holds the keys not searched (over `overlay.DEFAULT`)."""
    cfg = settings(cfg)
    keys = list(keys)
    unknown = set(keys) - set(overlay_mod.SPACE)
    if unknown:
        raise KeyError(f"unknown overlay keys {sorted(unknown)}")
    base = overlay_mod.validate(fixed)
    info = {"keys": keys, "fixed": base, "search": cfg, **dict(meta or {})}
    old = common.read_json(os.path.join(run_dir, META))
    if old is not None:
        # A resumed run may raise its budget; everything else must match.
        same = {k: info[k] for k in ("keys", "fixed")}
        same["search"] = {k: v for k, v in cfg.items() if k != "budget"}
        was = {k: old.get(k) for k in ("keys", "fixed")}
        was["search"] = {k: v for k, v in (old.get("search") or {}).items() if k != "budget"}
        for k in same:
            if was[k] != same[k]:
                raise ValueError(f"{run_dir} was started with another {k}: use a new directory")
    common.write_json(info, os.path.join(run_dir, META))

    done = {(e["kind"], e["gen"], e["i"]): e for e in load_evals(run_dir)}
    n = len(done)

    def get(kind: str, gen: int, i: int, phi: Optional[Dict[str, Any]], x=None):
        nonlocal n
        key = (kind, gen, i)
        if key in done:
            return done[key]
        res = evaluate_fn(phi)
        row = {
            "n": n,
            "kind": kind,
            "gen": gen,
            "i": i,
            "phi": phi,
            "x": None if x is None else [float(v) for v in x],
            "result": res,
        }
        n += 1
        _append(run_dir, row)
        done[key] = row
        print(
            f"[{kind} g{gen} #{i}] objective={res['objective']} score={res['score']}"
            + ("" if res["feasible"] else f" infeasible: {res['infeasible_because']}"),
            flush=True,
        )
        return row

    get("alpha", -1, 0, None)
    default_row = get("default", -1, 1, dict(base))
    budget = int(cfg["budget"])
    searched = lambda: sum(1 for e in done.values() if e["kind"] == "search")  # noqa: E731

    if cfg["method"] == "random":
        rng = common.rng(int(cfg["seed"]), "p5c-random")
        i = 0
        while searched() < budget:
            x = rng.uniform(0.0, 1.0, len(keys))
            get("search", 0, i, overlay_mod.decode(x, keys, base), x)
            i += 1
    else:
        import cma

        x0 = overlay_mod.encode(base, keys)
        es = cma.CMAEvolutionStrategy(
            list(np.clip(x0, 0.0, 1.0)),
            float(cfg["sigma0"]),
            {
                "seed": int(cfg["seed"]) + 1,  # cma treats 0 as "draw a seed"
                "bounds": [0.0, 1.0],
                "popsize": int(cfg["popsize"]),
                "verbose": -9,
            },
        )
        gen = 0
        worst = None
        while searched() < budget:
            xs = es.ask()
            losses = []
            for i, x in enumerate(xs):
                if searched() >= budget and ("search", gen, i) not in done:
                    break
                row = get("search", gen, i, overlay_mod.decode(x, keys, base), x)
                obj = row["result"]["objective"]
                if obj is not None:
                    worst = -obj if worst is None else max(worst, -obj)
                losses.append(None if obj is None else -obj)
            if len(losses) < len(xs):
                break
            fill = (worst if worst is not None else 0.0) + 1.0
            es.tell(xs, [fill if v is None else v for v in losses])
            gen += 1
    evals = list(done.values())
    top = best(evals)
    summary = {
        "evaluations": len(evals),
        "searched": searched(),
        "alpha": done[("alpha", -1, 0)]["result"],
        "default": default_row["result"],
        "best": top,
        "provisional": any(e["result"].get("provisional") for e in evals),
    }
    common.write_json(summary, os.path.join(run_dir, "summary.json"))
    return summary
