"""Equal compute: train a run to a budget, and find its checkpoint at equal env steps or wall-clock.

Methods differ in how much they sample per iteration (APPO's asynchronous sampler takes more
steps per iteration than PPO) and in how fast they run, so iterations are not a fair unit
(plan §2.1). A run is trained in chunks of iterations, restored between them, until it has
sampled `env_steps` *and* trained for `wall_s` seconds; every iteration is checkpointed, and the
comparison then takes, for each run, the last checkpoint within each budget.

Both quantities are read from gym-CDA's `progress.jsonl`: env steps from
`num_env_steps_sampled_lifetime`, wall-clock as the sum of `time_this_iter_s`, which leaves
out process start-up and restores, the same overhead for every method. Each row also carries
`trained_steps`, the module steps the Learner has trained on: APPO's and IMPALA's Learners run
behind their samplers, so a short run can sample thousands of steps and train on none, and
its score is then its initial weights'.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from cda_rsi import noise_floor

#: gym-CDA settings every budgeted run adds: a checkpoint every iteration, none pruned.
CHECKPOINT_EVERY_ITERATION = {"chkpt_freq": 1, "chkpt_keep": 0}


@dataclass(frozen=True)
class Budget:
    env_steps: int
    wall_s: Optional[float] = None

    def reached(self, steps: float, wall: float) -> bool:
        return steps >= self.env_steps and (self.wall_s is None or wall >= self.wall_s)

    def to_dict(self) -> Dict[str, Any]:
        return {"env_steps": int(self.env_steps), "wall_s": self.wall_s}


def progress_rows(train_dir: str, run_id: str) -> List[Dict[str, Any]]:
    """`(iteration, env_steps, wall_s)` per iteration, cumulative, from gym-CDA's progress log."""
    path = os.path.join(train_dir, run_id, "progress.jsonl")
    if not os.path.exists(path):
        return []
    rows: Dict[int, Dict[str, Any]] = {}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue  # a line cut by an interruption
            it = int(r["training_iteration"])
            learners = (r.get("learners") or {}).get("__all_modules__") or {}
            rows[it] = {
                "iteration": it,
                "env_steps": float(r.get("num_env_steps_sampled_lifetime") or 0.0),
                "iter_s": float(r.get("time_this_iter_s") or 0.0),
                "trained_steps": int(learners.get("num_module_steps_trained_lifetime") or 0),
            }
    out, wall = [], 0.0
    for it in sorted(rows):
        wall += rows[it]["iter_s"]
        out.append(
            {
                "iteration": it,
                "env_steps": rows[it]["env_steps"],
                "wall_s": wall,
                "trained_steps": rows[it]["trained_steps"],
            }
        )
    return out


def checkpoint_path(train_dir: str, iteration: int) -> str:
    return os.path.join(train_dir, "chkpt", f"iter_{iteration:05d}")


def select(
    rows: List[Dict[str, Any]], env_steps: Optional[float] = None, wall_s: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """The last row within the budget given (one of the two). None if even the first exceeds it."""
    if (env_steps is None) == (wall_s is None):
        raise ValueError("select by exactly one of env_steps and wall_s")
    key, limit = ("env_steps", env_steps) if env_steps is not None else ("wall_s", wall_s)
    within = [r for r in rows if r[key] <= float(limit)]
    return within[-1] if within else None


def train_to_budget(
    train_dir: str,
    seed: int,
    config: str,
    budget: Budget,
    tier: Mapping[str, int],
    trained: int,
    chunk_iters: int,
    log_path: str,
    max_chunks: int = 1000,
) -> List[Dict[str, Any]]:
    """Train `chunk_iters` iterations at a time, restoring, until `budget` is reached.

    Resumable: a run already past its budget trains nothing. Returns the progress rows.
    """
    os.makedirs(train_dir, exist_ok=True)
    run_id = f"seed{seed}"
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env.setdefault("CDA_LOG_LEVEL", "WARNING")
    for _ in range(max_chunks):
        rows = progress_rows(train_dir, run_id)
        last = rows[-1] if rows else {"env_steps": 0.0, "wall_s": 0.0}
        if budget.reached(last["env_steps"], last["wall_s"]):
            return rows
        cmd = noise_floor.train_command(
            seed, train_dir, dict(tier, iters=int(chunk_iters)), trained, config
        )
        if noise_floor.final_checkpoint(train_dir) is not None:
            cmd += ["--restore", "--iters-is-delta"]
        started = time.time()
        with open(log_path, "a") as log:
            log.write(f"\n# chunk at {time.strftime('%Y-%m-%d %H:%M:%S')}: {' '.join(cmd)}\n")
            log.flush()
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode
        if code != 0:
            raise RuntimeError(
                f"{train_dir}: trainer exit {code} after {time.time() - started:.0f}s"
            )
    raise RuntimeError(f"{train_dir}: budget {budget} not reached in {max_chunks} chunks")
