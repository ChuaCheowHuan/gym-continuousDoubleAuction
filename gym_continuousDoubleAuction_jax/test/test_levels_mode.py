"""The `levels` book mode, as gym-CDA's (issue #535).

In `levels` mode the observation's book is the `k_rows` best occupied price levels of each side
(prices, sizes and occupancy, six rows) rather than sizes on a grid of ticks around the reference
price, and an action's price code names a level of the book as it stood at the start of the step,
or a "ghost" price stepped off the last trade when that level is empty. Whole episodes are run
against gym-CDA's env in that mode with the harness of `test_exchg_helper` (book, accounts,
observations, rewards and info equal after every step; gym-CDA's episodes are in
`golden/exchg_episodes.json`), and the pieces the episode does not pin by itself (the space, the
bounds, the layout stamp, the layout a width is read as) are compared with gym-CDA's, stored in
`golden/interface_cases.json` (`golden/generate_env.py` (tag `rllib-final`)).
"""

import numpy as np
import pytest

import jax.numpy as jnp

from frozen import load, unpack
from gym_continuousDoubleAuction_jax.envs import layout_version
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob
from gym_continuousDoubleAuction_jax.train.model.obs_layout import AmbiguousObsLayout, ObsLayout
from test_exchg_helper import BASE, SHOCKS, _run

LEVELS = {**BASE, "book_mode": "levels"}
#: key -> (env config, seed, steps, shocks, exo), as `test_exchg_helper.episodes`
LEVEL_EPISODES = {
    **{
        f"levels/sequential/{seed}": (
            {**LEVELS, "taker_fee_bps": 5, "maker_fee_bps": 1},
            seed,
            30,
            SHOCKS,
            None,
        )
        for seed in (0, 1)
    },  # fmt: skip
    "levels/batch/0": ({**LEVELS, "step_clearing": "batch"}, 0, 30, SHOCKS, None),
    "levels/tape/3": (
        {**LEVELS, "trade_history": 3, "matching_rule": "pro_rata", "max_step": 20},
        3,
        20,
        SHOCKS,
        None,
    ),
}
SPACE = {"num_of_agents": 4, "init_cash": 20000, "max_step": 6, "book_mode": "levels"}


def _episode(key):
    env_cfg, _seed, _steps, shocks, _exo = LEVEL_EPISODES[key]
    return _run(key, env_cfg, shocks=shocks)


@pytest.mark.parametrize("seed", [0, 1])
def test_sequential_steps_in_levels_mode_equal_gym_cdas(seed):
    seen = _episode(f"levels/sequential/{seed}")
    assert seen["steps"] >= 20 and seen["fills"] > 5, seen
    assert seen["term"] >= 1 and seen["liq"] >= 1, seen


def test_batch_clearing_in_levels_mode_equals_gym_cdas():
    seen = _episode("levels/batch/0")
    assert seen["steps"] >= 20 and seen["fills"] > 3, seen


def test_levels_mode_with_the_trade_tape_and_pro_rata_equals_gym_cdas():
    seen = _episode("levels/tape/3")
    assert seen["steps"] >= 15 and seen["fills"] > 3, seen


def test_the_space_and_bounds_in_levels_mode_equal_gym_cdas():
    stored = load("interface_cases.json")["levels_space"]
    env = continuousDoubleAuctionEnv(SPACE)
    assert env.obs_dim == stored["dim"] == 305
    low, high = sh.bounds(env.cfg.state)
    np.testing.assert_array_equal(low, unpack(stored["low"]))
    np.testing.assert_array_equal(high, unpack(stored["high"]))


def test_the_layout_stamp_in_levels_mode_equals_gym_cdas():
    stamp = load("interface_cases.json")["stamps"]["levels"]
    assert layout_version.layout_stamp(book_mode="levels") == stamp
    assert layout_version.layout_stamp(book_mode="levels") != layout_version.layout_stamp(
        book_mode="grid"
    )


def test_an_unknown_book_mode_is_refused_by_name():
    with pytest.raises(ValueError, match="book_mode"):
        sh.from_config(book_mode="ladder")
    with pytest.raises(ValueError, match="book_mode"):
        ah.from_config(book_mode="ladder")


def test_the_observation_layout_reads_levels_and_refuses_an_ambiguous_width():
    state = sh.from_config(book_mode="levels")
    layout = ObsLayout.from_state_config(state)
    assert (layout.book_mode, layout.book_rows, layout.k_rows) == ("levels", 6, state.k_rows)
    assert layout.flat_dim == 305
    assert ObsLayout.from_width(305).book_mode == "levels"
    assert ObsLayout.from_width(233).book_mode == "grid"
    # 569 floats are grid with n_hist 11 and levels with n_hist 8: never guessed
    with pytest.raises(AmbiguousObsLayout):
        ObsLayout.from_width(569)
    assert ObsLayout.from_width(569, book_mode="levels").n_hist == 8


def test_an_empty_level_quotes_a_ghost_price_off_the_last_trade():
    """In `levels` mode a code naming an empty level quotes `level + 1` ticks behind the last
    trade, moved by the offset; an occupied level quotes its own price. By hand: one bid level at
    98, last trade at 100.5 (a batch price, half a tick)."""
    cfg = ah.from_config(book_mode="levels")
    k = cfg.k_rows
    bids = jnp.zeros(k, jnp.int32).at[0].set(98)
    asks = jnp.zeros(k, jnp.int32)
    last2 = 201  # 100.5 in half-ticks
    price = lambda side, code, off: int(  # noqa: E731
        ah.set_price(cfg, side, code, off, 0, (bids, asks), last2)
    )
    neutral = cfg.neutral_offset
    assert price(ob.BID, 0, neutral) == 98  # the level's own price
    assert price(ob.BID, 0, neutral + 1) == 99  # one tick more aggressive
    # 100.5 - 2 = 98.5, rounded half up to 99
    assert price(ob.BID, 1, neutral) == 99
    # 100.5 + 1 = 101.5, rounded half up to 102; one tick more aggressive is 100.5, so 101
    assert price(ob.ASK, 0, neutral) == 102
    assert price(ob.ASK, 0, neutral + 1) == 101
    # never below one tick
    assert price(ob.BID, k - 1, 0) >= 1
