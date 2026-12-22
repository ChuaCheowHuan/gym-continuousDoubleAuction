"""The research layer's random seats and sitting out (7f-iii): against `cda_selfplay`.

Recorded episodes with three learning seats and random seats (some sitting out, some with ranges on the random seats' settings, on capital and on fees):
the research market's reset key, who took part, the random seats' rate, every seat's cap and tier, and after each of 40 steps every seat's position,
cash and fees, the last price and both sides of the book. The exchange is reset from the same key, given the same learning seats' actions, arrival order
and step key (the random seats' draws come from it), and must reach the same market: positions, books and last price exactly, cash and fees to the research
market's accounting.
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
from gym_continuousDoubleAuction_jax.envs.exchg import terminal_value as tv
from gym_continuousDoubleAuction_jax.envs.research import action as ra
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import seats as rs

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["seats"]
ROOT = GOLDEN.parents[2]
INIT_CASH = 1_000_000


def _hexes(values):
    return np.asarray([float.fromhex(v) for v in values], np.float64)


def _seat_keys(config):
    names = {"learning_seats_min": "learning_min"}
    return {
        names.get(k, k): v
        for k, v in config.items()
        if k
        in (
            "random_seats",
            "random_seats_min",
            "learning_seats_min",
            "random_order_prob_max",
            "random_max_size",
            "random_max_offset",
        )
    }


def _env(case):
    config = {
        "num_of_agents": 3, "init_cash": INIT_CASH, "max_step": 60, "initial_price_min": 1000, "initial_price_max": 1000,
        "maker_fee_bps": 40, "taker_fee_bps": 80,
        "research": {"action": {}, "seats": _seat_keys(case["config"]), "value": {"value_step_sd": 0.0, "jump_prob": 0.0},
                     "reward": {}, "ranges": case["ranges"]},
    }  # fmt: skip
    return continuousDoubleAuctionEnv(config)


def _book_rows(book, side):
    price, qty = np.asarray(book.price[side]), np.asarray(book.qty[side])
    owner, time = np.asarray(book.owner[side]), np.asarray(book.time[side])
    sign = -1 if side == 0 else 1
    live = sorted(np.flatnonzero(qty > 0), key=lambda i: (sign * int(price[i]), int(time[i])))
    return [[int(price[i]), int(qty[i]), int(owner[i])] for i in live]


def test_the_exchange_reaches_the_research_markets_seats_books_and_prices_on_recorded_episodes():
    random_traded = sat_out = 0
    for case in FIXTURE:
        env = _env(case)
        n, S = case["n"], case["seats"]
        state, obs = xh.reset_from(
            env.cfg, None, 1000.0, 60, 0.0, res_key=jnp.asarray(case["reset_key"], jnp.uint32)
        )
        assert np.asarray(state.res.active).tolist() == case["active"]
        np.testing.assert_allclose(
            float(state.res.rate), float.fromhex(case["rate"]), rtol=3e-7, atol=0
        )
        caps = (
            np.asarray(state.res.ep.seat_cap)
            if state.res.ep is not None
            else np.full(S, case["cap"][0])
        )
        assert caps.tolist() == case["cap"]
        assert np.asarray(state.done[:n]).tolist() == [not a for a in case["active"][:n]]
        assert not np.asarray(obs)[
            ~np.asarray(case["active"][:n])
        ].any()  # nothing for a seat that sits out
        active = np.asarray(case["active"])
        step = jax.jit(
            lambda s, a, o, rk, cfg=env.cfg: xh.step_core(cfg, s, a, o, None, None, res_key=rk)
        )
        for t, row in enumerate(case["steps"]):
            acts = np.asarray(row["actions"])
            action = ra.Action(*(jnp.asarray(acts[:, j], jnp.int32) for j in range(3)))
            perm = np.asarray(row["order"])
            order = perm[
                np.argsort(~active[perm], kind="stable")
            ]  # the seats that take part first, in the research market's order
            state, _ = step(
                state, action, jnp.asarray(order, jnp.int32), jnp.asarray(row["key"], jnp.uint32)
            )
            where = (case["config"], case["ranges"], t)
            assert np.asarray(state.accs.net_position[:S]).tolist() == row["pos"], where
            assert _book_rows(state.book, 0) == row["bid"], where
            assert _book_rows(state.book, 1) == row["ask"], where
            assert int(state.res.last) == row["last"], where
            nav = np.asarray(
                tv.settlement_nav(state.accs, float(state.res.value.value) / env.cfg.tick),
                np.float64,
            )
            cash = (nav[:S] - INIT_CASH * money.UNIT) / money.UNIT - np.asarray(row["pos"]) * float(
                state.res.value.value
            )
            np.testing.assert_allclose(
                cash, _hexes(row["cash"]), rtol=2e-6, atol=0.05, err_msg=str(where)
            )
            fees = np.asarray(state.accs.fees_paid[:S], np.float64) / money.UNIT
            np.testing.assert_allclose(
                fees, _hexes(row["fees"]), rtol=2e-6, atol=0.02, err_msg=str(where)
            )
            random_traded += int(any(row["pos"][n:]))
            assert not any(
                row["pos"][i] for i in range(S) if not case["active"][i]
            )  # a seat that sits out never trades
        sat_out += int(not all(case["active"]))
    assert random_traded > 40 and sat_out >= 2  # random seats traded and seats sat out


def test_the_random_seats_settings_are_parsed_and_every_bad_one_is_refused_by_name():
    core = json.loads(
        (ROOT / "packages/cda_selfplay/cda_selfplay/config/core_market.json").read_text()
    )
    ours = rs.from_config()
    assert (ours.random_seats, ours.random_seats_min, ours.random_order_prob_max) == (
        core["random_seats"],
        core["random_seats_min"],
        core["random_order_prob_max"],
    )
    assert (ours.random_max_size, ours.random_max_offset, ours.learning_min) == (
        core["random_max_size"],
        core["random_max_offset"],
        None,
    )
    assert set(config_loader.constants("jax_research")) >= set(rs.BOUNDS) - {"learning_min"}
    for name, bad in (
        ("random_seats", 17),
        ("random_seats", -1),
        ("random_order_prob_max", 1.5),
        ("random_max_size", 0),
        ("random_max_offset", 0),
        ("learning_min", 0),
        ("random_max_size", 1.5),
        ("random_seats", True),
    ):
        with pytest.raises(ValueError, match=name):
            rs.from_config(**{name: bad})
    with pytest.raises(ValueError, match="must not exceed random_seats"):
        rs.from_config(random_seats=1, random_seats_min=2)
    with pytest.raises(ValueError, match="unknown research seats settings"):
        rs.from_config(bots=3)
    with pytest.raises(ValueError, match="research.seats"):
        ro.from_config({"seats": 2})
    with pytest.raises(ValueError, match="random_max_size needs the seats overlay"):
        ro.from_config({"ranges": {"random_max_size": [2, 5]}})
    assert (
        ro.from_config({"seats": {}, "ranges": {"random_max_size": [2, 5]}}).n_random == 2
        and ro.OFF.n_random == 0
    )
    with pytest.raises(ValueError, match="learning_min"):
        continuousDoubleAuctionEnv({"num_of_agents": 3, "research": {"seats": {"learning_min": 4}}})
    with pytest.raises(NotImplementedError, match="exogenous"):
        continuousDoubleAuctionEnv(
            {"num_of_agents": 3, "exogenous": {"enabled": True}, "research": {"seats": {}}}
        )
    with pytest.raises(NotImplementedError, match="batch clearing"):
        continuousDoubleAuctionEnv(
            {"num_of_agents": 3, "step_clearing": "batch", "research": {"seats": {}}}
        )


def test_a_random_seat_acts_with_its_rate_and_sends_one_order_inside_its_room():
    keys = jax.random.split(jax.random.PRNGKey(0), 20000)
    pos = jnp.asarray(-8)
    orders = jax.vmap(lambda k: rs.order(k, 0.4, 5, 10, 12, pos))(keys)
    acts, bid, market = (np.asarray(x) for x in (orders.acts, orders.bid, orders.market))
    ticks, qty = np.asarray(orders.ticks), np.asarray(orders.quantity)
    assert (
        abs(acts.mean() - 0.4) < 0.01
        and abs(bid.mean() - 0.5) < 0.01
        and abs(market.mean() - 0.5) < 0.01
    )
    assert set(np.unique(ticks)) == {1, 2, 3, 4, 5}
    assert (qty[~acts] == 0).all() and qty[acts].max() == 10 and qty.min() == 0
    # a bid is cut to cap - position = 20, an ask to cap + position = 4
    asks = qty[acts & ~bid]
    assert asks.max() == 4 and (qty[acts & bid] <= 10).all() and (asks <= 4).all()
    over = jax.vmap(lambda k: rs.order(k, 1.0, 5, 10, 12, jnp.asarray(14)))(
        keys[:2000]
    )  # past the cap: no bid at all
    assert (np.asarray(over.quantity)[np.asarray(over.bid)] == 0).all()
    assert np.asarray(rs.draw_rate(rs.from_config(), jax.random.PRNGKey(1), 0.0)) == 0.0


def test_the_draw_of_who_takes_part_has_the_configured_counts_and_picks_seats_evenly():
    cfg = rs.from_config(random_seats=4, random_seats_min=1, learning_min=2)
    draws = np.asarray(
        jax.vmap(lambda k: rs.draw_active(cfg, k, 5))(jax.random.split(jax.random.PRNGKey(0), 6000))
    )
    learners, randoms = draws[:, :5].sum(1), draws[:, 5:].sum(1)
    assert learners.min() == 2 and learners.max() == 5 and randoms.min() == 1 and randoms.max() == 4
    assert abs(learners.mean() - 3.5) < 0.05 and abs(randoms.mean() - 2.5) < 0.05
    assert (
        np.abs(draws[:, :5].mean(0) - learners.mean() / 5) < 0.03
    ).all()  # every learning seat equally likely to be the one sitting out
    assert (
        rs.draw_active(rs.from_config(), jax.random.PRNGKey(0), 3).tolist()
        == [True] * 3 + [True] * 2
    )  # the defaults: everybody takes part


def _rollout(extra, steps=14, seed=0, agents=3, action=True):
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": agents, "init_cash": INIT_CASH, "max_step": steps + 2, "initial_price_min": 1000, "initial_price_max": 1000,
         "research": {"seats": {"random_seats": 3, "random_seats_min": 3, "learning_min": 2}, **({"action": {}} if action else {}), **extra}}
    )  # fmt: skip
    state, obs, _ = env.reset(jax.random.PRNGKey(seed))
    step = jax.jit(env.step)
    rows = []
    for t in range(steps):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(900 + t)
        )
        rows.append((state, out))
    return env, state, obs, rows


def test_a_seat_that_sits_out_has_no_observation_orders_reward_or_position():
    for action in (True, False):  # the three-head action and the exchange's own
        found = False
        for seed in range(20):
            env, state0, obs0, rows = _rollout({}, seed=seed, action=action)
            out = ~np.asarray(state0.res.active[:3])
            if out.any():
                found = True
                break
        assert found
        assert not np.asarray(obs0)[out].any()
        for state, step_out in rows:
            assert (
                not np.asarray(step_out.reported)[out].any()
                and not np.asarray(step_out.obs)[out].any()
            )
            assert (np.asarray(state.accs.net_position[:3])[out] == 0).all() and (
                np.asarray(step_out.reward)[out] == 0
            ).all()
            owners = {
                int(o)
                for side in (0, 1)
                for o, q in zip(state.book.owner[side], state.book.qty[side])
                if q > 0
            }
            assert not owners & set(np.flatnonzero(out).tolist())


def test_money_is_conserved_across_agents_and_random_seats():
    env, state, _, rows = _rollout({"reward": {}, "ranges": {"capital_mult": [0.5, 1.5]}}, steps=24)
    assert env.cfg.n_traders == 6
    for state, _out in rows:
        assert int(xh_nav_residual(state)) == 0
    assert any(
        np.asarray(s.accs.net_position[3:6]).any() for s, _ in rows
    )  # the random seats traded


def xh_nav_residual(state):
    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import nav_residual

    return nav_residual(state.accs)


def test_a_run_trains_with_random_seats_and_seats_sitting_out(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
        chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={
            "init_cash": 1000000, "initial_price_min": 1000, "initial_price_max": 1000,
            "research": {"signals": {}, "need": {}, "reward": {}, "action": {}, "seats": {"random_seats": 2, "random_seats_min": 1, "learning_min": 2}},
        },
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
    )  # fmt: skip
    _, _, _, result = tr.train(cfg)
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
    assert all(np.isfinite(v["return"]) for v in result["module_stats"].values())
