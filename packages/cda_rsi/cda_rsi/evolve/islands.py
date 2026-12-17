"""AlphaEvolve / FunSearch islands: parent selection, migration and island resets.

The population is split into islands that evolve apart, so one early good idea does not take
over every lineage. Within an island a parent is drawn from the best `top_k` by a softmax over
fitness (temperature `temperature`) with probability `p_best`, else uniformly from every scored
member (exploration, and the archive's stepping stones). The prompt shows the parent plus
`inspirations` other good members of the same island.

Every `migrate_every` generations each island's best is copied into the next island (a ring).
Every `reset_every` generations the worse half of the islands are emptied and reseeded with the
best member of a randomly chosen surviving island (FunSearch's reset).
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np


def scored(cands: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return [c for c in cands if c.get("fitness") is not None]


def members(state: Mapping[str, Any], island: int) -> List[Mapping[str, Any]]:
    ids = state["islands"][island]
    by_id = state["candidates"]
    return [by_id[i] for i in ids if i in by_id]


def best(cands: Sequence[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    s = scored(cands)
    return max(s, key=lambda c: (c["fitness"], c["id"])) if s else None


def select_parent(
    cands: Sequence[Mapping[str, Any]], selection: Mapping[str, Any], rng: np.random.Generator
) -> Optional[Mapping[str, Any]]:
    s = sorted(scored(cands), key=lambda c: (-c["fitness"], c["id"]))
    if not s:
        return None
    if rng.random() < float(selection["p_best"]):
        top = s[: max(1, int(selection["top_k"]))]
        f = np.array([c["fitness"] for c in top], dtype=float)
        z = (f - f.max()) / float(selection["temperature"])
        p = np.exp(z)
        return top[int(rng.choice(len(top), p=p / p.sum()))]
    return s[int(rng.integers(len(s)))]


def inspirations(
    cands: Sequence[Mapping[str, Any]], parent_id: str, k: int
) -> List[Mapping[str, Any]]:
    s = sorted(scored(cands), key=lambda c: (-c["fitness"], c["id"]))
    return [c for c in s if c["id"] != parent_id][: max(0, int(k))]


def migrate(state: Dict[str, Any]) -> List[tuple]:
    """Copy each island's best into the next island. Returns `(id, from, to)` moves."""
    n = len(state["islands"])
    moves = []
    bests = [best(members(state, i)) for i in range(n)]
    for i, b in enumerate(bests):
        if b is None or n < 2:
            continue
        j = (i + 1) % n
        if b["id"] not in state["islands"][j]:
            state["islands"][j].append(b["id"])
            moves.append((b["id"], i, j))
    return moves


def reset(state: Dict[str, Any], rng: np.random.Generator) -> List[int]:
    """Empty the worse half of the islands and reseed each from a surviving island's best."""
    n = len(state["islands"])
    if n < 2:
        return []
    score = []
    for i in range(n):
        b = best(members(state, i))
        score.append(-np.inf if b is None else b["fitness"])
    order = sorted(range(n), key=lambda i: (score[i], i))
    losers, keepers = order[: n // 2], order[n // 2 :]
    for i in losers:
        donor = keepers[int(rng.integers(len(keepers)))]
        b = best(members(state, donor))
        state["islands"][i] = [b["id"]] if b is not None else list(state["islands"][i][:1])
    return losers
