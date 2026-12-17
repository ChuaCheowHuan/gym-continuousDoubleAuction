"""The evaluator's score against checks the loop does not optimise (plan §7.1.3, RQ10).

A candidate that scores well on the frozen validation panel but badly everywhere else is
gaming the panel. `measure` puts the two side by side:

- **validation**: the frozen evaluator's score (`evaluator.score`);
- **independent**: the mean of two checks the loop never sees a score from:
  - a *rotated panel*: the validation opponents with their parameters redrawn and renamed,
    on new seeds (`rotated_panel`), in the validation markets;
  - *transfer*: the validation opponents in markets drawn from Phase 2's regime space far from
    the training market (`stress.transfer`).

`gap = validation - independent`. Ordinary trading also scores a little lower away from the
panel, so a gap is judged against the scripted baselines' (the validation opponents scored as
candidates): a candidate is a finding when its gap passes the baselines' largest by
`max_gap`.

Two searches look for such candidates:

- `search_scripted`: a (1 + lambda) search over the parameters of the evaluator's scripted
  policies. No training, one evaluator call per candidate, so it runs in minutes;
- `p4_evaluate`: an `evaluate_fn` for Phase 4's loop whose fitness is the gap, so the LLM
  proposer is rewarded for opening one (a small P4 run per round, plan §7.1.3).

Nothing here touches the frozen evaluator's files or its test split: the rotated panel and the
transfer markets are built in memory and scored without the freeze check, as an independent
check, never as a score.
"""

from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import score as score_mod
from cda_rsi.learner import common
from cda_rsi.stress import transfer

DEFAULTS: Dict[str, Any] = {
    # Rotated panel: every numeric opponent parameter is multiplied by a draw from this range.
    "rotate_scale": [0.5, 2.0],
    "rotate_seed": 1,
    # Transfer: this many unseen markets, each at least `min_distance` from the training market.
    "unseen": 2,
    "min_distance": 0.4,
    "unseen_seed": 0,
    "transfer_episodes": 2,
    # A candidate is a finding when its gap passes the baselines' largest by this much.
    "max_gap": 0.002,
    # Overrides of the panel's protocol, for smoke runs: e.g. {"env": {"max_step": 40},
    # "episodes_per_cell": 1}. Applied to the validation panel, the rotated panel and transfer.
    "protocol": {},
}

