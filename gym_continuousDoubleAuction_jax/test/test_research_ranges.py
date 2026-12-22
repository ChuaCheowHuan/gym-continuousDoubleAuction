"""The research layer's per-episode ranges (7f-i): against `cda_selfplay`, and wired into the exchange.

Recorded episodes with ranges on (see `test_research_value.py` for why a fixture): the settings drawn at reset (every value, each agent's
capital and cap), the traits, qualities and first signals they imply, and at every step the value, the signals and the observation
channels. The overlay, given the same reset key and the same step keys, must reproduce all of it bit for bit.
"""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs import layout_version as layout
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.research import episode
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import signals as sg

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["ranges"]
BASE = {"num_of_agents": 4, "init_cash": 20000, "max_step": 12}
MARKET = (
    40.0,
    80.0,
    1.0,
    0.0,
)  # the research market's fees, tick and matching, as the episode channels show them


def _hexes(values):
    return np.asarray([float.fromhex(v) for v in values], np.float32)


def _cfg(case):
    return ro.from_config({"signals": {}, "need": {}, "action": {}, "ranges": case["ranges"]})


def test_the_drawn_settings_traits_and_signals_replay_the_research_markets_recorded_episodes():
    advance = jax.jit(ro.advance, static_argnums=0)
    names_seen = set()
    for case in FIXTURE:
        cfg = _cfg(case)
        key = jnp.asarray(case["reset_key"], jnp.uint32)
        state = ro.reset(cfg, key, case["start_price"], case["n"], case["horizon"])
        eff = ro.effective(cfg, state.ep)
        drawn = case["drawn"]
        for name in episode_value_names(eff):
            assert np.float32(episode_value(eff, name)) == np.float32(float.fromhex(drawn[name])), (
                case["ranges"],
                name,
            )
        np.testing.assert_array_equal(np.asarray(state.ep.capital), _hexes(case["capital"]))
        # `1 + u x spread`: the research reset is jitted, where it may be one fused multiply-add (a last-place difference)
        np.testing.assert_allclose(
            np.asarray(state.ep.fee_mult), _hexes(case["fee_mult"]), rtol=2e-7, atol=0
        )
        assert int(state.ep.pro_rata) == case["pro_rata"]
        maker, taker = episode.fee_bps(
            {**cfg.base_settings(), "maker_fee_bps": MARKET[0], "taker_fee_bps": MARKET[1]},
            state.ep,
        )
        np.testing.assert_array_equal(np.asarray([maker, taker]), _hexes(case["fees"]))
        assert np.asarray(state.ep.cap).tolist() == case["cap"]
        # the research market builds them inside a jitted reset, where XLA may round `1 - p_none - p_high` differently
        np.testing.assert_allclose(
            np.asarray(sg.probabilities(eff.signals)),
            _hexes(case["signal_probs"]),
            rtol=3e-7,
            atol=0,
        )
        traits = case["traits"]
        np.testing.assert_array_equal(np.asarray(state.traits.risk), _hexes(traits["risk"]))
        assert np.asarray(state.traits.has_target).tolist() == traits["has_target"]
        assert np.asarray(state.traits.target).tolist() == traits["target"]
        assert np.asarray(state.traits.deadline).tolist() == traits["deadline"]
        first = case["initial"]
        assert np.asarray(state.quality).tolist() == first["quality"]
        np.testing.assert_array_equal(np.asarray(state.signal), _hexes(first["signal"]))
        names_seen |= {n for n, _, _ in cfg.ranges}

        channels(cfg, case, state, 0, first)
        for row in case["steps"]:
            state = advance(cfg, state, jnp.asarray(row["key"], jnp.uint32))
            assert float(state.value.value) == float.fromhex(row["value"]), (
                case["ranges"],
                row["t"],
            )
            np.testing.assert_array_equal(np.asarray(state.signal), _hexes(row["signal"]))
            channels(cfg, case, state, row["t"], row)
    # every rangeable setting was exercised by some recorded episode
    assert names_seen >= {
        "value_step_sd",
        "jump_prob",
        "signal_sd_low",
        "signal_p_none",
        "risk_max",
        "target_max",
        "position_cap",
        "capital_mult",
        "quote_size",
    }


