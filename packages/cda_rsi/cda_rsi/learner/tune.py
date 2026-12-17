"""The same tuning budget for every method (plan §2.1): random search, `trials` points per arm.

Trial 0 of every arm is its defaults (gym-CDA's values, the arm's own overrides), so tuning can
only find something at least as good as untuned on the validation split. The others are drawn
from the arm's search space with a generator seeded by the arm's name. Each trial trains one
seed to the tuning budget and is scored by the frozen evaluator; the best trial's settings are
what `phase3 run` trains with. The selection is on the validation split, so the comparison that
follows must be on new seeds (it is: `phase3 run` seeds differ from the tuning seed).
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence

from cda_rsi import noise_floor
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import common, menu

RESULTS = "tune.json"


def trials_for(arm: str, trials: int, base_seed: int) -> List[Dict[str, Any]]:
    """The arm's trial points: its defaults, then `trials - 1` random draws."""
    rng = common.rng(base_seed, "tune", arm)
    return [{}] + [menu.sample(arm, rng) for _ in range(max(0, trials - 1))]


def run(
    arms: Sequence[str],
    trials: int,
    budget: budget_mod.Budget,
    out: str,
    tier: str,
    trained: int,
    chunk_iters: int,
    workers: int,
    seed: int,
    base_seed: int,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Train and score every trial; resumable (a scored trial is skipped)."""
    menu.check(arms)
    path = os.path.join(out, RESULTS)
    results = common.read_json(path, {"budget": budget.to_dict(), "trials": {}})
    for arm in arms:
        for k, params in enumerate(trials_for(arm, trials, base_seed)):
            tag = f"{arm}/trial{k}"
            if tag in results["trials"]:
                continue
            run_dir = os.path.join(out, arm, f"trial{k}")
            os.makedirs(run_dir, exist_ok=True)
            overrides = menu.merge(
                menu.materialize(arm, params, extra), budget_mod.CHECKPOINT_EVERY_ITERATION
            )
            config = noise_floor.write_config(
                overrides, os.path.join(run_dir, "train_overrides.json")
            )
            train_dir = os.path.join(run_dir, "train")
            rows = budget_mod.train_to_budget(
                train_dir,
                seed,
                config,
                budget,
                noise_floor.TIERS[tier],
                trained,
                chunk_iters,
                os.path.join(run_dir, "train.log"),
            )
            pick = budget_mod.select(rows, env_steps=budget.env_steps) or rows[-1]
            ckpt = budget_mod.checkpoint_path(train_dir, pick["iteration"])
            scored = common.score_checkpoint(ckpt, f"tune/{tag}", workers)
            results["trials"][tag] = {
                "arm": arm,
                "trial": k,
                "params": params,
                "iteration": pick["iteration"],
                "env_steps": pick["env_steps"],
                "wall_s": pick["wall_s"],
                "trained_steps": pick.get("trained_steps", 0),
                "fitness": common.fitness(scored),
                "modules": scored,
            }
            common.write_json(results, path)
    return results


def best(results: Dict[str, Any], arm: str) -> Optional[Dict[str, Any]]:
    """The arm's best scored trial that trained, or None if none did.

    A trial whose Learner trained on nothing scored its initial weights, which says nothing
    about its settings (`budget.progress_rows`)."""
    rows = [
        t
        for t in results.get("trials", {}).values()
        if t["arm"] == arm and t["fitness"] is not None and t.get("trained_steps", 1) > 0
    ]
    return max(rows, key=lambda t: t["fitness"]) if rows else None


def best_params(out: str, arms: Sequence[str]) -> Dict[str, Dict[str, Any]]:
    """`{arm: params}` from a tuning directory; an arm never tuned takes its defaults."""
    results = common.read_json(os.path.join(out, RESULTS), {"trials": {}})
    chosen = {}
    for arm in arms:
        b = best(results, arm)
        chosen[arm] = dict(b["params"]) if b else {}
    return chosen
