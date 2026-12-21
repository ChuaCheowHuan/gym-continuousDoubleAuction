"""Run the JAX CDA environment with uniformly random agents, no learning involved.

The counterpart of gym-CDA's `CDA_rand.py`, and the quickest check that the environment and the
matching engine work end to end:

    python gym_continuousDoubleAuction_jax/CDA_rand.py
    python gym_continuousDoubleAuction_jax/CDA_rand.py --steps 200 --agents 4 --envs 64

Defaults come from `config/cli_defaults.json` -> `cda_env_rand`, the same as gym-CDA's. With
`--envs N`, N environments run side by side under `vmap`.
"""

import argparse
import sys

import jax

if __package__ in (None, ""):  # run as a script: put the repository root on the path
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gym_continuousDoubleAuction_jax import config_loader  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (  # noqa: E402
    continuousDoubleAuctionEnv,
)


def _cli(key):
    return config_loader.cli_default("cda_env_rand", key)


def run_random(num_agents=None, max_step=None, init_cash=None, seed=None, n_envs=1):
    """Step the env with random actions until the first environment's episode ends or `max_step`
    steps pass. Returns the number of steps taken."""
    num_agents = _cli("num_agents") if num_agents is None else num_agents
    max_step = _cli("max_step") if max_step is None else max_step
    init_cash = _cli("init_cash") if init_cash is None else init_cash
    seed = 0 if seed is None else seed
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": num_agents, "init_cash": init_cash, "max_step": max_step}
    )
    keys = jax.random.split(jax.random.PRNGKey(seed), n_envs)
    states, _obs, _info = jax.jit(env.reset_batch)(keys)
    step = jax.jit(jax.vmap(lambda s, k: _random_step(env, s, k)))
    steps = 0
    for t in range(max_step):
        keys = jax.random.split(jax.random.fold_in(jax.random.PRNGKey(seed), t + 1), n_envs)
        states, done = step(states, keys)
        steps += 1
        if bool(done[0]):
            break
    return steps


def _random_step(env, state, key):
    k_act, k_step = jax.random.split(key)
    state, out = env.step_auto(state, env.sample_action(k_act), k_step)
    return state, out.done


def main(argv=None):
    p = argparse.ArgumentParser(description="Random-agent CDA simulation (JAX).")
    p.add_argument("--agents", type=int, default=_cli("num_agents"))
    p.add_argument("--steps", type=int, default=_cli("max_step"))
    p.add_argument("--init-cash", type=int, default=_cli("init_cash"))
    p.add_argument("--seed", type=int, default=_cli("seed") or 0)
    p.add_argument("--envs", type=int, default=1)
    args = p.parse_args(argv)
    steps = run_random(args.agents, args.steps, args.init_cash, args.seed, args.envs)
    print(
        f"completed {steps} steps with {args.agents} random agents in {args.envs} environment(s)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