def channels(cfg, case, s, step, row):
    ref = np.float32(float.fromhex(row["ref"]))
    block = np.asarray(ro.observation_block(cfg, s, ref, step, case["horizon"], MARKET))
    want = np.concatenate(
        [
            _hexes(row["signals_block"]).reshape(-1, 4),
            _hexes(row["need_block"]).reshape(-1, 4),
            _hexes(row["episode_block"]).reshape(-1, 7),
        ],
        axis=1,
    )
    fee_cols = [
        9,
        10,
    ]  # the maker and taker fee, each times the agent's tier (see the fee_mult note in the replay test)
    other = [c for c in range(block.shape[1]) if c not in fee_cols]
    np.testing.assert_array_equal(
        block[:, other], want[:, other], err_msg=str((case["ranges"], step))
    )
    np.testing.assert_allclose(
        block[:, fee_cols],
        want[:, fee_cols],
        rtol=3e-7,
        atol=0,
        err_msg=str((case["ranges"], step)),
    )


def episode_value_names(eff):
    return [
        "value_step_sd", "jump_prob", "jump_sd", "regime_switch_prob", "regime_high_mult", "signal_sd_low",
        "signal_sd_high", "risk_max", "target_prob", "target_penalty", "deadline_min_frac",
    ]  # fmt: skip


def episode_value(eff, name):
    for part in (eff.value, eff.signals, eff.need):
        if name in part._fields:
            return getattr(part, name)
    raise KeyError(name)


def test_ranges_are_parsed_and_every_bad_one_is_refused_by_name():
    assert episode.parse(None) == () and ro.from_config({}).ranges == ()
    assert episode.parse({"jump_prob": [0.0, 0.1], "position_cap": [5, 10]}) == (
        ("jump_prob", 0.0, 0.1),
        ("position_cap", 5.0, 10.0),
    )
    for name in episode.LATER:
        with pytest.raises(NotImplementedError, match=name):
            episode.parse({name: [1, 2]})
    assert episode.LATER == (
        "tick_size",
        "episode_len",
    )  # static in the exchange: register entry 63
    assert [
        n
        for n, _, _ in episode.parse(
            {
                "random_order_prob_max": [0, 1],
                "random_max_size": [1, 5],
                "random_max_offset": [1, 3],
            }
        )
    ] == [
        "random_max_offset",
        "random_max_size",
        "random_order_prob_max",
    ]
    assert [
        n
        for n, _, _ in episode.parse(
            {
                "maker_fee_bps": [0, 5],
                "taker_fee_bps": [1, 9],
                "fee_tier_spread": [0.0, 0.5],
                "pro_rata_prob": [0, 1],
            }
        )
    ] == ["fee_tier_spread", "maker_fee_bps", "pro_rata_prob", "taker_fee_bps"]
    for name, span in (
        ("maker_fee_bps", [0, 1001]),
        ("taker_fee_bps", [-1, 5]),
        ("fee_tier_spread", [0, 1.0]),
        ("pro_rata_prob", [0, 1.1]),
    ):
        with pytest.raises(ValueError, match=name):
            episode.parse({name: span})
    with pytest.raises(ValueError, match="unknown research range"):
        episode.parse({"greed": [0, 1]})
    for name, span in (
        ("jump_prob", [0.5, 0.1]),
        ("jump_prob", [0.0, 1.5]),
        ("jump_prob", [0.0]),
        ("jump_prob", 3),
        ("position_cap", [1.5, 4]),
        ("regime_high_mult", [0.5, 2.0]),
        ("jump_prob", [True, 1]),
    ):
        with pytest.raises(ValueError, match=name):
            episode.parse({name: span})
    with pytest.raises(ValueError, match="dict"):
        episode.parse([1])
    with pytest.raises(ValueError, match="signal_sd_low needs the signals overlay"):
        ro.from_config({"ranges": {"signal_sd_low": [10.0, 20.0]}})
    with pytest.raises(ValueError, match="risk_max needs the need overlay"):
        ro.from_config({"signals": {}, "ranges": {"risk_max": [0.0, 1e-4]}})
    with pytest.raises(ValueError, match="quote_size needs the action overlay"):
        ro.from_config({"need": {}, "ranges": {"quote_size": [1, 3]}})
    with pytest.raises(ValueError, match="capital_mult needs the need or action overlay"):
        ro.from_config({"ranges": {"capital_mult": [0.5, 1.0]}})
    with pytest.raises(ValueError, match="within the configured position_cap"):
        ro.from_config({"need": {}, "ranges": {"position_cap": [10, 60]}})
    ro.from_config({"ranges": {"value_step_sd": [1.0, 2.0]}})  # the value is always on
    assert config_loader.constants("jax_research")["capital_mult"] == 1.0
    assert (
        ro.from_config({}).obs_width == 0
        and ro.from_config({"need": {}, "ranges": {"risk_max": [0, 1e-4]}}).obs_width == 4 + 7
    )


