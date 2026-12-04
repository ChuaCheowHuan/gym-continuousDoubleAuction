"""Priority 3: faster L0 runs from config alone, and a profile of where an episode's time goes.

gym-CDA's own numbers: the env alone runs about 516 steps/s with random actions, training
samples at 86 to 112 steps/s, and the default config samples in the driver
(`num_env_runners` 0, one env). So most sampling time is outside the order book, and the first
lever is parallel sampling with batched inference, which changes no trajectory's dynamics:

- `num_env_runners`: sampling processes beside the learner;
- `num_envs_per_env_runner`: envs stepped together in each, so the policy runs on a batch;
- `sample_timeout_s`: raised to fit one iteration's sampling (gym-CDA's note on this key: a
  timed-out iteration trains on nothing).

The episode record is already off in every cda_rsi run (`--no-episode-data`).

`profile_env` runs one exogenous panel episode under cProfile and returns the top functions,
the plan's first step before any code change; `bench` times a few training iterations with and
without the preset (a run: on the PC, where the core count is the one that matters).
"""

from __future__ import annotations

import cProfile
import io
import os
import pstats
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

#: Measured single-runner sampling rate (gym-CDA docs/00), for the timeout only.
STEPS_PER_S_PER_RUNNER = 90.0
#: Envs per runner: enough to batch inference, few enough to keep one runner's memory small.
ENVS_PER_RUNNER = 4


def preset(cores: Optional[int] = None, parallel_runs: int = 1, max_step: int = 512) -> Dict:
    """Config overrides for one run, given the cores it may use (default: all, minus two)."""
    total = int(cores if cores is not None else (os.cpu_count() or 2))
    per_run = max(1, (total - 2) // max(1, int(parallel_runs)))
    runners = max(0, per_run - 1)  # one core stays with the learner
    from cda_rsi.l0.arms import batch_steps

    batch = batch_steps(max_step)
    rate = STEPS_PER_S_PER_RUNNER * max(1, runners)
    return {
        "num_env_runners": runners,
        "num_envs_per_env_runner": ENVS_PER_RUNNER,
        "sample_timeout_s": float(max(600.0, round(3.0 * batch / rate))),
    }


def profile_env(steps: int = 512, seed: int = 0, top: int = 20) -> Dict[str, Any]:
    """One exogenous panel episode (random seats) under cProfile: steps/s and the hot spots."""
    from cda_rsi.baseline import episodes

    env = episodes.exo_env(steps)
    seats = [{"kind": "random"}] * 6
    prof = cProfile.Profile()
    started = time.perf_counter()
    prof.enable()
    rec = episodes.run({"env": env, "seats": seats, "seed": seed})
    prof.disable()
    wall = time.perf_counter() - started
    stats = pstats.Stats(prof)
    rows: List[Dict[str, Any]] = []
    for (filename, line, func), (_cc, nc, tt, ct, _callers) in stats.stats.items():  # type: ignore[attr-defined]
        rows.append(
            {
                "function": f"{os.path.basename(filename)}:{line}({func})",
                "calls": int(nc),
                "tottime_s": float(tt),
                "cumtime_s": float(ct),
            }
        )
    rows.sort(key=lambda r: r["tottime_s"], reverse=True)
    buf = io.StringIO()
    pstats.Stats(prof, stream=buf).sort_stats("cumulative").print_stats(top)
    return {
        "steps": rec["steps"],
        "wall_s": wall,
        "steps_per_s": rec["steps"] / wall if wall else None,
        "top_tottime": rows[:top],
        "cumulative_text": buf.getvalue(),
    }


def bench(meta: Dict[str, Any], iters: int, log_dir: str, seed: int = 0) -> Dict[str, Any]:
    """Wall time of `iters` training iterations of an arm (a short run; on the PC)."""
    from cda_rsi.l0.config import train_args

    m = dict(meta, iters=int(iters))
    cmd = [sys.executable, "-m", "gym_continuousDoubleAuction.train.train"] + train_args(
        m, seed, log_dir
    )
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env.setdefault("CDA_LOG_LEVEL", "WARNING")
    started = time.perf_counter()
    code = subprocess.run(cmd, env=env, capture_output=True, text=True).returncode
    wall = time.perf_counter() - started
    from cda_rsi.l0.arms import batch_steps

    steps = int(iters) * batch_steps(int(meta["max_step"]))
    return {"iters": int(iters), "exit": code, "wall_s": wall, "env_steps_per_s": steps / wall}
