"""Stage 1a: where does gym-CDA's env spend its time?

Builds the env exactly as training builds it (`TrainConfig().env_config`), steps it
with random actions from its own action spaces, and reports env steps per second and,
under cProfile, the share of env time spent in each part of `envs/`. Action sampling
is timed separately and left out of the env's share.

    python packages/cda_selfplay/scripts/profile_env.py --steps 2000 --seed 0 --out OUT.json
"""

from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import time

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction.train.config import TrainConfig

#: Parts of envs/, matched against a profiled function's file path (first match wins).
PARTS = (
    ("order book and matching", ("envs" + os.sep + "orderbook",)),
    ("accounts", ("envs" + os.sep + "account",)),
    ("agents", ("envs" + os.sep + "agent",)),
    ("exchange, observation and action handling", ("envs" + os.sep + "exchg",)),
    ("env step wrapper", ("continuousDoubleAuction_env.py", "settings.py")),
)


def _part(path: str) -> str:
    for name, needles in PARTS:
        if any(n in path for n in needles):
            return name
    return "other (numpy, gymnasium, stdlib)"


def run(steps: int, seed: int) -> dict:
    cfg = TrainConfig()
    env = continuousDoubleAuctionEnv(cfg.env_config)
    env.reset(seed=seed)
    for agent_id in env.agents:
        env.action_spaces[agent_id].seed(seed)
    actions_list = []
    t0 = time.perf_counter()
    for _ in range(steps):
        actions_list.append({a: env.action_spaces[a].sample() for a in env.agents})
    sample_s = time.perf_counter() - t0

    prof = cProfile.Profile()
    done = 0
    t0 = time.perf_counter()
    prof.enable()
    for actions in actions_list:
        _, _, term, trunc, _ = env.step(actions)
        done += 1
        if term.get("__all__") or trunc.get("__all__"):
            env.reset(seed=seed + done)
    prof.disable()
    wall = time.perf_counter() - t0

    stats = pstats.Stats(prof)
    tottime: dict = {}
    total = 0.0
    for (path, _line, _fn), (_cc, _nc, tt, _ct, _callers) in stats.stats.items():
        tottime[_part(path)] = tottime.get(_part(path), 0.0) + tt
        total += tt
    share = {k: round(v / total, 4) for k, v in sorted(tottime.items(), key=lambda x: -x[1])}
    # Unprofiled throughput, measured on a fresh env so cProfile's overhead is not in it.
    env2 = continuousDoubleAuctionEnv(cfg.env_config)
    env2.reset(seed=seed)
    t0 = time.perf_counter()
    for i, actions in enumerate(actions_list):
        _, _, term, trunc, _ = env2.step(actions)
        if term.get("__all__") or trunc.get("__all__"):
            env2.reset(seed=seed + i)
    plain = time.perf_counter() - t0
    return {
        "num_agents": cfg.num_agents,
        "max_step": cfg.max_step,
        "steps": steps,
        "env_steps_per_s": round(steps / plain, 1),
        "agent_steps_per_s": round(steps * len(env.agents) / plain, 1),
        "env_steps_per_s_under_profiler": round(steps / wall, 1),
        "action_sampling_s_per_step": round(sample_s / steps, 6),
        "share_of_env_time": share,
    }


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--steps", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--out", type=str, required=True)
    args = p.parse_args(argv)
    result = run(args.steps, args.seed)
    with open(args.out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