def test_a_draw_without_ranges_changes_nothing_and_the_effective_config_is_the_drawn_one():
    cfg = ro.from_config({"signals": {}, "need": {}, "action": {}})
    assert ro.effective(cfg, None) is cfg and cfg.base_settings() == {
        "position_cap": 50,
        "capital_mult": 1.0,
        "fee_tier_spread": 0.0,
        "pro_rata_prob": 0.0,
        "pro_rata_ranged": False,
    }
    ranged = ro.from_config(
        {
            "signals": {},
            "need": {},
            "action": {},
            "ranges": {
                "quote_size": [2, 4],
                "capital_mult": [0.5, 0.6],
                "signal_sd_low": [30.0, 31.0],
            },
        }
    )
    state = ro.reset(ranged, jax.random.PRNGKey(0), 1000.0, 4, 20)
    eff = ro.effective(ranged, state.ep)
    assert 2 <= int(eff.action.quote_size) <= 4 and 30 <= float(eff.signals.signal_sd_low) <= 31
    assert (
        eff.action.position_cap.shape == (4,)
        and (np.asarray(eff.need.position_cap) == np.asarray(state.ep.cap)).all()
    )
    assert (
        np.asarray(state.ep.cap) == np.maximum(np.round(50 * np.asarray(state.ep.capital)), 1)
    ).all()
    assert (
        eff.value == cfg.value
        and eff.reward is None
        and eff.signals.signal_p_none == cfg.signals.signal_p_none
    )
    assert set(state.ep.values) == {"quote_size", "signal_sd_low"}  # only what has a range is drawn


def test_the_draw_is_uniform_over_each_range_and_whole_numbers_stay_whole():
    cfg = ro.from_config(
        {
            "need": {},
            "action": {},
            "ranges": {
                "value_step_sd": [2.0, 6.0],
                "quote_size": [2, 6],
                "position_cap": [10, 50],
                "capital_mult": [0.5, 1.5],
            },
        }
    )
    draws = jax.vmap(lambda k: ro.reset(cfg, k, 1000.0, 3, 20).ep)(
        jax.random.split(jax.random.PRNGKey(3), 6000)
    )
    sd, quote = np.asarray(draws.values["value_step_sd"]), np.asarray(draws.values["quote_size"])
    assert sd.min() >= 2 and sd.max() <= 6 and abs(sd.mean() - 4.0) < 0.05
    assert (
        set(np.unique(quote)) == {2, 3, 4, 5, 6}
        and abs(quote.mean() - 4.0) < 0.05
        and quote.dtype == np.int32
    )
    capital, cap = np.asarray(draws.capital), np.asarray(draws.cap)
    assert capital.min() >= 0.5 and capital.max() <= 1.5 and abs(capital.mean() - 1.0) < 0.01
    expect = np.maximum(np.round(np.asarray(draws.values["position_cap"])[:, None] * capital), 1)
    assert (cap == expect).all() and cap.min() >= 1