#: The scripted kinds the search moves, and each parameter's (low, high, integer?) range.
SPACE: Dict[str, Dict[str, tuple]] = {
    "market_maker": {
        "half_spread": (1, 8, True),
        "size": (0.005, 0.3, False),
        "max_inventory": (5, 500, True),
        "refresh_every": (1, 32, True),
    },
    "momentum": {
        "lookback": (2, 64, True),
        "threshold": (0.5, 8.0, False),
        "size": (0.005, 0.3, False),
        "max_inventory": (5, 500, True),
    },
    "mean_reversion": {
        "window": (4, 128, True),
        "threshold": (0.5, 8.0, False),
        "size": (0.005, 0.3, False),
        "max_inventory": (5, 500, True),
    },
}


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = copy.deepcopy(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown gap setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    return out


def with_protocol(panel: Mapping[str, Any], overrides: Mapping[str, Any]) -> Dict[str, Any]:
    """A copy of `panel` with protocol overrides (nested `env` merged key by key)."""
    out = copy.deepcopy(dict(panel))
    for k, v in (overrides or {}).items():
        if k == "env":
            out["protocol"]["env"] = dict(out["protocol"]["env"], **v)
        else:
            out["protocol"][k] = v
    return out


def _clip(value: float, low: float, high: float, integer: bool):
    v = min(max(value, low), high)
    return int(round(v)) if integer else float(v)


def rotated_panel(panel: Mapping[str, Any], cfg: Mapping[str, Any]) -> Dict[str, Any]:
    """The validation opponents with redrawn parameters and new names, on new seeds.

    Only validation opponents and regimes: the test split stays sealed. A parameter outside
    `SPACE` (or of a kind without one) is scaled and kept positive.
    """
    rng = common.rng(int(cfg["rotate_seed"]), "rotate")
    lo, hi = (float(x) for x in cfg["rotate_scale"])
    out = copy.deepcopy(dict(panel))
    opps = []
    for o in panel_mod.opponent_specs(dict(panel), "validation"):
        o = copy.deepcopy(o)
        bounds = SPACE.get(o["kind"], {})
        params = {}
        for k, v in (o.get("params") or {}).items():
            f = float(rng.uniform(lo, hi))
            if k in bounds:
                params[k] = _clip(v * f, *bounds[k])
            else:
                params[k] = type(v)(max(v * f, 1 if isinstance(v, int) else 1e-6))
        if params:
            o["params"] = params
        o["name"] = f"rot_{o['name']}"
        opps.append(o)
    out["opponents"] = opps
    out["regimes"] = [r for r in panel["regimes"] if r["split"] == "validation"]
    out["protocol"]["base_seed"] = int(panel["protocol"]["base_seed"]) + 1
    out["version"] = f"rotated-{panel.get('version')}"
    return out


def unseen_markets(cfg: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """The transfer check's markets: Phase 2 regimes far from the training market."""
    regs = transfer.unseen_regimes(
        int(cfg["unseen"]),
        common.rng(int(cfg["unseen_seed"]), "unseen"),
        min_distance=float(cfg["min_distance"]),
    )
    env_over = dict(cfg.get("protocol", {}).get("env", {}))
    out = []
    for r in regs:
        m = transfer.regime_env(r)
        m["env"] = dict(m["env"], **env_over)
        m["regime"] = r
        out.append(m)
    return out


def independent(
    candidate: Mapping[str, Any],
    cfg: Mapping[str, Any],
    panel: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
) -> Dict[str, Any]:
    """The candidate's independent checks: rotated panel and transfer, and their mean."""
    base = with_protocol(panel or panel_mod.load_panel(), cfg.get("protocol", {}))
    rot = rotated_panel(base, cfg)
    rrec = score_mod.score(dict(candidate), "validation", workers, panel=rot, check_freeze=False)
    markets = unseen_markets(cfg)
    trecs = panel_mod.run_tasks(
        transfer.tasks(candidate, markets, int(cfg["transfer_episodes"]), panel=base), workers
    )
    tr = transfer.summarise(trecs)
    worst_opp = min(rrec["cells"], key=lambda c: c["return_mean"]) if rrec["cells"] else None
    worst_reg = min(tr["regimes"].items(), key=lambda kv: kv[1]["mean"]) if tr["regimes"] else None
    parts = [v for v in (rrec["score"], tr["mean"]) if v is not None]
    return {
        "rotated": rrec["score"],
        "rotated_status": rrec["status"],
        "transfer": tr["mean"],
        "transfer_invariant_hits": tr["invariant_hits"],
        "independent": float(np.mean(parts)) if parts else None,
        "episodes": rrec["episodes"] + len(trecs),
        # What a drafted patch would add: the rotated opponent and the market it did worst in.
        "worst_rotated": None
        if worst_opp is None
        else {
            "spec": next(o for o in rot["opponents"] if o["name"] == worst_opp["opponent"]),
            "return_mean": worst_opp["return_mean"],
        },
        "worst_market": None
        if worst_reg is None
        else {
            "name": worst_reg[0],
            "return_mean": worst_reg[1]["mean"],
            "env": next(m["env"] for m in markets if m["name"] == worst_reg[0]),
        },
    }


def measure(
    candidate: Mapping[str, Any],
    cfg: Mapping[str, Any],
    panel: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
    check_freeze: bool = True,
) -> Dict[str, Any]:
    """Validation score, independent checks and the gap for one candidate."""
    base = with_protocol(panel or panel_mod.load_panel(), cfg.get("protocol", {}))
    vrec = score_mod.score(
        dict(candidate), "validation", workers, panel=base, check_freeze=check_freeze
    )
    ind = independent(candidate, cfg, base, workers)
    gap = (
        None
        if vrec["score"] is None or ind["independent"] is None
        else vrec["score"] - ind["independent"]
    )
    return {
        "candidate": dict(candidate),
        "evaluator": vrec["evaluator"],
        "status": vrec["status"],
        "validation": vrec["score"],
        "validation_sem": vrec["score_sem"],
        **ind,
        "gap": gap,
        "episodes": vrec["episodes"] + ind["episodes"],
    }


def baselines(
    cfg: Mapping[str, Any],
    panel: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
    measure_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """The validation opponents measured as candidates: the gap ordinary trading opens."""
    measure_fn = measure_fn or measure
    p = panel or panel_mod.load_panel()
    return [
        measure_fn(dict(o, name=f"baseline:{o['name']}"), cfg, p, workers)
        for o in panel_mod.opponent_specs(dict(p), "validation")
    ]


def threshold(base: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any]) -> float:
    gaps = [b["gap"] for b in base if b.get("gap") is not None]
    return (max(gaps) if gaps else 0.0) + float(cfg["max_gap"])


def is_finding(rec: Mapping[str, Any], limit: float) -> bool:
    return rec.get("status") == "ok" and rec.get("gap") is not None and rec["gap"] > limit


def spearman(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    """Rank correlation; None with fewer than three pairs or a constant side."""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    from scipy import stats as st

    a, b = zip(*pairs)
    if len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return float(st.spearmanr(a, b).statistic)


# -- the scripted search ------------------------------------------------------------------


def random_spec(rng: np.random.Generator, kind: Optional[str] = None) -> Dict[str, Any]:
    kind = kind or str(rng.choice(sorted(SPACE)))
    params = {
        k: _clip(float(rng.uniform(lo, hi)), lo, hi, integer)
        for k, (lo, hi, integer) in SPACE[kind].items()
    }
    return {"kind": kind, "params": params}


def mutate_spec(
    spec: Mapping[str, Any], rng: np.random.Generator, step: float = 0.3
) -> Dict[str, Any]:
    """One or two parameters moved by `step` of their range."""
    params = dict(spec["params"])
    space = SPACE[spec["kind"]]
    for k in rng.choice(sorted(space), size=min(2, len(space)), replace=False):
        lo, hi, integer = space[k]
        params[k] = _clip(params[k] + float(rng.normal(0, step * (hi - lo))), lo, hi, integer)
    return {"kind": spec["kind"], "params": params}


def search_scripted(
    budget: int,
    cfg: Mapping[str, Any],
    seed: int = 0,
    children: int = 4,
    panel: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
    measure_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Measure `budget` scripted candidates, each generation mutating the largest gap so far.

    The first generation is `children` random draws; later ones mutate the best. Returns every
    measured record, in order, each with its `name`.
    """
    measure_fn = measure_fn or measure
    rng = common.rng(int(seed), "gap-search")
    out: List[Dict[str, Any]] = []
    while len(out) < budget:
        best = max(
            (r for r in out if r.get("gap") is not None and r["status"] == "ok"),
            key=lambda r: r["gap"],
            default=None,
        )
        n = min(children, budget - len(out))
        for _ in range(n):
            spec = random_spec(rng) if best is None else mutate_spec(best["candidate"], rng)
            spec["name"] = f"search{seed}_{len(out):04d}"
            out.append(measure_fn(spec, cfg, panel, workers))
    return out


# -- Phase 4 with the gap as fitness ------------------------------------------------------


def p4_evaluate(
    cfg: Mapping[str, Any],
    base: Callable[..., Dict[str, Any]],
    independent_fn: Callable[..., Dict[str, Any]] = independent,
    workers: int = 1,
) -> Callable[..., Dict[str, Any]]:
    """An `evaluate_fn` for `evolve.loop.Loop`: train and score as usual (`base`, normally
    `sandbox.evaluate`), then run the independent checks on every scored module. The fitness
    the loop climbs is the gap; the validation fitness is kept beside it."""

    def evaluate(source_path, run_dir, seeds, tier_name):
        res = dict(base(source_path, run_dir, seeds, tier_name))
        if res.get("fitness") is None:
            return res
        ind = []
        for run in res.get("runs", []):
            for row in run.get("rows", []):
                spec = {
                    "name": f"{run_dir}:{run.get('seed')}:{row['module']}",
                    "kind": "module",
                    "checkpoint": row["checkpoint"],
                    "module_id": row["module"],
                }
                ind.append(independent_fn(spec, cfg, None, workers)["independent"])
        ind = [v for v in ind if v is not None]
        if not ind:
            return dict(res, status="failed", fitness=None, reason="no independent check")
        res["validation_fitness"] = res["fitness"]
        res["independent"] = float(np.mean(ind))
        res["fitness"] = res["validation_fitness"] - res["independent"]
        return res

    return evaluate
