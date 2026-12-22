"""The research layer's per-episode fees, fee tiers and matching draw (7f-ii): against `cda_selfplay`.

Recorded episodes of three agents under the three-head action with ranges on the fees and on the chance of pro-rata matching: the research
market's reset key, its drawn fee rates and tiers and whether the episode matched pro-rata, and after each of 30 steps its positions,
cash and fees, last price and book. The exchange is reset from the same key (`reset_from`, whose research key it is given), fed the same
actions and arrival order, and must draw the same fees and matching and reach the same positions, books and last price, with cash and fees equal
to the research market's accounting. A pro-rata episode run first-in first-out must differ, or the test would not be exercising the draw.
"""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.research import action as ra
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["action_ranges"]
INIT_CASH = 1_000_000


def _hexes(values):
    return np.asarray([float.fromhex(v) for v in values], np.float64)


def _env(ranges, matching="fifo", action=None):
    config = {
        "num_of_agents": 3, "init_cash": INIT_CASH, "max_step": 40, "initial_price_min": 1000,
        "initial_price_max": 1000, "maker_fee_bps": 40, "taker_fee_bps": 80, "matching_rule": matching,
        "research": {"action": action or {}, "value": {"value_step_sd": 0.0, "jump_prob": 0.0}, "reward": {}, "ranges": ranges},
    }  # fmt: skip
    return continuousDoubleAuctionEnv(config)


def _book_rows(book, side):
    price, qty = np.asarray(book.price[side]), np.asarray(book.qty[side])
    owner, time = np.asarray(book.owner[side]), np.asarray(book.time[side])
    sign = -1 if side == 0 else 1
    live = sorted(np.flatnonzero(qty > 0), key=lambda i: (sign * int(price[i]), int(time[i])))
    return [[int(price[i]), int(qty[i]), int(owner[i])] for i in live]


def _play(env, case, check=True):
    """Reset from the research market's key and play its steps; returns the number of steps at which anything differs."""
    state, _ = xh.reset_from(
        env.cfg, None, 1000.0, 40, 0.0, res_key=jnp.asarray(case["reset_key"], jnp.uint32)
    )
    step = jax.jit(
        lambda s, a, o, rk, cfg=env.cfg: xh.step_core(cfg, s, a, o, None, None, res_key=rk)
    )
    differing = 0
    for t, row in enumerate(case["steps"]):
        acts = np.asarray(row["actions"])
        action = ra.Action(*(jnp.asarray(acts[:, j], jnp.int32) for j in range(3)))
        state, _ = step(state, action, jnp.asarray(row["order"], jnp.int32), jax.random.PRNGKey(t))
        same = (
            np.asarray(state.accs.net_position[:3]).tolist() == row["pos"]
            and _book_rows(state.book, 0) == row["bid"]
            and _book_rows(state.book, 1) == row["ask"]
            and int(state.res.last) == row["last"]
        )
        if check:
            assert same, (case["ranges"], t)
            cash = (np.asarray(state.res.nav, np.float64) - INIT_CASH * money.UNIT) / money.UNIT
            cash = cash - np.asarray(row["pos"]) * float(state.res.value.value)
            np.testing.assert_allclose(
                cash, _hexes(row["cash"]), rtol=2e-6, atol=0.05, err_msg=str((case["ranges"], t))
            )
            fees = np.asarray(state.accs.fees_paid[:3], np.float64) / money.UNIT
            np.testing.assert_allclose(
                fees, _hexes(row["fees"]), rtol=2e-6, atol=0.02, err_msg=str((case["ranges"], t))
            )
        differing += int(not same)
    return differing


def test_the_exchange_draws_the_research_markets_fees_and_matching_and_reaches_its_markets():
    pro_rata_cases = 0
    for case in FIXTURE:
        env = _env(case["ranges"], action=case["config"])
        state, _ = xh.reset_from(
            env.cfg, None, 1000.0, 40, 0.0, res_key=jnp.asarray(case["reset_key"], jnp.uint32)
        )
        assert int(state.res.ep.pro_rata) == case["pro_rata"]
        np.testing.assert_allclose(
            np.asarray(state.res.ep.fee_mult), _hexes(case["fee_mult"]), rtol=2e-7, atol=0
        )  # a fused multiply-add, one rounding fewer
        # the accounts carry the drawn fee rates, tier included (4 decimals of a basis point)
        maker, taker = (np.asarray(x, np.float64) for x in _hexes(case["fees_bps"]))
        mult = np.asarray(state.res.ep.fee_mult, np.float64)
        np.testing.assert_array_equal(
            np.asarray(state.accs.maker_rate[:3]), np.rint(maker * mult * 1e4).astype(np.int64)
        )
        np.testing.assert_array_equal(
            np.asarray(state.accs.taker_rate[:3]), np.rint(taker * mult * 1e4).astype(np.int64)
        )
        assert _play(env, case) == 0
        pro_rata_cases += case["pro_rata"]
    assert pro_rata_cases >= 1 and any(
        c["pro_rata"] == 0 for c in FIXTURE
    )  # both matching rules were exercised


