"""Time the JAX market alone and inside the PPO loop, for comparison with Stage 1a.

    python -m jax_bench.bench --mode env --envs 64 --steps 256 --iters 5
    python -m jax_bench.bench --mode ppo --envs 64 --steps 256 --minibatch 128 --iters 5

Compile time is reported apart and left out of the rates. Rates are env steps per
second, an env step being one step of a market of `N_AGENTS` agents, as in Stage 1a.
"""

from __future__ import annotations

import argparse
import json
import platform
import time

import jax
import jax.numpy as jnp

from . import market as mk
from . import ppo


def bench_env(envs: int, steps: int, iters: int, seed: int) -> dict:
    @jax.jit
    def run(states, key):
        def one(carry, _):
            states, key = carry
            key, k = jax.random.split(key)
            ks = jax.random.split(k, 3)
            actions = jnp.stack(
                [
                    jax.random.randint(ks[h], (envs, mk.N_AGENTS), 0, mk.ACTION_DIMS[h])
                    for h in range(3)
                ],
                axis=-1,
            ).astype(jnp.int32)
            obs = jax.vmap(mk.observe)(states, jax.random.split(k, envs))
            states, reward, _ = jax.vmap(mk.step_autoreset)(states, actions)
            return (states, key), reward.sum() + obs[..., 0].sum()

        (states, key), out = jax.lax.scan(one, (states, key), None, length=steps)
        return states, key, out.sum()

    key = jax.random.PRNGKey(seed)
    states = jax.vmap(mk.reset)(jax.random.split(key, envs))
    t0 = time.perf_counter()
    states, key, s = run(states, key)
    s.block_until_ready()
    compile_s = time.perf_counter() - t0
    times = []
    for _ in range(iters):
        t0 = time.perf_counter()
        states, key, s = run(states, key)
        s.block_until_ready()
        times.append(time.perf_counter() - t0)
    overflow = int(jnp.sum(states.book.overflow))
    return {
        "compile_s": round(compile_s, 2),
        "seconds_per_call": [round(t, 4) for t in times],
        "env_steps_per_s": round(envs * steps / min(times), 1),
        "book_overflow": overflow,
    }


def bench_ppo(envs: int, steps: int, minibatch: int, iters: int, seed: int) -> dict:
    init, collect, learn = ppo.make(envs, steps, minibatch)
    r = init(jax.random.PRNGKey(seed))
    t0 = time.perf_counter()
    r, traj, adv, ret = collect(r)
    jax.block_until_ready(adv)
    r = learn(r, traj, adv, ret)
    jax.block_until_ready(r.params)
    compile_s = time.perf_counter() - t0
    rows = []
    for _ in range(iters):
        t0 = time.perf_counter()
        r, traj, adv, ret = collect(r)
        jax.block_until_ready(adv)
        t1 = time.perf_counter()
        r = learn(r, traj, adv, ret)
        jax.block_until_ready(r.params)
        t2 = time.perf_counter()
        rows.append({"collect_s": round(t1 - t0, 3), "learn_s": round(t2 - t1, 3)})
    best = min(rows, key=lambda x: x["collect_s"] + x["learn_s"])
    n = envs * steps
    return {
        "compile_s": round(compile_s, 2),
        "iterations": rows,
        "env_steps_per_iteration": n,
        "sample_env_steps_per_s": round(n / best["collect_s"], 1),
        "end_to_end_env_steps_per_s": round(n / (best["collect_s"] + best["learn_s"]), 1),
    }


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mode", choices=("env", "ppo"), required=True)
    p.add_argument("--envs", type=int, required=True)
    p.add_argument("--steps", type=int, required=True)
    p.add_argument("--minibatch", type=int, default=128)
    p.add_argument("--iters", type=int, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=str, default=None)
    a = p.parse_args(argv)
    res = (
        bench_env(a.envs, a.steps, a.iters, a.seed)
        if a.mode == "env"
        else bench_ppo(a.envs, a.steps, a.minibatch, a.iters, a.seed)
    )
    res = {
        "mode": a.mode,
        "envs": a.envs,
        "steps": a.steps,
        "minibatch": a.minibatch if a.mode == "ppo" else None,
        "device": str(jax.devices()[0]),
        "jax": jax.__version__,
        "platform": platform.platform(),
        **res,
    }
    print(json.dumps(res))
    if a.out:
        with open(a.out, "a") as fh:
            fh.write(json.dumps(res) + "\n")


if __name__ == "__main__":
    main()
