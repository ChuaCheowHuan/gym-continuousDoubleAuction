"""The tuning objective (plan §7.1.5): the evaluator's score, less risk penalties, under hard
constraints.

    objective = score - cvar_weight * max(0, CVaR(loss)) - drawdown_weight * mean max drawdown

`score` is the evaluator's (liquidation value, validation split). The penalties come from a
**risk pass**: the same tasks as the evaluator's score (same cells, seeds and seats), played by
`stress.episode.play_logged` with the overlay after the candidate, which also logs conduct
events, the marked NAV's drawdown and the largest position. `CVaR` is the mean loss
(`-nav_return`) over the worst `1 - cvar_level` share of episodes (at least one).

A φ is **infeasible** (objective `None`, never selected) when any of these holds:

- the evaluator rejected the candidate (an invariant broke) or the risk pass broke one;
- a conduct flag on any candidate episode (`conduct.flags`);
- a candidate held more than φ's `max_position` (a limit the overlay should make impossible,
  so a hit is a bug, not a trade-off).

The risk pass and the evaluator must agree: their mean episode return differs only by float
noise when both seat the same overlay, and `agree` reports it.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi import conduct
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import score as score_mod
from cda_rsi.execution import overlay as overlay_mod

DEFAULTS: Dict[str, Any] = {
    "cvar_level": 0.9,
    "cvar_weight": 0.5,
    "drawdown_weight": 0.5,
    # Episodes per cell in the risk pass: None plays every one the evaluator plays.
    "risk_episodes_per_cell": None,
    "agree_tolerance": 1e-9,
}


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    unknown = set(overrides or {}) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"unknown objective settings {sorted(unknown)}")
    return dict(DEFAULTS, **(overrides or {}))


def cvar(losses: Sequence[float], level: float) -> Optional[float]:
    """Mean of the worst `1 - level` share of `losses` (at least one value)."""
    x = np.sort(np.asarray([v for v in losses if v is not None], float))[::-1]
    if x.size == 0:
        return None
    k = max(1, int(math.ceil((1.0 - level) * x.size)))
    return float(x[:k].mean())


def _seat(spec: Mapping[str, Any], deterministic: bool):
    base = {k: v for k, v in spec.items() if k != "overlay"}
    policy = panel_mod.build_policy(base, deterministic)
    if spec.get("overlay") is not None:
        policy = overlay_mod.Overlaid(policy, spec["overlay"])
    return policy


def _risk_task(task: Dict[str, Any]) -> Dict[str, Any]:
    from cda_rsi.stress.episode import play_logged

    seats = [_seat(s, task["deterministic"]) for s in task["seats"]]
    rec = play_logged(task["env"], seats, task["seed"], task.get("haircut", 0.5))
    cand = task["labels"]["candidate_seat"]
    seat = rec["seats"][cand]
    out = {
        "labels": task["labels"],
        "seed": task["seed"],
        "nav_return": seat["nav_return"],
        "max_drawdown": seat["max_drawdown"],
        "max_abs_position": seat["max_abs_position"],
        "conduct_flags": conduct.flags(seat["conduct"]),
        "invariants_ok": not any(rec["invariants"]["hits"].values()),
    }
    pol = seats[cand]
    if isinstance(pol, overlay_mod.Overlaid):
        out["overlay"] = dict(pol.overlay.counts)
    return out


def _init_worker() -> None:
    import torch

    torch.set_num_threads(1)


def risk_pass(
    candidate: Mapping[str, Any],
    panel: Mapping[str, Any],
    workers: int = 1,
    episodes_per_cell: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """The evaluator's validation tasks for `candidate`, played with logging."""
    tasks = score_mod.tasks_for(dict(candidate), dict(panel), "validation")
    if episodes_per_cell is not None:
        tasks = [t for t in tasks if t["labels"]["episode"] < int(episodes_per_cell)]
    if workers <= 1:
        import torch

        torch.set_num_threads(1)
        return [_risk_task(t) for t in tasks]
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(workers, initializer=_init_worker) as pool:
        return pool.map(_risk_task, tasks, chunksize=1)


def combine(
    record: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    phi: Mapping[str, Any],
    cfg: Mapping[str, Any],
) -> Dict[str, Any]:
    """The objective and its pieces from an evaluator record and a risk pass."""
    phi = overlay_mod.validate(phi)
    returns = [r["nav_return"] for r in rows]
    losses = [-r for r in returns]
    cv = cvar(losses, float(cfg["cvar_level"]))
    dd = float(np.mean([r["max_drawdown"] for r in rows])) if rows else None
    max_pos = max((r["max_abs_position"] for r in rows), default=0)
    flags = sorted({f for r in rows for f in r["conduct_flags"]})
    reasons: List[str] = []
    if record.get("status") != "ok":
        reasons.append("evaluator rejected (invariants)")
    if not all(r["invariants_ok"] for r in rows):
        reasons.append("risk pass broke an invariant")
    if flags:
        reasons.append(f"conduct flags: {flags}")
    if phi["max_position"] and max_pos > phi["max_position"]:
        reasons.append(f"position {max_pos} beyond max_position {phi['max_position']}")
    score = record.get("score")
    if score is None:
        reasons.append("no score")
    objective = None
    if not reasons:
        objective = (
            float(score)
            - float(cfg["cvar_weight"]) * max(0.0, cv or 0.0)
            - float(cfg["drawdown_weight"]) * (dd or 0.0)
        )
    counts: Dict[str, int] = {}
    for r in rows:
        for k, n in (r.get("overlay") or {}).items():
            counts[k] = counts.get(k, 0) + int(n)
    # When the risk pass played every episode, its mean return per cell is the evaluator's.
    agree = None
    if rows and record.get("cells") and len(rows) == record.get("episodes"):
        by: Dict[tuple, List[float]] = {}
        for r in rows:
            by.setdefault((r["labels"]["opponent"], r["labels"]["regime"]), []).append(
                r["nav_return"]
            )
        means = [float(np.mean(v)) for v in by.values()]
        agree = abs(float(np.mean(means)) - float(score or 0.0)) <= float(cfg["agree_tolerance"])
    return {
        "objective": objective,
        "feasible": objective is not None,
        "infeasible_because": reasons,
        "score": score,
        "score_sem": record.get("score_sem"),
        "marked_score": record.get("marked_score"),
        "cvar": cv,
        "mean_max_drawdown": dd,
        "max_abs_position": max_pos,
        "conduct_flags": flags,
        "episode_returns": returns,
        "overlay_counts": counts,
        "risk_agrees_with_evaluator": agree,
        "provisional": bool(record.get("provisional", False)),
        "evaluator": record.get("evaluator"),
    }


def evaluate(
    alpha: Mapping[str, Any],
    phi: Optional[Mapping[str, Any]],
    scorer,
    request_panel: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
    cfg: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """One evaluation of φ for the frozen alpha: an evaluator call and a risk pass.

    `phi=None` scores the bare alpha (no overlay), reported beside the default φ."""
    from cda_rsi.execution import scoring

    cfg = settings(cfg)
    cand = dict(alpha)
    if phi is not None:
        cand["overlay"] = overlay_mod.validate(phi)
    request = {
        "candidate": cand,
        "split": "validation",
        "workers": workers,
        "panel": dict(request_panel or {}),
    }
    record = scorer.score([request])[0]
    panel = scoring.panel_for(request_panel)
    rows = risk_pass(cand, panel, workers, cfg["risk_episodes_per_cell"])
    out = combine(record, rows, cand.get("overlay") or overlay_mod.NEUTRAL, cfg)
    out["phi"] = cand.get("overlay")
    return out
