"""Seeded random play over a grid of market configs, checking the ledger every step.

    python .agents/skills/cda-ledger-invariants/scripts/scan_ledger.py [--seeds 160] [--steps 80]

For each of {sequential, batch} x {fees 0, 100 bps} x {liquidation off, market_adl} it plays
`--seeds` seeded episodes of gym-CDA (the JAX exchange) with uniformly random actions, all seeds at
once under `vmap`, and checks, after every step of every episode still running:

1. `nav_residual`: sum(NAV) + fees paid - starting cash == 0, exactly (integer money units);
2. cash + cash_on_hold >= 0 for every trader whose NAV is positive (a trader closed out
   under water owes the shortfall: that is its bankruptcy, not an overdraft);
3. best bid < best ask whenever both sides rest;
4. nothing was dropped for lack of room: the book side, the batch queue and the tape (the JAX
   exchange's fixed sizes; a compiled step cannot raise, so this is the counterpart of the
   reference's "step raises nothing").

Prints one row per config: agent-steps checked, hits per invariant, the seeds that hit and the
worst value (in contracts' worth of cash, 10^-8 units scaled). Exit status is 1 if any invariant
failed. Run it before and after a change to the book, the accounts, fees or liquidation (stash the
source to get "before").
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))  # the repository root

import jax  # noqa: E402
import jax.numpy as jnp  # noqa: E402
import numpy as np  # noqa: E402

from gym_continuousDoubleAuction_jax.envs.account import money  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (  # noqa: E402
    continuousDoubleAuctionEnv,
    nav_residual,
)

GRID = {
    "step_clearing": ["sequential", "batch"],
    "fees": [(0, 0), (100, 100)],
    "liquidation": ["off", "market_adl"],
}


def _config(step_clearing, fees, liquidation, agents, cash):
    maker, taker = fees
    return {
        "num_of_agents": agents,
        "init_cash": cash,
        "max_step": 10**6,
        "initial_price_min": 20,
        "initial_price_max": 60,
        "step_clearing": step_clearing,
        "maker_fee_bps": maker,
        "taker_fee_bps": taker,
        "liquidation": liquidation,
    }


def _crossed(book):
    """Whether the best resting bid is at or above the best resting ask (both sides resting)."""
    live = book.qty > 0
    bid = jnp.max(jnp.where(live[0], book.price[0], -1))
    ask = jnp.min(jnp.where(live[1], book.price[1], 2**30))
    return (bid >= 0) & (ask < 2**30) & (bid >= ask)


def step_key(seed, t):
    """Step `t`'s key of episode `seed`: the same whatever else is running."""
    return jax.random.fold_in(jax.random.PRNGKey(seed), t)


def scan(cfg, seeds, steps):
    env = continuousDoubleAuctionEnv(cfg)
    n = env.cfg.n_agents

    def one(state, key):
        k_act, k_step = jax.random.split(key)
        new, out = env.step(state, env.sample_action(k_act), k_step)
        accs = new.accs
        free = (accs.cash + accs.cash_on_hold)[:n]
        overdraft = (free < 0) & (accs.nav[:n] > 0)
        dropped = (
            out.info.book_overflow_step.sum()
            + out.info.batch_dropped_step.sum()
            + out.info.tape_dropped_step.sum()
        )
        over = out.all_terminated | out.all_truncated
        checks = (
            nav_residual(accs) != 0,
            overdraft.sum(),
            _crossed(new.book),
            dropped > 0,
            jnp.min(jnp.where(overdraft, free, 0)),
        )
        return new, over, checks

    step = jax.jit(jax.vmap(one))
    keys = jax.vmap(jax.random.PRNGKey)(jnp.arange(seeds))
    states, _obs, _info = jax.jit(jax.vmap(env.reset))(keys)
    running = np.ones(seeds, bool)
    hits = {"nav": 0, "cash": 0, "crossed": 0, "dropped": 0}
    bad_seeds, worst, agent_steps = set(), 0, 0
    for t in range(steps):
        if not running.any():
            break
        step_keys = jax.vmap(step_key, in_axes=(0, None))(jnp.arange(seeds), t + 1)
        states, over, (nav_bad, cash_bad, crossed, dropped, low) = step(states, step_keys)
        nav_bad, cash_bad, crossed, dropped, low = (
            np.asarray(x) for x in (nav_bad, cash_bad, crossed, dropped, low)
        )
        agent_steps += int(running.sum()) * n
        for name, bad in (
            ("nav", nav_bad),
            ("cash", cash_bad),
            ("crossed", crossed),
            ("dropped", dropped),
        ):
            mask = running & (bad > 0)
            hits[name] += int(np.where(mask, bad, 0).sum()) if name == "cash" else int(mask.sum())
            bad_seeds.update(np.flatnonzero(mask).tolist())
        worst = min(worst, int(np.where(running, low, 0).min()))
        running &= ~np.asarray(over)
    return agent_steps, hits, sorted(bad_seeds), worst


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--seeds", type=int, default=160)
    p.add_argument("--steps", type=int, default=80)
    p.add_argument("--agents", type=int, default=4)
    p.add_argument("--cash", type=int, default=3000)
    args = p.parse_args(argv)

    failed = False
    print("clearing    fees  liquidation  agent-steps  nav  cash<0  crossed  dropped  worst  seeds")
    for clearing, fees, liq in itertools.product(*GRID.values()):
        cfg = _config(clearing, fees, liq, args.agents, args.cash)
        n, hits, seeds, worst = scan(cfg, args.seeds, args.steps)
        failed |= any(hits.values())
        print(
            f"{clearing:<11} {fees[1]:>4}  {liq:<11}  {n:>11}  {hits['nav']:>3}  {hits['cash']:>6}"
            f"  {hits['crossed']:>7}  {hits['dropped']:>7}  {worst / money.UNIT:>5.2f}  {seeds[:8]}"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
