"""Score one candidate against the frozen panel.

For every (opponent, regime) cell of a split, the candidate plays `episodes_per_cell` seeded
episodes in one seat (rotating with the episode) with the opponent in every other seat. The
seeds depend only on the cell and the episode, so every candidate faces the same markets and
two scores are paired.

The headline is the mean NAV return over cells. Beside it: the per-cell means, the activity
fractions (so "do nothing" cannot win quietly, plan §9) and the invariant log. A candidate
whose episodes break an invariant is `rejected`, whatever its score.

A candidate is a trained module, a panel opponent, or a baseline seat (`baselines.py`). A
record of a seat that reads hidden state (the oracle) says so in `reads_hidden_state`.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np

from cda_rsi.evaluator import baselines, freeze, panel as panel_mod
from cda_rsi.evaluator.invariants import NAMES as INVARIANTS
from cda_rsi.evaluator.stats import summary

#: Where every use of the sealed test split is logged. A phase touches it once (plan §8).
TEST_ACCESS_LOG = os.path.expanduser(
    os.environ.get("CDA_RSI_TEST_LOG", "~/.cda_rsi/test_access.jsonl")
)

ACTIVITY = ("pass_fraction", "rejection_fraction", "unmatched_fraction", "maker_share", "trades")


class SealedSplit(PermissionError):
    """The test split was requested without the unseal reason."""


def _log_test_access(candidate: Dict[str, Any], reason: str) -> None:
    os.makedirs(os.path.dirname(TEST_ACCESS_LOG), exist_ok=True)
    with open(TEST_ACCESS_LOG, "a") as fh:
        fh.write(
            json.dumps(
                {
                    "time": datetime.now(timezone.utc).isoformat(),
                    "candidate": candidate,
                    "reason": reason,
                }
            )
            + "\n"
        )


def tasks_for(candidate: Dict[str, Any], panel: Dict[str, Any], split: str) -> List[dict]:
    proto = panel["protocol"]
    n = int(proto["num_agents"])
    tasks = []
    for opp, reg in panel_mod.iter_cells(panel, split):
        for e in range(int(proto["episodes_per_cell"])):
            seat = e % n
            seats = [opp] * n
            seats[seat] = candidate
            seats += panel_mod.noise_seats(panel)
            tasks.append(
                {
                    "env": panel_mod.env_for(panel, reg),
                    "seats": seats,
                    "seed": panel_mod.cell_seed(
                        proto["base_seed"], opp["name"], reg["name"], episode=e
                    ),
                    "deterministic": bool(proto.get("deterministic", False)),
                    "haircut": float(proto["liquidation_haircut"]),
                    "labels": {
                        "opponent": opp["name"],
                        "regime": reg["name"],
                        "episode": e,
                        "candidate_seat": seat,
                    },
                }
            )
    return tasks


def score(
    candidate: Dict[str, Any],
    split: str = "validation",
    workers: int = 1,
    unseal_test: Optional[str] = None,
    panel: Optional[Dict[str, Any]] = None,
    check_freeze: bool = True,
) -> Dict[str, Any]:
    """Score `candidate` (a policy spec) on `split`; return the full record."""
    digest = freeze.verify() if check_freeze else None
    if split == "test":
        if not unseal_test:
            raise SealedSplit(
                "the test split is sealed: pass a reason to unseal it "
                "(it is logged, and a phase uses it once)"
            )
        _log_test_access(candidate, unseal_test)
    panel = panel or panel_mod.load_panel()
    started = time.time()
    tasks = tasks_for(candidate, panel, split)
    records = panel_mod.run_tasks(tasks, workers)

    cells: Dict[tuple, List[dict]] = {}
    invariant_hits = {n: 0 for n in INVARIANTS}
    examples: List[dict] = []
    for rec in records:
        lab = rec["labels"]
        row = dict(rec["seats"][lab["candidate_seat"]])
        row["seed"] = rec["seed"]
        cells.setdefault((lab["opponent"], lab["regime"]), []).append(row)
        for name, count in rec["invariants"]["hits"].items():
            invariant_hits[name] += count
        for ex in rec["invariants"]["examples"]:
            if len(examples) < 10:
                examples.append(dict(ex, **lab))

    roles = {r["name"]: r.get("role", "edge") for r in panel_mod.regimes(panel, split)}
    cell_rows = []
    for (opp, reg), rows in cells.items():
        returns = [r["nav_return"] for r in rows]
        cell = {
            "opponent": opp,
            "regime": reg,
            # Panel version 4: `edge` cells carry information, `no_harm` cells do not.
            "role": roles.get(reg, "edge"),
            **{f"return_{k}": v for k, v in summary(returns).items()},
            "marked_return_mean": float(np.mean([r["marked_return"] for r in rows])),
            "final_position_mean_abs": float(np.mean([abs(r["final_position"]) for r in rows])),
        }
        for k in ACTIVITY:
            vals = [r[k] for r in rows if r[k] is not None]
            cell[k] = float(np.mean(vals)) if vals else None
        cell_rows.append(cell)

    cell_means = [c["return_mean"] for c in cell_rows]
    by_role = {
        role: [c["return_mean"] for c in cell_rows if c["role"] == role]
        for role in ("edge", "no_harm")
    }
    all_returns = [r["nav_return"] for rows in cells.values() for r in rows]
    activity = {}
    for k in ACTIVITY:
        vals = [r[k] for rows in cells.values() for r in rows if r[k] is not None]
        activity[k] = float(np.mean(vals)) if vals else None
    ok = not any(invariant_hits.values())
    return {
        "evaluator": {
            "digest": digest,
            "panel_version": panel.get("version"),
            "gym_cda": panel_mod.gym_cda_identity(),
        },
        "candidate": candidate,
        # The oracle reads the hidden fundamental: a ceiling to read scores against, never a
        # candidate (the sanity gate refuses such a record).
        "reads_hidden_state": candidate.get("kind") in baselines.HIDDEN,
        "split": split,
        "status": "ok" if ok else "rejected",
        "score": float(np.mean(cell_means)) if cell_means else None,
        "score_sem": summary(all_returns)["sem"],
        # The mean over the cells of each role (panel version 4); the sanity gate tests the
        # edge cells and checks the no-harm mean against `no_harm_margin`.
        "edge_score": float(np.mean(by_role["edge"])) if by_role["edge"] else None,
        "no_harm_score": float(np.mean(by_role["no_harm"])) if by_role["no_harm"] else None,
        "no_harm_margin": panel["protocol"].get("no_harm_margin"),
        # gym-CDA's marked NAV, for comparison only: the gap to `score` is profit that exists
        # only at the mark (play.play_episode).
        "marked_score": float(np.mean([c["marked_return_mean"] for c in cell_rows]))
        if cell_rows
        else None,
        "episodes": len(all_returns),
        "activity": activity,
        "invariants": {"ok": ok, "hits": invariant_hits, "examples": examples},
        "cells": cell_rows,
        "wall_time_s": time.time() - started,
    }


def render(record: Dict[str, Any]) -> str:
    def f(v, spec=".3g"):
        return "-" if v is None else format(v, spec)

    lines = [
        f"candidate: {record['candidate'].get('name')}  split: {record['split']}  "
        f"status: {record['status']}",
        f"score (mean NAV return over cells): {f(record['score'], '.4%')} "
        f"± {f(record['score_sem'], '.4%')} (sem, {record['episodes']} episodes); "
        f"at the mark instead: {f(record['marked_score'], '.4%')}",
        "",
        "| opponent | regime | NAV return | sd | at the mark | abs position | pass | rejected "
        "| maker share | trades |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in record["cells"]:
        lines.append(
            f"| {c['opponent']} | {c['regime']} | {f(c['return_mean'], '.4%')} | "
            f"{f(c['return_std'], '.4%')} | {f(c['marked_return_mean'], '.4%')} | "
            f"{f(c['final_position_mean_abs'], '.0f')} | {f(c['pass_fraction'], '.2f')} | "
            f"{f(c['rejection_fraction'], '.2f')} | {f(c['maker_share'], '.2f')} | "
            f"{f(c['trades'], '.1f')} |"
        )
    if not record["invariants"]["ok"]:
        lines.append("")
        lines.append(f"INVARIANTS BROKEN: {record['invariants']['hits']}")
    return "\n".join(lines)
