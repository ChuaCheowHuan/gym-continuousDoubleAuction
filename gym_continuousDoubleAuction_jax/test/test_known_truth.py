"""The known-truth markets (7g-ii), against `cda_selfplay.known_truth` on recorded K1 episodes: the told seat is told the value, has no need, and its scripted
action (buy past three taker fees below the value, sell past three above, else hold) is the research market's on every state of the episode."""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.research import action as ra
from gym_continuousDoubleAuction_jax.envs.research import signals as sg
from gym_continuousDoubleAuction_jax.train import instruments as ins
from gym_continuousDoubleAuction_jax.train import known_truth as kt

FIXTURE = json.loads(
    (Path(__file__).resolve().parent / "golden" / "research_record.json").read_text()
)["told"]
SEAT_KEYS = (
    "random_seats",
    "random_seats_min",
    "random_order_prob_max",
    "random_max_size",
    "random_max_offset",
    "learning_seats_min",
)


def _env(case, **extra):
    seats = {
        ("learning_min" if k == "learning_seats_min" else k): v
        for k, v in case["config"].items()
        if k in SEAT_KEYS
    }
    research = {
        "action": {},
        "need": {},
        "seats": seats,
        "value": {},
        "signals": {"signal_sd_high": 1e-6},
        "instruments": {},
        "ranges": case["ranges"],
        **extra,
    }
    return continuousDoubleAuctionEnv(
        {
            "num_of_agents": 3,
            "init_cash": 1_000_000,
            "max_step": 40,
            "max_step_min": 40,
            "max_step_max": 40,
            "initial_price_min": 1000,
            "initial_price_max": 1000,
            "maker_fee_bps": 40,
            "taker_fee_bps": 80,
            "research": research,
        }  # fmt: skip
    )


def test_the_told_seat_is_told_the_value_has_no_need_and_takes_part():
    for case in FIXTURE:
        env = _env(case)
        state, obs = kt.reset_told(
            env, jax.random.PRNGKey(0), jnp.asarray(case["reset_key"], jnp.uint32)
        )
        res = state.res
        assert res.quality.tolist() == [sg.HIGH, sg.NONE, sg.NONE]
        assert float(res.signal[0]) == float(res.value.value) and res.signal[1:].tolist() == [
            0.0,
            0.0,
        ]
        assert float(res.traits.risk[0]) == 0.0 and not bool(res.traits.has_target[0])
        assert bool(res.active[0]) and not bool(state.done[0])
        assert np.asarray(
            obs[0]
        ).any()  # a seat that was drawn to sit out is back in the market, with its observation


def test_the_scripted_told_seats_actions_and_nav_match_the_research_market_on_recorded_episodes():
    holds = buys = sells = 0
    for case in FIXTURE:
        env = _env(case)
        state, _ = kt.reset_told(
            env, jax.random.PRNGKey(0), jnp.asarray(case["reset_key"], jnp.uint32)
        )
        assert np.asarray(state.res.active).tolist() == case["active"]
        active = np.asarray(state.res.active)
        step = jax.jit(
            lambda s, a, o, rk, cfg=env.cfg: xh.step_core(cfg, s, a, o, None, None, res_key=rk)
        )
        told = jax.jit(lambda s, k, e=env: kt.told_actions(e, s, k))
        keys = jax.random.split(jax.random.PRNGKey(case["seed"] + 1), len(case["steps"]))
        for t, (row, k) in enumerate(zip(case["steps"], keys)):
            mine = told(state, k)
            acts = np.asarray(row["actions"])
            assert [int(mine.target[0]), int(mine.bid_offset[0]), int(mine.ask_offset[0])] == acts[
                0
            ].tolist(), (case["config"], t)
            for j, head in enumerate(
                (mine.target, mine.bid_offset, mine.ask_offset)
            ):  # the others' random draws are another stream: ours are valid, not the same
                assert (
                    0
                    <= int(head[1])
                    < (
                        env.cfg.research.action.target_bins
                        if j == 0
                        else len(env.cfg.research.action.quote_offsets)
                    )
                )
            tgt = acts[0, 0]
            top, bottom = env.cfg.research.action.target_bins - 1, 0
            buys, sells, holds = (
                buys + (tgt == top),
                sells + (tgt == bottom),
                holds + (tgt not in (top, bottom)),
            )
            action = ra.Action(*(jnp.asarray(acts[:, j], jnp.int32) for j in range(3)))
            perm = np.asarray(row["order"])
            order = perm[np.argsort(~active[perm], kind="stable")]
            state, _ = step(
                state, action, jnp.asarray(order, jnp.int32), jnp.asarray(row["key"], jnp.uint32)
            )
            assert np.asarray(state.accs.net_position[: case["seats"]]).tolist() == row["pos"], (
                case["config"],
                t,
            )
        want = np.asarray([float.fromhex(v) for v in case["nav"]])
        got = kt.nav_at_value(env, jax.tree_util.tree_map(lambda x: x[None], state))[0]
        np.testing.assert_allclose(got, want[: len(got)], rtol=3e-4, atol=0.5)
    assert (
        sells > 20 and holds > 0 and buys >= 0
    )  # the recorded episodes' script sold and held (buying is checked by hand, next)


