"""Mixed-method leagues (plan §2.1): agents trained by different learning methods in one market.

One RLlib run trains with one algorithm, but a frozen module from any run loads the same way
(gym-CDA's `probe.features.load_module`), so the members of Phase 2's population can come from
runs with different methods. Two steps:

1. **Cross-play.** The final modules of every arm's comparison runs form a population. Every
   pair plays Phase 2's meta-game (`curriculum.meta.extend_payoffs`: alternating seats, the
   protocol's noise seats, settlement return), and the member matrix is averaged into a method
   by method matrix: entry (a, b) is how a's agents do against b's. Its max-entropy Nash
   (`evaluator.crossplay.nash_average`) is the mixed league's verdict on which method's agents
   hold up against the others, robust to cycles.
2. **Training in it.** Each arm then trains on from its own final weights (gym-CDA's
   `init_weights_from`) with the `rsi_curriculum` extension, its opponent seats drawn from the
   mixed population by the member Nash. The extension wraps only the env, so it runs under every
   algorithm. Those runs are scored by the frozen evaluator like any other.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.curriculum import extension
from cda_rsi.curriculum import meta as meta_mod
from cda_rsi.curriculum import state as state_mod
from cda_rsi.evaluator import crossplay
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import common, menu

STATE = "league_state.json"
RESULT = "league.json"


def members(checkpoints: Mapping[str, Mapping[int, str]]) -> List[Dict[str, Any]]:
    """`{arm: {seed: checkpoint}}` to population members, one per trainable module."""
    out = []
    for arm in sorted(checkpoints):
        for seed in sorted(checkpoints[arm]):
            ckpt = checkpoints[arm][seed]
            for module in noise_floor.trainable_modules(ckpt):
                out.append(
                    {
                        "name": f"{arm}/seed{seed}:{module}",
                        "kind": "module",
                        "checkpoint": os.path.abspath(ckpt),
                        "module_id": module,
                        "arm": arm,
                        "algorithm": menu.algorithm_of(arm),
                    }
                )
    return out


def method_matrix(payoffs: Mapping[str, Any], pop: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Average the member matrix into arms: (a, b) is the mean over a-members vs b-members.

    A member never plays itself; two members of one arm (other seeds or modules) do, so the
    diagonal is how an arm does against its own kind.
    """
    arm_of = {m["name"]: m["arm"] for m in pop}
    names = list(payoffs["names"])
    mat = np.asarray(payoffs["matrix"], float)
    arms = sorted(set(arm_of.values()))
    idx = {a: [i for i, n in enumerate(names) if arm_of.get(n) == a] for a in arms}
    out = np.zeros((len(arms), len(arms)))
    for i, a in enumerate(arms):
        for j, b in enumerate(arms):
            vals = [mat[p, q] for p in idx[a] for q in idx[b] if p != q]
            out[i, j] = float(np.mean(vals)) if vals else 0.0
    nash, _ = crossplay.nash_average(out) if len(arms) > 1 else (np.ones(1), None)
    return {
        "arms": arms,
        "matrix": out.tolist(),
        "nash": {a: float(w) for a, w in zip(arms, nash)},
        "mean_vs_others": {
            a: float(np.mean([out[i, j] for j in range(len(arms)) if j != i]))
            if len(arms) > 1
            else None
            for i, a in enumerate(arms)
        },
    }


def build(
    checkpoints: Mapping[str, Mapping[int, str]],
    out: str,
    protocol: Mapping[str, Any],
    steps: int,
    episodes: int,
    workers: int,
    base_seed: int,
    mix_uniform: float = 0.1,
) -> Dict[str, Any]:
    """Cross-play the population; write the curriculum state the training step reads."""
    pop = members(checkpoints)
    state = state_mod.initial("mixed")
    state["population"] = [{k: v for k, v in m.items()} for m in pop]
    state["payoffs"] = meta_mod.extend_payoffs(
        state, [m["name"] for m in pop], protocol, steps, episodes, workers, base_seed
    )
    nash = meta_mod.solve(state["payoffs"])
    state["opponent_mix"] = meta_mod.blend(nash, mix_uniform)
    state_mod.write(state, os.path.join(out, STATE))
    result = {
        "members": [m["name"] for m in pop],
        "member_nash": {e["member"]: e["weight"] for e in nash},
        "methods": method_matrix(state["payoffs"], pop),
        "invariant_hits": state["payoffs"].get("invariant_hits", 0),
    }
    common.write_json(result, os.path.join(out, RESULT))
    return result


def train_in(
    arms: Sequence[str],
    params: Mapping[str, Mapping[str, Any]],
    starts: Mapping[str, Mapping[int, str]],
    out: str,
    budget: budget_mod.Budget,
    tier: str,
    trained: int,
    chunk_iters: int,
    workers: int,
    arm_extra: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Each arm and seed trains on from its own weights against the mixed population.

    `arm_extra[arm]` is laid over the arm's overrides first (the learned rule's weights)."""
    state_file = os.path.abspath(os.path.join(out, STATE))
    if not os.path.exists(state_file):
        raise FileNotFoundError(f"{state_file}: run `phase3 league build` first")
    rows = []
    for arm in arms:
        for seed, ckpt in sorted(starts[arm].items()):
            rdir = os.path.join(out, "train", arm, f"seed{seed}")
            os.makedirs(rdir, exist_ok=True)
            extra = {
                "init_weights_from": common.module_dirs(ckpt),
                "extensions_enabled": [extension.NAME],
                "extension_settings": {
                    extension.NAME: {"state_file": state_file, "trained_seats": trained}
                },
            }
            extra = menu.merge((arm_extra or {}).get(arm, {}), extra)
            overrides = menu.merge(
                menu.materialize(arm, params.get(arm), extra), budget_mod.CHECKPOINT_EVERY_ITERATION
            )
            config = noise_floor.write_config(overrides, os.path.join(rdir, "train_overrides.json"))
            train_dir = os.path.join(rdir, "train")
            progress = budget_mod.train_to_budget(
                train_dir,
                seed,
                config,
                budget,
                noise_floor.TIERS[tier],
                trained,
                chunk_iters,
                os.path.join(rdir, "train.log"),
            )
            final = budget_mod.checkpoint_path(train_dir, progress[-1]["iteration"])
            scored = common.score_checkpoint(final, f"league/{arm}/seed{seed}", workers)
            rows.append(
                {
                    "arm": arm,
                    "seed": seed,
                    "checkpoint": final,
                    "fitness": common.fitness(scored),
                    "modules": scored,
                }
            )
    common.write_json(rows, os.path.join(out, "league_train.json"))
    return rows


def default_protocol() -> Dict[str, Any]:
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.load_panel()["protocol"]


def checkpoints_from(
    compare_scores: Sequence[Mapping[str, Any]], kind: str = "env_steps"
) -> Dict[str, Dict[int, str]]:
    """`{arm: {seed: checkpoint}}` at one budget, from `phase3 score`'s rows."""
    out: Dict[str, Dict[int, str]] = {}
    for r in compare_scores:
        if r["budget"] == kind:
            out.setdefault(r["arm"], {})[int(r["seed"])] = r["checkpoint"]
    return out
