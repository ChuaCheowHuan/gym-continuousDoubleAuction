"""The JAX info record equals gym-CDA's `InfoBuilder` dict, field by field.

Real traders after random steps, with their counters, drawdown and liquidation fields set to
varied values, go through `InfoBuilder.set_info` and the JAX `set_info`; every numeric field of
every agent must agree (money in price units to float round-off), with NaN where gym-CDA has `None`.
"""

import numpy as np
import pytest

import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.envs.exchg.info_helper import InfoBuilder
from gym_continuousDoubleAuction_jax.envs.exchg import info_helper as ih
from gym_continuousDoubleAuction_jax.envs.exchg import liquidation_helper as lh
from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh
from worldkit import _round_units, accs_from_gym, book_from_gym

LIQ = {
    "num_liquidations_step": "num_liquidations_step",
    "liquidated_book_qty_step": "liquidated_book_qty_step",
    "liquidated_adl_qty_step": "liquidated_adl_qty_step",
    "adl_qty_step": "adl_qty_step",
    "steps_left": "liquidation_steps_left",
}


ROUNDED = ("VWAP", "unrealised_pnl", "realised_pnl")


def _env(seed, one_sided=False):
    env = continuousDoubleAuctionEnv({"num_of_agents": 5})
    env.reset(seed=seed)
    for space in env.action_spaces.values():
        space.seed(seed)
    for _ in range(25):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    if one_sided:
        for oid in list(env.LOB.asks.order_map):
            env.LOB.cancel_order("ask", oid)
    return env


@pytest.mark.parametrize("seed,one_sided", [(0, False), (1, False), (2, True)])
def test_every_info_field_equals_gym_cdas(seed, one_sided):
    env = _env(seed, one_sided)
    rng = np.random.default_rng(seed)
    for tr in env.agent_traders:
        a = tr.acc
        a.num_obs_clipped_step = int(rng.integers(0, 5))
        a.num_liquidations_step = int(rng.integers(0, 2))
        a.liquidated_book_qty_step = int(rng.integers(0, 9))
        a.liquidated_adl_qty_step = int(rng.integers(0, 9))
        a.adl_qty_step = int(rng.integers(0, 9))
        a.liquidation_steps_left = int(rng.integers(0, 4))
        a.order_step_placed = int(rng.integers(0, 4))
        a.num_rejected_step = int(rng.integers(0, 3))
        a.num_passive_fills_step = int(rng.integers(0, 3))
        a.drawdown = float(rng.integers(0, 5000)) / 10
    env.set_market_snapshot()
    mark = env.mark_price()
    passes = {f"agent_{t.ID}" for t in env.agent_traders if t.ID % 2 == 0}
    n = len(env.traders)
    accs, book = accs_from_gym(env.traders), book_from_gym(env.LOB)
    liq = lh.reset(n)._replace(
        **{
            k: jnp.array([int(getattr(t.acc, f)) for t in env.traders], jnp.int64)
            for k, f in LIQ.items()
        }
    )
    terms = jnp.array([[t.acc.reward_terms[k] for k in rh.TERMS] for t in env.agent_traders])
    pad = lambda x: jnp.concatenate([x, jnp.zeros((n - x.shape[0],) + x.shape[1:], x.dtype)])  # noqa: E731
    got = ih.set_info(
        accs,
        liq,
        pad(jnp.array([t.acc.reward for t in env.agent_traders])),
        pad(terms),
        jnp.array([_round_units(t.acc.drawdown) for t in env.traders], jnp.int64),
        int(mark * 2),
        jnp.array([f"agent_{t.ID}" in passes for t in env.traders]),
        jnp.array([t.acc.num_obs_clipped_step for t in env.traders]),
        book,
        env.last_price,
    )
    infos = {}
    for t in env.agent_traders:
        InfoBuilder().set_info(
            infos, t, mark=mark, pass_agents=passes, last_price=env.last_price,
            best_bid=env.best_bid, best_ask=env.best_ask, spread=env.spread, model_actions=None,
        )  # fmt: skip
    close = lambda a, b: abs(a - b) <= 1e-9 * max(1.0, abs(b))  # noqa: E731
    mapping = {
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
    nonzero = {"unrealised": 0, "carrying": 0, "pass": 0, "none": 0}
    for t in env.agent_traders:
        want = infos[f"agent_{t.ID}"]
        for key, field in mapping.items():
            have = float(np.asarray(getattr(got, field))[t.ID])
            # the entry price is held to a money unit per contract (register entry 18), so what
            # is computed from it can differ by a unit per contract held
            slack = 1e-8 * (1 + abs(int(t.acc.net_position))) if key in ROUNDED else 0.0
            assert close(have, float(want[key])) or abs(have - want[key]) <= slack, (
                t.ID,
                key,
                have,
                want[key],
            )
        assert close(float(got.nav[t.ID]), float(want["NAV"]))
        assert bool(got.is_pass_action[t.ID]) == want["is_pass_action"]
        for k, name in enumerate(rh.TERMS):
            assert close(float(got.reward_terms[t.ID, k]), want["reward_terms"][name])
        nonzero["unrealised"] += want["unrealised_pnl"] != 0
        nonzero["carrying"] += want["carrying_vwap"] != 0
        nonzero["pass"] += want["is_pass_action"]
    for key, field in (
        ("last_price", "last_price"),
        ("best_bid", "best_bid"),
        ("best_ask", "best_ask"),
        ("spread", "spread"),
    ):
        want = infos["agent_0"][key]
        have = float(np.asarray(getattr(got, field)).reshape(-1)[0])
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
