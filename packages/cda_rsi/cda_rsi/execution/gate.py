"""The RQ12 gate (plan §7.1.5): for a fixed trained alpha, does the tuned overlay beat the
default (Phase 6's hand-set limits, no sizing or placement change)?

Three parts, each on data the search did not see:

- **sim**: the risk-adjusted objective of the tuned φ and the default φ on `replicates`
  fresh-seed copies of the validation panel (the protocol's `base_seed` changed; the search
  tuned on the panel's own seed). Accepted by `stats.accept` (Welch, one comparison: the
  selection happened on other seeds). The bare alpha's score is reported beside them.
- **v0**: the conservative-fill margin over the best baseline on held-out V0 replay slices.
  The tuned φ must beat the default's margin on average, and by `stats.accept` when there are
  two or more slices; a φ that profits only under optimistic fills fails.
- **transfer** (when a replay-tuned φ is given): on the same held-out slices, the sim-tuned φ's
  margin must reach `transfer_ratio` x the replay-tuned φ's (or exceed it when that is not
  positive). This answers whether a φ tuned in simulation is as good on replay as one tuned on
  validation replay directly.

A provisional record (scored on the staged, unfrozen evaluator) fails the gate unless
`allow_provisional`, which only a smoke run sets; the report says so.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import stats

DEFAULTS: Dict[str, Any] = {
    "replicates": 8,
    "seed_base": 52026,
    "alpha": 0.05,
    "transfer_ratio": 0.8,
}


def replicate_seeds(n: int, base: int) -> List[int]:
    return [int(base) + 7919 * k for k in range(int(n))]


def sim_part(rows: Sequence[Mapping[str, Any]], alpha: float = 0.05) -> Dict[str, Any]:
    """`rows`: one per replicate, `{"seed", "default": result, "tuned": result, "alpha": ...}`
    (results from `objective.evaluate`). Infeasible tuned replicates fail the part."""
    d = [r["default"]["objective"] for r in rows]
    t = [r["tuned"]["objective"] for r in rows]
    infeasible = [r["seed"] for r in rows if r["tuned"]["objective"] is None]
    pairs = [(a, b) for a, b in zip(t, d) if a is not None and b is not None]
    test = stats.accept([a for a, _ in pairs], [b for _, b in pairs], 1, alpha)
    reasons = []
    if infeasible:
        reasons.append(f"tuned φ infeasible on seeds {infeasible}")
    if not test["accepted"]:
        reasons.append("tuned φ does not separate from the default (sim)")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "test": test,
        "tuned_mean": float(np.mean([a for a, _ in pairs])) if pairs else None,
        "default_mean": float(np.mean([b for _, b in pairs])) if pairs else None,
        "tuned_score_mean": _mean([r["tuned"]["score"] for r in rows]),
        "default_score_mean": _mean([r["default"]["score"] for r in rows]),
        "alpha_score_mean": _mean([(r.get("alpha") or {}).get("score") for r in rows]),
        "replicates": len(rows),
    }


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None


def _cons(entry: Mapping[str, Any]) -> Optional[float]:
    c = entry.get("conservative")
    return None if c is None else c["margin"]


def v0_part(slices: Sequence[Mapping[str, Any]], alpha: float = 0.05) -> Dict[str, Any]:
    """`slices`: `replay.run(...)["overlays"]` per held-out slice, with `default` and `tuned`."""
    t = [_cons(s["tuned"]) for s in slices]
    d = [_cons(s["default"]) for s in slices]
    pairs = [(a, b) for a, b in zip(t, d) if a is not None and b is not None]
    reasons = []
    if not pairs:
        reasons.append("no held-out V0 slice")
    elif np.mean([a for a, _ in pairs]) <= np.mean([b for _, b in pairs]):
        reasons.append("tuned margin not above the default's (V0, conservative fills)")
    test = None
    if len(pairs) >= 2:
        test = stats.accept([a for a, _ in pairs], [b for _, b in pairs], 1, alpha)
        if not test["accepted"]:
            reasons.append("tuned margin does not separate from the default's (V0)")
    if any(s["tuned"].get("profitable_only_optimistic") for s in slices):
        reasons.append("tuned φ profitable only under optimistic fills")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "test": test,
        "tuned_margins": t,
        "default_margins": d,
        "slices": len(slices),
    }


def transfer_part(slices: Sequence[Mapping[str, Any]], ratio: float) -> Optional[Dict[str, Any]]:
    if not slices or "replay_tuned" not in slices[0]:
        return None
    s = _mean([_cons(x["tuned"]) for x in slices])
    r = _mean([_cons(x["replay_tuned"]) for x in slices])
    if s is None or r is None:
        return {"passed": False, "reasons": ["missing margins"], "sim": s, "replay": r}
    ok = s >= ratio * r if r > 0 else s >= r
    return {
        "passed": bool(ok),
        "reasons": [] if ok else [f"sim-tuned margin {s:.4g} below {ratio} x replay-tuned {r:.4g}"],
        "sim_tuned_margin": s,
        "replay_tuned_margin": r,
        "ratio": None if not r else s / r,
    }


def decide(
    sim_rows: Sequence[Mapping[str, Any]],
    v0_slices: Sequence[Mapping[str, Any]],
    cfg: Optional[Mapping[str, Any]] = None,
    allow_provisional: bool = False,
) -> Dict[str, Any]:
    cfg = dict(DEFAULTS, **(cfg or {}))
    sim = sim_part(sim_rows, float(cfg["alpha"])) if sim_rows else None
    v0 = v0_part(v0_slices, float(cfg["alpha"])) if v0_slices else None
    tr = transfer_part(v0_slices, float(cfg["transfer_ratio"]))
    provisional = any(
        r[k].get("provisional") for r in sim_rows for k in ("default", "tuned") if r.get(k)
    )
    reasons: List[str] = []
    for name, part in (("sim", sim), ("v0", v0)):
        if part is None:
            reasons.append(f"{name}: not run")
        else:
            reasons += [f"{name}: {x}" for x in part["reasons"]]
    if tr is not None:
        reasons += [f"transfer: {x}" for x in tr["reasons"]]
    if provisional and not allow_provisional:
        reasons.append("scored on the staged evaluator (provisional): apply the evaluator patch")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "provisional": provisional,
        "sim": sim,
        "v0": v0,
        "transfer": tr,
    }


def render(decision: Mapping[str, Any], tuned_phi: Mapping[str, Any]) -> str:
    def f(v, spec=".4g"):
        return "-" if v is None else format(v, spec)

    lines = ["# Phase 5c gate (RQ12)", ""]
    if decision["provisional"]:
        lines += ["**PROVISIONAL**: scored on the staged evaluator, not the frozen one.", ""]
    lines.append(f"**{'PASSED' if decision['passed'] else 'NOT PASSED'}**")
    for r in decision["reasons"]:
        lines.append(f"- {r}")
    sim = decision.get("sim")
    if sim:
        lines += [
            "",
            f"## Simulation ({sim['replicates']} fresh-seed replicates)",
            "",
            "| arm | objective | score |",
            "|---|---|---|",
            f"| bare alpha | - | {f(sim['alpha_score_mean'], '.4%')} |",
            f"| default φ | {f(sim['default_mean'])} | {f(sim['default_score_mean'], '.4%')} |",
            f"| tuned φ | {f(sim['tuned_mean'])} | {f(sim['tuned_score_mean'], '.4%')} |",
            "",
            f"Welch: diff {f(sim['test']['diff'])}, p {f(sim['test']['p'])}.",
        ]
    v0 = decision.get("v0")
    if v0:
        lines += [
            "",
            f"## V0 replay ({v0['slices']} held-out slices, conservative fills)",
            "",
            f"Tuned margins: {[f(x) for x in v0['tuned_margins']]}; "
            f"default: {[f(x) for x in v0['default_margins']]}.",
        ]
    tr = decision.get("transfer")
    if tr:
        lines += [
            "",
            "## Transfer",
            "",
            f"Sim-tuned margin {f(tr.get('sim_tuned_margin'))} vs replay-tuned "
            f"{f(tr.get('replay_tuned_margin'))} (ratio {f(tr.get('ratio'))}).",
        ]
    lines += ["", "## Tuned φ", "", "```json"]
    import json

    lines += [json.dumps(dict(tuned_phi), indent=2), "```", ""]
    return "\n".join(lines)