def test_a_pro_rata_episode_matched_first_in_first_out_would_differ():
    case = next(c for c in FIXTURE if c["pro_rata"])
    # without its pro-rata range the draw is first-in first-out; every other setting keeps its own key, so the rest of the draw is unchanged
    # (a harmless range on the value keeps the draw on)
    fifo_ranges = {k: v for k, v in case["ranges"].items() if k != "pro_rata_prob"} | {
        "value_step_sd": [1.0, 2.0]
    }
    env = _env(fifo_ranges, action=case["config"])
    state, _ = xh.reset_from(
        env.cfg, None, 1000.0, 40, 0.0, res_key=jnp.asarray(case["reset_key"], jnp.uint32)
    )
    assert int(state.res.ep.pro_rata) == 0 and env.cfg.matching_rule == 0
    assert _play(env, case, check=False) > 0


def test_a_run_without_fee_ranges_keeps_the_configured_fee_rates():
    env = _env({"value_step_sd": [1.0, 2.0]})
    state, _ = xh.reset_from(env.cfg, None, 1000.0, 40, 0.0, res_key=jax.random.PRNGKey(0))
    assert np.asarray(state.accs.maker_rate[:3]).tolist() == [money.rate_to_units(40)] * 3
    assert np.asarray(state.accs.taker_rate[:3]).tolist() == [money.rate_to_units(80)] * 3
    assert int(state.res.ep.pro_rata) == 0 and not env.cfg.research.fees_ranged()


def test_the_matching_rule_is_the_drawn_one_only_when_pro_rata_has_a_range():
    cfg = ro.from_config({"ranges": {"pro_rata_prob": [0.0, 1.0]}})
    drawn = ro.reset(cfg, jax.random.PRNGKey(0), 1000.0, 3, 20)
    forced = drawn._replace(ep=drawn.ep._replace(pro_rata=jnp.asarray(1, jnp.int32)))
    plain = drawn._replace(ep=drawn.ep._replace(pro_rata=jnp.asarray(0, jnp.int32)))
    assert int(ro.matching_rule(cfg, forced, 0)) == 1 and int(ro.matching_rule(cfg, plain, 1)) == 0
    static = ro.from_config({"ranges": {"value_step_sd": [1.0, 2.0]}})
    state = ro.reset(static, jax.random.PRNGKey(0), 1000.0, 3, 20)
    assert ro.matching_rule(static, state, 1) == 1 and ro.matching_rule(static, None, 0) == 0
    assert ro.matching_rule(ro.OFF, None, 1) == 1
    assert (
        config_loader.constants("jax_research")["fee_tier_spread"] == 0.0
        and config_loader.constants("jax_research")["pro_rata_prob"] == 0.0
    )


def test_a_pro_rata_range_with_batch_clearing_is_refused():
    with pytest.raises(NotImplementedError, match="batch clearing"):
        continuousDoubleAuctionEnv(
            {
                "num_of_agents": 3,
                "step_clearing": "batch",
                "research": {"ranges": {"pro_rata_prob": [0.0, 1.0]}},
            }
        )


def test_a_run_trains_with_fee_tiers_and_a_pro_rata_draw(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
        chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={
            "init_cash": 1000000, "initial_price_min": 1000, "initial_price_max": 1000, "maker_fee_bps": 40, "taker_fee_bps": 80,
            "research": {"signals": {}, "need": {}, "reward": {}, "action": {}, "ranges": {
                "maker_fee_bps": [10.0, 60.0], "taker_fee_bps": [20.0, 100.0], "fee_tier_spread": [0.1, 0.5], "pro_rata_prob": [0.3, 0.7]}},
        },
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
    )  # fmt: skip
    _, _, _, result = tr.train(cfg)
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0


def test_the_five_head_action_matches_pro_rata_when_the_draw_says_so():
    """With the exchange's own action an agent's order goes through the ordinary placement path, which takes the episode's rule too: an
    environment whose draw gives pro-rata plays exactly as one configured for pro-rata, and differently from first-in first-out."""

    def run(config, steps=120):
        env = continuousDoubleAuctionEnv(
            {
                "num_of_agents": 4,
                "init_cash": 1000000,
                "max_step": steps + 5,
                "initial_price_min": 1000,
                "initial_price_max": 1000,
                **config,
            }
        )
        state, _, _ = env.reset(jax.random.PRNGKey(0))
        step = jax.jit(env.step)
        books = []
        for t in range(steps):
            state, _ = step(
                state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(700 + t)
            )
            books.append(
                (
                    _book_rows(state.book, 0),
                    _book_rows(state.book, 1),
                    np.asarray(state.accs.net_position[:4]).tolist(),
                )
            )
        return state, books

    drawn_state, drawn = run({"research": {"ranges": {"pro_rata_prob": [0.999, 1.0]}}})
    assert int(drawn_state.res.ep.pro_rata) == 1
    _, static = run({"matching_rule": "pro_rata"})
    _, fifo = run({})
    assert drawn == static and drawn != fifo
