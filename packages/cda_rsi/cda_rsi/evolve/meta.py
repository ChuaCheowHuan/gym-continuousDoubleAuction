"""Self-editing (DGM / HGM): which proposer version writes the next child, and when to edit it.

Every candidate records the proposer version (`proposer` id) that wrote it. A proposer version is
judged by its **clade metaproductivity** (Huxley-Gödel Machine, Wang et al. 2025): not by the
best child it wrote, but by how often the children written by it *and by every proposer
descended from it* beat their own parents. That rewards a self-edit for the improvements it
leads to later, which is what the recursive step is for.

`choose` draws a version by Thompson sampling from Beta(1 + wins, 1 + losses) over each
version's clade, so a new version gets tried and a poor one fades. `operator_stats` is what the
self-edit prompt shows the architect.

A child "wins" when its fitness is above its parent's. A rejected or failed child is a loss: a
proposer that writes code the guard refuses is a worse proposer.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

import numpy as np


def outcome(state: Mapping[str, Any], cand: Mapping[str, Any]) -> Optional[float]:
    """Child fitness minus parent fitness; -inf for a rejected/failed child; None if pending."""
    if cand.get("status") in ("rejected", "failed"):
        return float("-inf")
    if cand.get("status") != "scored" or cand.get("parent") is None:
        return None
    parent = state["candidates"].get(cand["parent"])
    if parent is None or parent.get("fitness") is None or cand.get("fitness") is None:
        return None
    return float(cand["fitness"]) - float(parent["fitness"])


def clade(state: Mapping[str, Any], pid: str) -> List[str]:
    """`pid` and every proposer version descended from it."""
    children: Dict[str, List[str]] = {}
    for p in state["proposers"].values():
        if p.get("parent"):
            children.setdefault(p["parent"], []).append(p["id"])
    out, todo = [], [pid]
    while todo:
        x = todo.pop()
        out.append(x)
        todo.extend(children.get(x, []))
    return out


def clade_counts(state: Mapping[str, Any], pid: str) -> Dict[str, int]:
    members = set(clade(state, pid))
    wins = losses = 0
    for c in state["candidates"].values():
        if c.get("proposer") not in members:
            continue
        o = outcome(state, c)
        if o is None:
            continue
        if o > 0:
            wins += 1
        else:
            losses += 1
    return {"wins": wins, "losses": losses}


def choose(state: Mapping[str, Any], rng: np.random.Generator, self_edit: bool) -> str:
    """The proposer version for the next child. Without self-editing, always the root."""
    active = [p for p in state["proposers"].values() if p.get("valid", True)]
    if not self_edit or len(active) == 1:
        return state["root_proposer"]
    draws = []
    for p in sorted(active, key=lambda p: p["id"]):
        n = clade_counts(state, p["id"])
        draws.append((rng.beta(1 + n["wins"], 1 + n["losses"]), p["id"]))
    return max(draws)[1]


def operator_stats(state: Mapping[str, Any], pid: str) -> Dict[str, Dict[str, float]]:
    """Per operator, over the children `pid` wrote: count, share that won, mean gain of the
    scored ones."""
    acc: Dict[str, List[float]] = {}
    for c in state["candidates"].values():
        if c.get("proposer") != pid or not c.get("operator"):
            continue
        o = outcome(state, c)
        if o is None:
            continue
        acc.setdefault(c["operator"], []).append(o)
    out = {}
    for op, xs in sorted(acc.items()):
        finite = [x for x in xs if np.isfinite(x)]
        out[op] = {
            "children": len(xs),
            "win_share": float(np.mean([x > 0 for x in xs])),
            "mean_gain": float(np.mean(finite)) if finite else None,
            "rejected_or_failed": int(sum(not np.isfinite(x) for x in xs)),
        }
    return out


def pick_to_edit(state: Mapping[str, Any], rng: np.random.Generator) -> str:
    """The proposer version to expand with a self-edit: the best clade by Thompson draw."""
    return choose(state, rng, self_edit=True)
