"""How fast does the JAX environment step? (Phase 4)

Times `rollout` (random play under `step_auto`, one `lax.scan`) over a batch of environments, on
whatever device JAX has (`JAX_PLATFORMS=cpu` forces the CPU), and, with `--gym`, gym-CDA's own env
stepped one call at a time as the baseline. Reported: compile time, then the best of `--repeats`
timed runs, in environment steps per second (environments x steps / seconds).

    python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64 1024
    JAX_PLATFORMS=cpu python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64
    python gym_continuousDoubleAuction_jax/bench/env.py --gym --steps 300

Run it as a script. The package turns 64-bit mode on at import, as the money arrays need it.
"""

import argparse
import json
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _stub_gymnasium_if_missing():
    """The package imports gym-CDA's config loader, whose `__init__` registers a gymnasium env.
    Where gymnasium is not installed (the CUDA venv), a no-op `register` stands in: only the
    config loader is used from there."""
    try:
        import gymnasium  # noqa: F401
    except ImportError:
        for name in ("gymnasium", "gymnasium.envs", "gymnasium.envs.registration"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["gymnasium.envs.registration"].register = lambda *a, **k: None


def bench_jax(args):
    _stub_gymnasium_if_missing()
    import jax

    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    cfg = {"num_of_agents": args.agents, "init_cash": args.init_cash, "max_step": args.horizon}
    cfg.update({k: json.loads(v) for k, v in (s.split("=", 1) for s in args.set)})
    env = continuousDoubleAuctionEnv(cfg, book_capacity=args.capacity)
    out = []
    for n in args.envs:
        keys = jax.random.split(jax.random.PRNGKey(0), n)
        states, _, _ = jax.jit(env.reset_batch)(keys)
        if args.vmap_rollout:  # one scan per environment, `step_auto` resetting every step
            roll = jax.jit(jax.vmap(lambda s, k: env.rollout(s, k, args.steps)))
            fresh_keys = lambda seed, n=n: jax.random.split(jax.random.PRNGKey(seed), n)  # noqa: E731
        else:  # one scan over the batch, a fresh episode built only when one ends
            roll = jax.jit(lambda s, k: env.rollout_batch(s, k, args.steps))
            fresh_keys = lambda seed: jax.random.PRNGKey(seed)  # noqa: E731
        ks = fresh_keys(1)
        t0 = time.perf_counter()
        jax.block_until_ready(roll(states, ks))
        compile_s = time.perf_counter() - t0
        times = []
        for r in range(args.repeats):
            ks = fresh_keys(2 + r)
            t0 = time.perf_counter()
            jax.block_until_ready(roll(states, ks))
            times.append(time.perf_counter() - t0)
        best = min(times)
        stats = jax.devices()[0].memory_stats() or {}
        out.append(
            {
                "envs": n,
                "compile_s": round(compile_s, 2),
                "best_s": round(best, 4),
                "env_steps_per_s": int(n * args.steps / best),
                "per_env_step_us": round(best / (n * args.steps) * 1e6, 2),
                "peak_mem_mb": round(stats.get("peak_bytes_in_use", 0) / 2**20),
            }
        )
        print(json.dumps(out[-1]), flush=True)
    return {
        "backend": str(jax.devices()[0]),
        "agents": args.agents,
        "steps": args.steps,
        "rows": out,
    }


def bench_gym(args):

    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    env = continuousDoubleAuctionEnv(
        {"num_of_agents": args.agents, "init_cash": args.init_cash, "max_step": args.horizon}
    )
    best = None
    for r in range(args.repeats):
        env.reset(seed=r)
        for i, sp in enumerate(env.action_spaces.values()):
            sp.seed(r * 10 + i)
        t0, n = time.perf_counter(), 0
        while n < args.steps:
            if env.t_step >= env.episode_horizon or not env.agents:
                env.reset(seed=r + n)
            env.step({a: env.action_spaces[a].sample() for a in env.agents})
            n += 1
        dt = time.perf_counter() - t0
        best = dt if best is None else min(best, dt)
    row = {"envs": 1, "best_s": round(best, 3), "env_steps_per_s": int(args.steps / best),
           "per_env_step_us": round(best / args.steps * 1e6, 1)}  # fmt: skip
    print(json.dumps(row), flush=True)
    return {
        "backend": "gym-CDA (python, one env)",
        "agents": args.agents,
        "steps": args.steps,
        "rows": [row],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--envs", type=int, nargs="+", default=[1, 16, 256, 1024])
    ap.add_argument("--agents", type=int, default=4)
    ap.add_argument("--steps", type=int, default=100)
    ap.add_argument("--horizon", type=int, default=64)
    ap.add_argument("--init-cash", type=int, default=1000000)
    ap.add_argument("--capacity", type=int, default=None, help="book slots a side (the config's)")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument(
        "--set", nargs="*", default=[], help='env config keys, e.g. liquidation=\'"off"\''
    )
    ap.add_argument("--vmap-rollout", action="store_true", help="the older per-environment scan")
    ap.add_argument("--gym", action="store_true")
    ap.add_argument("--json", type=str, default=None)
    args = ap.parse_args()
    result = bench_gym(args) if args.gym else bench_jax(args)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
