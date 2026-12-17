"""Unofficial scores of an external seat, through the evaluator's own play loop.

The frozen evaluator does not know the external seat kinds yet (that is milestone M6: one
evaluator change and a re-freeze, Huan's to approve). Until then this harness plays an external
seat as the candidate in the panel's cells, with the panel's opponents, noise seats, seeds and
liquidation value (`score.tasks_for`, `panel.build_policy`, `play.play_episode`, all unchanged),
and writes a record that says `official: false`. Such a record is never used to accept anything
and the sanity gate does not read it.

It refuses the sealed test split. `opponents`, `regimes` and `episodes` cut the panel for a smoke
run; a cut record says `partial: true`.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import play, score as score_mod
from cda_rsi.llm_agents import seats as seats_mod


def score_unofficial(
    spec: Mapping[str, Any],
    split: str = "validation",
    panel: Optional[Dict[str, Any]] = None,
    opponents: Optional[Sequence[str]] = None,
    regimes: Optional[Sequence[str]] = None,
    episodes: Optional[int] = None,
    settings: Optional[Mapping[str, Any]] = None,
    seat: Optional[seats_mod.ExternalSeat] = None,
) -> Dict[str, Any]:
    """Score the external seat `spec` names (or the `seat` given) as a candidate."""
    if split != "validation":
        raise PermissionError("unofficial scores use the validation split only")
    panel = panel or panel_mod.load_panel()
    candidate = {"name": spec.get("name", spec["kind"]), "kind": spec["kind"]}
    tasks = score_mod.tasks_for(candidate, panel, split)
    if opponents:
        tasks = [t for t in tasks if t["labels"]["opponent"] in set(opponents)]
    if regimes:
        tasks = [t for t in tasks if t["labels"]["regime"] in set(regimes)]
    if episodes is not None:
        tasks = [t for t in tasks if t["labels"]["episode"] < int(episodes)]
    partial = bool(opponents or regimes or episodes is not None)
    seat = seat or seats_mod.build(spec, "eval", settings)
    started = time.time()
    cells: Dict[tuple, List[dict]] = {}
    invariant_hits = 0
    try:
        for task in tasks:
            lab = task["labels"]
            players = [
                seat if i == lab["candidate_seat"] else panel_mod.build_policy(s, False)
                for i, s in enumerate(task["seats"])
            ]
            rec = play.play_episode(task["env"], players, task["seed"], task["haircut"])
            invariant_hits += sum(rec["invariants"].to_dict()["hits"].values())
            row = dict(rec["seats"][lab["candidate_seat"]], seed=rec["seed"])
            cells.setdefault((lab["opponent"], lab["regime"]), []).append(row)
    finally:
        seat.close()
    roles = {r["name"]: r.get("role", "edge") for r in panel_mod.regimes(panel, split)}
    rows = []
    for (opp, reg), rs in cells.items():
        rows.append(
            {
                "opponent": opp,
                "regime": reg,
                "role": roles.get(reg, "edge"),
                "return_mean": float(np.mean([r["nav_return"] for r in rs])),
                "marked_return_mean": float(np.mean([r["marked_return"] for r in rs])),
                "trades_mean": float(np.mean([r["trades"] for r in rs])),
                "returns": [r["nav_return"] for r in rs],
                "episodes": len(rs),
            }
        )

    def mean_of(role=None):
        vals = [c["return_mean"] for c in rows if role is None or c["role"] == role]
        return float(np.mean(vals)) if vals else None

    stats = seat.stats()
    return {
        "official": False,
        "partial": partial,
        "candidate": dict(spec),
        "identity": stats.get("identity"),
        "panel_version": panel.get("version"),
        "split": split,
        "score": mean_of(),
        "edge_score": mean_of("edge"),
        "no_harm_score": mean_of("no_harm"),
        "seat": stats,
        "valid": not stats.get("invalid") and not stats.get("disqualified"),
        "invariant_hits": invariant_hits,
        "cells": rows,
        "wall_time_s": time.time() - started,
    }