def _rollout(extra, steps=10, seed=3):
    env = continuousDoubleAuctionEnv(dict(BASE, **extra))
    state, obs, _ = env.reset(jax.random.PRNGKey(seed))
    rows = {"obs": [obs], "reward": [], "done": []}
    step = jax.jit(env.step_auto)
    for t in range(steps):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(10 + t)), jax.random.PRNGKey(500 + t)
        )
        rows["obs"].append(out.terminal_obs)
        rows["reward"].append(out.reward)
        rows["done"].append(out.done)
    return env, state, {k: np.stack([np.asarray(x) for x in v]) for k, v in rows.items()}


def test_ranges_leave_the_exchanges_own_outputs_bit_identical_and_add_their_channels():
    env0, _, off = _rollout({})
    ranged = {
        "research": {
            "signals": {},
            "ranges": {
                "value_step_sd": [1.0, 9.0],
                "signal_sd_low": [20.0, 60.0],
                "signal_p_high": [0.0, 0.5],
                "signal_p_none": [0.0, 0.4],
            },
        }
    }
    env, state, on = _rollout(ranged)
    assert env.obs_dim == env0.obs_dim + 4 + 7 and env.cfg.research.overlays == (
        "signals",
        "episode",
    )
    m = env0.cfg.action.category_n
    np.testing.assert_array_equal(np.delete(on["obs"], np.s_[-m - 11 : -m], axis=-1), off["obs"])
    np.testing.assert_array_equal(on["reward"], off["reward"])
    np.testing.assert_array_equal(on["done"], off["done"])
    assert set(np.unique(on["obs"][..., -m:])) <= {0.0, 1.0}  # the action mask is still last
    ep_block = on["obs"][..., -m - 7 : -m]  # time left, fees, capital, cap share, tick, matching
    assert (
        np.allclose(ep_block[0, 0, 0], 1.0) and ep_block[-1, 0, 0] < ep_block[0, 0, 0]
    )  # the share of the episode left falls
    np.testing.assert_allclose(
        ep_block[0, 0, 1:3], [env.cfg.maker_fee_bps / 100, env.cfg.taker_fee_bps / 100], atol=1e-6
    )
    assert (ep_block[..., 3] == 1.0).all() and (
        ep_block[..., 4] == 1.0
    ).all()  # capital 1, cap share 1
    assert ep_block[0, 0, 5] == 1.0 and ep_block[0, 0, 6] == 0.0  # tick 1, matching not pro-rata


def test_each_agents_cap_follows_its_capital_and_bounds_its_position():
    cap, quote = 12, 6
    ranged = {
        "research": {
            "action": {
                "position_cap": cap,
                "quote_size": quote,
                "max_market_order": 24,
                "target_bins": 5,
            },
            "ranges": {"capital_mult": [0.4, 2.0]},
        }
    }
    env = continuousDoubleAuctionEnv(dict(BASE, **ranged))
    state, _, _ = env.reset(jax.random.PRNGKey(0))
    caps = np.asarray(state.res.ep.cap)
    assert len(set(caps.tolist())) > 1 and caps.min() >= 1
    step = jax.jit(env.step)
    peaks = np.zeros(4)
    for t in range(60):
        state, _ = step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(900 + t)
        )
        peaks = np.maximum(peaks, np.abs(np.asarray(state.accs.net_position[:4])))
    assert (peaks <= caps + quote).all() and (peaks > 0).all()
    # a bigger cap is used: the agent with the largest cap reaches further than one that is stuck at a tiny cap
    assert peaks[np.argmax(caps)] > peaks[np.argmin(caps)] or caps.max() == caps.min()


def test_the_stamp_names_the_episode_channels_and_a_batch_redraws_every_episode():
    env = continuousDoubleAuctionEnv(
        dict(
            BASE,
            max_step=3,
            research={"need": {}, "ranges": {"risk_max": [0.0, 1e-3], "position_cap": [10, 50]}},
        )
    )
    stamp = layout.layout_stamp(research=env.cfg.research)
    assert stamp["overlays"]["episode"] == list(episode.CHANNELS) and list(stamp["overlays"]) == [
        "need",
        "episode",
    ]
    plain = {layout.LAYOUT_KEY: layout.layout_stamp(research=ro.from_config({"need": {}}))}
    with pytest.raises(ValueError, match="overlays"):
        layout.check_layout_stamp(plain, "p", research=env.cfg.research)
    states, _, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(0), 32))
    risk0 = np.asarray(states.res.traits.risk)
    cap0 = np.asarray(states.res.ep.cap)
    assert len({tuple(r) for r in cap0.tolist()}) > 10
    for t in range(4):  # past the horizon: every episode auto-resets and draws again
        states, _ = env.step_batch(
            states,
            jax.vmap(env.sample_action)(jax.random.split(jax.random.PRNGKey(t), 32)),
            jax.random.split(jax.random.PRNGKey(50 + t), 32),
        )
    assert not np.array_equal(np.asarray(states.res.ep.cap), cap0) and not np.array_equal(
        np.asarray(states.res.traits.risk), risk0
    )


