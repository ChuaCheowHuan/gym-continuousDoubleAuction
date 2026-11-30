"""Meta-training the learned update rule in this market: evolution strategies over its weights.

The rule is `learned_rule`'s weighted policy objective. Its fitness is what the plan scores
everything by: the frozen evaluator's validation score of agents trained with it. Each
generation draws `pairs` Gaussian directions and trains one lifetime (`lifetime_steps` env
steps, the same seed for every candidate of the generation, so they differ only in the rule) at
`theta + sigma * eps` and `theta - sigma * eps`. The update is OpenAI-ES's (Salimans et al.
2017) with centred ranks:

    theta <- theta + lr / (2 * pairs * sigma) * sum_i rank_i * eps_i

starting from PPO's objective, so generation 0's mean is PPO. A candidate whose agents break an
invariant gets the lowest rank. The state file keeps every candidate's score, so the loop resumes
where it stopped and the history shows whether the rule moved away from PPO and why.

This is the cheap, in-domain end of RQ3's "meta-trained rule": a handful of parameters and
short lifetimes, on a CPU. A learned optimiser or a DiscoRL-sized rule is cloud-GPU work (plan
§10) and would reuse this loop with a different parametrisation.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import common, learned_rule, menu

STATE = "meta_state.json"
THETA = "theta.json"

DEFAULTS: Dict[str, Any] = {
    "generations": 10,
    "pairs": 4,
    "sigma": 0.1,
    "lr": 0.05,
    "lifetime_steps": 20480,  # 10 standard-tier PPO iterations
    "chunk_iters": 10,
    "base_seed": 20261204,
}


def settings(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown meta setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    return out


def initial(cfg: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "generation": 0,
        "theta": list(learned_rule.PPO_WEIGHTS),
        "features": list(learned_rule.FEATURES),
        "settings": cfg,
        "history": [],
    }


def directions(gen: int, pairs: int, dim: int, base_seed: int) -> np.ndarray:
    return common.rng(base_seed, "meta", gen).standard_normal((pairs, dim))


def candidates(theta: List[float], eps: np.ndarray, sigma: float) -> List[List[float]]:
    """`+eps_0, -eps_0, +eps_1, -eps_1, ...` around `theta`."""
    t = np.asarray(theta, float)
    out = []
    for e in eps:
        out.append((t + sigma * e).tolist())
        out.append((t - sigma * e).tolist())
    return out


def centred_ranks(fitness: List[Optional[float]]) -> np.ndarray:
    """Ranks scaled to [-0.5, 0.5]; None (unfit) ranks lowest."""
    n = len(fitness)
    vals = np.array([-np.inf if f is None else f for f in fitness], float)
    ranks = np.empty(n)
    ranks[np.argsort(vals, kind="stable")] = np.arange(n)
    return ranks / max(n - 1, 1) - 0.5


def update(theta: List[float], eps: np.ndarray, fitness: List[Optional[float]], cfg) -> List[float]:
    r = centred_ranks(fitness)
    pairs = eps.shape[0]
    grad = sum((r[2 * i] - r[2 * i + 1]) * eps[i] for i in range(pairs))
    step = float(cfg["lr"]) / (2 * pairs * float(cfg["sigma"])) * grad
    return (np.asarray(theta, float) + step).tolist()


def run(
    out: str,
    tier: str,
    trained: int,
    workers: int,
    cfg: Dict[str, Any],
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    path = os.path.join(out, STATE)
    state = common.read_json(path) or initial(cfg)
    dim = len(learned_rule.FEATURES)
    for gen in range(int(state["generation"]), int(cfg["generations"])):
        eps = directions(gen, int(cfg["pairs"]), dim, int(cfg["base_seed"]))
        cands = candidates(state["theta"], eps, float(cfg["sigma"]))
        record = next((h for h in state["history"] if h["generation"] == gen), None)
        if record is None:
            record = {"generation": gen, "theta": list(state["theta"]), "candidates": []}
            state["history"].append(record)
        seed = int(common.key(f"{cfg['base_seed']}/meta/{gen}") % 100000)
        for c, weights in enumerate(cands):
            if c < len(record["candidates"]):
                continue
            rdir = os.path.join(out, f"gen{gen}", f"cand{c}")
            os.makedirs(rdir, exist_ok=True)
            rule = {"extension_settings": {learned_rule.NAME: {"weights": weights}}}
            overrides = menu.merge(
                menu.materialize("learned_rule", None, menu.merge(extra or {}, rule)),
                budget_mod.CHECKPOINT_EVERY_ITERATION,
            )
            config = noise_floor.write_config(overrides, os.path.join(rdir, "train_overrides.json"))
            train_dir = os.path.join(rdir, "train")
            rows = budget_mod.train_to_budget(
                train_dir,
                seed,
                config,
                budget_mod.Budget(env_steps=int(cfg["lifetime_steps"])),
                noise_floor.TIERS[tier],
                trained,
                int(cfg["chunk_iters"]),
                os.path.join(rdir, "train.log"),
            )
            ckpt = budget_mod.checkpoint_path(train_dir, rows[-1]["iteration"])
            scored = common.score_checkpoint(ckpt, f"meta/g{gen}/c{c}", workers)
            record["candidates"].append(
                {"weights": weights, "fitness": common.fitness(scored), "checkpoint": ckpt}
            )
            common.write_json(state, path)
        fits = [c["fitness"] for c in record["candidates"]]
        state["theta"] = update(state["theta"], eps, fits, cfg)
        record["theta_next"] = list(state["theta"])
        state["generation"] = gen + 1
        common.write_json(state, path)
        common.write_json(
            {
                "weights": state["theta"],
                "features": list(learned_rule.FEATURES),
                "generation": gen + 1,
            },
            os.path.join(out, THETA),
        )
        print(f"meta gen {gen}: theta {np.round(state['theta'], 3).tolist()}", flush=True)
    return state


def load_theta(path: str) -> List[float]:
    data = common.read_json(path)
    if data is None:
        raise FileNotFoundError(path)
    w = list(data["weights"])
    if len(w) != len(learned_rule.FEATURES):
        raise ValueError(f"{path}: {len(w)} weights, expected {len(learned_rule.FEATURES)}")
    return w