def test_a_told_seat_drawn_to_sit_out_is_put_back_in_the_market():
    case = {
        "config": {"random_seats": 1, "random_seats_min": 1, "learning_seats_min": 1},
        "ranges": {},
    }
    env = _env(case)
    found = 0
    for i in range(60):
        rk = jax.random.PRNGKey(1000 + i)
        plain, _ = xh.reset(env.cfg, jax.random.PRNGKey(0), res_key=rk)
        if bool(plain.res.active[0]):
            continue
        found += 1
        assert bool(plain.done[0])
        state, obs = kt.reset_told(env, jax.random.PRNGKey(0), rk)
        assert bool(state.res.active[0]) and not bool(state.done[0]) and np.asarray(obs[0]).any()
        assert (
            np.asarray(state.res.active).tolist()[1:] == np.asarray(plain.res.active).tolist()[1:]
        )  # nobody else changes
    assert found >= 3


def test_the_told_script_buys_sells_or_holds_by_the_edge_over_three_taker_fees():
    env = _env(FIXTURE[0], ranges={})
    state, _ = kt.reset_told(
        env, jax.random.PRNGKey(0), jnp.asarray(FIXTURE[0]["reset_key"], jnp.uint32)
    )
    ref = float(ra.reference_ticks(state.book, state.res.last)) * env.cfg.tick
    fee = 1000 * 80 / 1e4  # the opening price times the taker fee in basis points
    top = env.cfg.research.action.target_bins - 1

    def target(edge, position=0):
        res = state.res._replace(value=state.res.value._replace(value=jnp.float32(ref + edge)))
        s = state._replace(
            res=res,
            accs=state.accs._replace(net_position=state.accs.net_position.at[0].set(position)),
        )
        return int(kt.told_actions(env, s, jax.random.PRNGKey(3)).target[0])

    assert target(3 * fee + 0.5) == top and target(-3 * fee - 0.5) == 0
    assert (
        target(3 * fee - 0.5, position=0) == top // 2
    )  # within three fees: hold the position (the middle of the grid at zero)
    cap = env.cfg.research.action.position_cap
    assert (
        target(0.0, position=cap) == top
        and target(0.0, position=-cap) == 0
        and target(-3 * fee + 0.5, position=cap // 2) == round((cap // 2 + cap) / (2 * cap) * top)
    )
    others = kt.told_actions(env, state, jax.random.PRNGKey(3))
    assert (
        int(others.bid_offset[0]) == 0 and int(others.ask_offset[0]) == 0
    )  # the told seat never quotes


def test_scripted_episodes_play_a_batch_and_the_told_seat_earns():
    case = FIXTURE[0]
    env = _env(case, ranges={})
    states = kt.scripted_episodes(env, jax.random.PRNGKey(0), 16)
    assert states.t_step.tolist() == [40] * 16
    nav = kt.nav_at_value(env, states)
    assert (
        nav.shape == (16, 3) and nav[:, 0].mean() > 0 and nav[:, 0].mean() > nav[:, 1:].mean()
    )  # the told seat beats those with no signal
    ins.check_accounting(ins.snapshot(env.cfg, states))


def test_the_told_market_is_refused_without_its_overlays_or_with_a_range_of_opening_prices():
    case = FIXTURE[0]
    with pytest.raises(ValueError, match="overlays action, signals and need"):
        kt.reset_told(
            continuousDoubleAuctionEnv({"num_of_agents": 3, "research": {"action": {}}}),
            jax.random.PRNGKey(0),
        )
    wide = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 3,
            "initial_price_min": 900,
            "initial_price_max": 1100,
            "research": {"action": {}, "need": {}, "signals": {}},
        }
    )
    with pytest.raises(ValueError, match="one opening price"):
        kt.reset_told(wide, jax.random.PRNGKey(0))
    assert _env(case).cfg.research.signals.signal_sd_high == 1e-6