def test_a_run_trains_with_ranges_on_every_overlay(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
        chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={
            "init_cash": 1000000, "initial_price_min": 1000, "initial_price_max": 1000,
            "research": {
                "signals": {}, "need": {}, "reward": {}, "action": {},
                "ranges": {"value_step_sd": [2.0, 6.0], "signal_sd_low": [20.0, 60.0], "risk_max": [0.0, 1e-4], "position_cap": [20, 50], "capital_mult": [0.5, 1.5], "quote_size": [2, 5]},
            },
        },
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
    )  # fmt: skip
    _, _, _, result = tr.train(cfg)
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
    assert all(np.isfinite(v["return"]) for v in result["module_stats"].values())


def test_a_cap_is_at_least_one_and_starts_from_the_configured_cap():
    tiny = ro.from_config(
        {"need": {"position_cap": 4, "target_max": 4}, "ranges": {"capital_mult": [0.01, 0.1]}}
    )
    caps = np.asarray(ro.reset(tiny, jax.random.PRNGKey(0), 1000.0, 64, 20).ep.cap)
    assert (caps == 1).all()  # round(4 x 0.1) is 0: at least one
    sized = ro.from_config(
        {"need": {"position_cap": 30, "target_max": 30}, "ranges": {"capital_mult": [0.5, 2.0]}}
    )
    state = ro.reset(sized, jax.random.PRNGKey(1), 1000.0, 64, 20)
    expected = np.maximum(np.round(30 * np.asarray(state.ep.capital)), 1)
    assert (np.asarray(state.ep.cap) == expected).all() and np.asarray(state.ep.cap).max() > 30
    # the target grid of such an agent spans its own cap
    assert (np.abs(np.asarray(state.traits.target)) <= np.asarray(state.ep.cap)).all()


def test_a_resting_quote_is_sized_to_its_own_agents_room_not_another_agents():
    """Agent 2 buys up to its (small) cap and quotes a bid; agent 0 (a bigger cap) sells into any bid it finds; agent 1 offers. With
    quotes sized to the agent's own room, agent 2 stops at its cap and posts no bid there; sized to another agent's, it would be filled past it."""
    ranged = {
        "research": {
            "action": {
                "position_cap": 12,
                "quote_size": 6,
                "max_market_order": 24,
                "target_bins": 5,
            },
            "ranges": {"capital_mult": [0.3, 2.0]},
        }
    }
    env = continuousDoubleAuctionEnv(dict(BASE, num_of_agents=3, **ranged))
    for seed in range(200):
        state, _, _ = env.reset(jax.random.PRNGKey(seed))
        caps = np.asarray(state.res.ep.cap)
        if caps[2] <= 4 and caps[0] >= 10:
            break
    else:
        pytest.fail("no seed with a small cap for agent 2 and a large one for agent 0")
    top, bottom = 4, 0  # the target grid's ends: +cap and -cap
    from gym_continuousDoubleAuction_jax.envs.research import action as ra

    action = ra.Action(
        jnp.asarray([bottom, 2, top]), jnp.asarray([0, 0, 1]), jnp.asarray([0, 1, 0])
    )  # 2 buys and bids; 1 offers; 0 sells
    step = jax.jit(env.step)
    peak = 0
    for t in range(30):
        state, _ = step(state, action, jax.random.PRNGKey(t))
        peak = max(peak, int(state.accs.net_position[2]))
    assert peak == caps[2]  # it reached its cap and was never filled past it
