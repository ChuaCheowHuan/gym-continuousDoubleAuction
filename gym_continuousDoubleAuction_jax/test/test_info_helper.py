"""The JAX info record equals gym-CDA's `InfoBuilder` dict, field by field.

Real traders after random steps, with their counters, drawdown and liquidation fields set to
varied values, went through gym-CDA's `InfoBuilder.set_info`; the state and its dicts are stored
in `golden/info_cases.json` (`golden/generate_env.py` (tag `rllib-final`)). The JAX `set_info` runs on the same state,
and every numeric field of every agent must agree (money in price units to float round-off), with
NaN where gym-CDA has `None`.
"""

import numpy as np
import pytest

import jax.numpy as jnp

from frozen import load, unpack
from gym_continuousDoubleAuction_jax.envs.exchg import info_helper as ih
from gym_continuousDoubleAuction_jax.envs.exchg import liquidation_helper as lh
from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh
from worldkit import state_from_packed

CASES = "info_cases.json"
LIQ = {
    "num_liquidations_step": "num_liquidations_step",
    "liquidated_book_qty_step": "liquidated_book_qty_step",
    "liquidated_adl_qty_step": "liquidated_adl_qty_step",
    "adl_qty_step": "adl_qty_step",
    "steps_left": "liquidation_steps_left",
}
ROUNDED = ("VWAP", "unrealised_pnl", "realised_pnl")
INFO_CASES = [(0, False), (1, False), (2, True)]
MAPPING = {
    "reward": "reward", "num_trades": "num_trades", "net_position": "net_position",
    "VWAP": "vwap", "carrying_vwap": "carrying_vwap", "cash": "cash",
    "cash_on_hold": "cash_on_hold", "position_val": "position_val", "drawdown": "drawdown",
    "max_nav": "max_nav", "num_trades_step": "num_trades_step",
    "num_passive_fills_step": "num_passive_fills_step",
    "order_step_placed": "order_step_placed", "num_rejected_step": "num_rejected_step",
    "num_unmatched_step": "num_unmatched_step", "num_obs_clipped_step": "num_obs_clipped_step",
    "num_liquidations_step": "num_liquidations_step",
    "liquidated_book_qty_step": "liquidated_book_qty_step",
    "liquidated_adl_qty_step": "liquidated_adl_qty_step", "adl_qty_step": "adl_qty_step",
    "liquidation_steps_left": "liquidation_steps_left", "realised_pnl": "realised_pnl",
    "unrealised_pnl": "unrealised_pnl", "fill_qty_step": "fill_qty_step",
    "fill_value_step": "fill_value_step",
}  # fmt: skip
MARKET = ("last_price", "best_bid", "best_ask", "spread")


@pytest.mark.parametrize("seed,one_sided", INFO_CASES)
def test_every_info_field_equals_gym_cdas(seed, one_sided):
    stored = load(CASES)[f"{seed}/{one_sided}"]
    book, accs = state_from_packed(stored["state"])
    n = accs.cash.shape[0]
    liq = lh.reset(n)._replace(**{k: jnp.array(stored["liq"][k], jnp.int64) for k in LIQ})
    pad = lambda x: jnp.concatenate([x, jnp.zeros((n - x.shape[0],) + x.shape[1:], x.dtype)])  # noqa: E731
    got = ih.set_info(
        accs,
        liq,
        pad(jnp.array(stored["reward"])),
        pad(jnp.asarray(unpack(stored["terms"]))),
        jnp.array(stored["drawdown"], jnp.int64),
        stored["mark2"],
        jnp.array(stored["passes"]),
        jnp.array(stored["clipped"]),
        book,
        stored["last_price"],
    )
    close = lambda a, b: abs(a - b) <= 1e-9 * max(1.0, abs(b))  # noqa: E731
    nonzero = {"unrealised": 0, "carrying": 0, "pass": 0, "none": 0}
    for i, want in enumerate(stored["infos"]):
        net = abs(int(want["net_position"]))
        for key, field in MAPPING.items():
            have = float(np.asarray(getattr(got, field))[i])
            # the entry price is held to a money unit per contract (register entry 18), so what
            # is computed from it can differ by a unit per contract held
            slack = 1e-8 * (1 + net) if key in ROUNDED else 0.0
            assert close(have, float(want[key])) or abs(have - want[key]) <= slack, (
                i,
                key,
                have,
                want[key],
            )
        assert close(float(got.nav[i]), float(want["NAV"]))
        assert bool(got.is_pass_action[i]) == want["is_pass_action"]
        for k, name in enumerate(rh.TERMS):
            assert close(float(got.reward_terms[i, k]), want["reward_terms"][name])
        nonzero["unrealised"] += want["unrealised_pnl"] != 0
        nonzero["carrying"] += want["carrying_vwap"] != 0
        nonzero["pass"] += want["is_pass_action"]
    for key in MARKET:
        want = stored["infos"][0][key]
        have = float(np.asarray(getattr(got, key)).reshape(-1)[0])
        if want is None:
            assert np.isnan(have), key
            nonzero["none"] += 1
        else:
            assert close(have, want), key
    assert nonzero["unrealised"] > 0 and nonzero["carrying"] > 0 and nonzero["pass"] > 0
    if one_sided:
        assert nonzero["none"] >= 2


def test_a_full_side_refuses_the_order_visibly_and_the_step_counts_it():
    """Issue #521: a book of 8 slots a side, and one agent bidding one level further away each step.
    The ninth bid finds no free slot. It used to vanish: counted as placed (and so charged the order
    penalty), not as rejected, nothing escrowed. It is now a rejection the agent sees, and the step's
    info counts the drop."""
    import jax

    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv as JaxEnv,
    )
    from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh

    env = JaxEnv(
        {"num_of_agents": 2, "init_cash": 1_000_000, "max_step": 40, "initial_price_min": 100,
         "initial_price_max": 100},
        book_capacity=8,
    )  # fmt: skip
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    step = jax.jit(env.step)
    rows = []
    for t in range(9):
        act = xh.Action(
            jnp.array([2, 0]), jnp.zeros(2, jnp.float32), jnp.array([t, 0]), jnp.array([1, 1]),
            jnp.array([0, 0]),
        )  # fmt: skip
        state, out = step(state, act, jax.random.PRNGKey(10 + t))
        i = out.info
        rows.append(
            (int(i.order_step_placed[0]), int(i.num_rejected_step[0]), float(i.cash_on_hold[0]),
             int(i.book_overflow_step), int(i.batch_dropped_step), int(i.tape_dropped_step))
        )  # fmt: skip
    assert int((state.book.qty[0] > 0).sum()) == 8 and int(state.book.overflow) == 1
    assert all(r[:2] == (1, 0) and r[3:] == (0, 0, 0) for r in rows[:8])  # eight bids rest
    placed, rejected, hold, overflow, batch, tape = rows[8]
    assert (placed, rejected, overflow, batch, tape) == (0, 1, 1, 0, 0)
    assert hold == rows[7][2]  # nothing escrowed for the dropped bid
