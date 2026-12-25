"""The research layer's signals (7b): against `cda_selfplay`, and wired into the exchange.

The pure pieces are replayed against a golden fixture generated from `cda_selfplay` (see `test_research_value.py` for
why it is a fixture): qualities, signals and observation channels bit for bit. The wiring is checked for what an
overlay must not do: with the value alone, or with signals, the exchange's own outputs (the observation without the
overlay's channels, the rewards, the dones) are bit-identical to the run without the overlay.
"""

import json
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import load
from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs import layout_version as layout
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import signals as sg
from gym_continuousDoubleAuction_jax.envs.research import value as rv

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["signals"]
BASE = {"num_of_agents": 4, "init_cash": 20000, "max_step": 12}


def _hexes(values):
    return np.asarray([float.fromhex(v) for v in values], np.float32)


def _cfg(settings):
    probs = settings.get("signal_probs")
    kw = {k: v for k, v in settings.items() if k.startswith("signal_sd")}
    if probs:
        kw.update(signal_p_none=probs[0], signal_p_high=probs[2])
    value_kw = {k: v for k, v in settings.items() if k in rv.BOUNDS}
    return ro.from_config({"value": value_kw, "signals": kw})


def test_qualities_signals_and_channels_replay_the_research_markets_recorded_episodes():
    # jitted, as the research market's step is: XLA may fuse `value + noise x sd` into one multiply-add, which
    # eagerly evaluated is one rounding more (a last-place difference); production runs under `jit` either way
    advance = jax.jit(ro.advance, static_argnums=0)
    for case in FIXTURE:
        cfg = _cfg(case["settings"])
        state = ro.reset(
            cfg, jnp.asarray(case["reset_key"], jnp.uint32), case["start_price"], case["n"]
        )
        initial = case["initial"]
        assert state.quality.tolist() == initial["quality"]
        np.testing.assert_array_equal(np.asarray(state.signal), _hexes(initial["signal"]))
        ref = np.float32(float.fromhex(initial["ref"]))
        block = np.asarray(ro.observation_block(cfg, state, ref))
        np.testing.assert_array_equal(block.reshape(-1), _hexes(initial["block"]))
        for row in case["steps"]:
            state = advance(cfg, state, jnp.asarray(row["key"], jnp.uint32))
            assert float(state.value.value) == float.fromhex(row["value"])
            assert state.quality.tolist() == row["quality"]
            np.testing.assert_array_equal(np.asarray(state.signal), _hexes(row["signal"]))
            ref = np.float32(float.fromhex(row["ref"]))
            block = np.asarray(ro.observation_block(cfg, state, ref))
            np.testing.assert_array_equal(block.reshape(-1), _hexes(row["block"]))
    qualities = {q for c in FIXTURE for q in c["initial"]["quality"]}
    assert qualities == {sg.NONE, sg.LOW, sg.HIGH}  # every quality was exercised


def test_the_defaults_and_ranges_are_cda_selfplays_and_a_bad_setting_is_refused():
    core = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "packages/cda_selfplay/cda_selfplay/config/core_market.json"
        ).read_text()
    )
    ours = sg.from_config()
    assert (ours.signal_p_none, ours.signal_p_high) == (
        core["signal_probs"][0],
        core["signal_probs"][2],
    )
    assert (ours.signal_sd_low, ours.signal_sd_high) == (
        core["signal_sd_low"],
        core["signal_sd_high"],
    )
    assert set(config_loader.constants("jax_research")) >= set(sg.BOUNDS)
    for name, bad in (
        ("signal_p_none", -0.1),
        ("signal_p_high", 1.1),
        ("signal_sd_low", 0.0),
        ("signal_sd_high", 1e6),
        ("signal_p_none", True),
    ):
        with pytest.raises(ValueError, match=name):
            sg.from_config(**{name: bad})
    with pytest.raises(ValueError, match="<= 1"):
        sg.from_config(signal_p_none=0.7, signal_p_high=0.5)
    with pytest.raises(ValueError, match="must not exceed"):
        sg.from_config(signal_sd_low=5.0, signal_sd_high=9.0)
    with pytest.raises(ValueError, match="unknown research signal settings"):
        sg.from_config(noise=1.0)
    assert (
        sg.from_config(signal_p_none=0.5, signal_p_high=0.5).signal_p_high == 0.5
    )  # no low-quality share
    with pytest.raises(ValueError, match="unknown research overlays"):
        ro.from_config({"momentum": {}})
    with pytest.raises(ValueError, match="research.signals"):
        ro.from_config({"signals": 3})
    assert ro.from_config(None) is ro.OFF and not ro.OFF.enabled and ro.OFF.obs_width == 0
    assert ro.from_config({}).enabled and ro.from_config({}).signals is None


def test_the_quality_draw_has_the_configured_probabilities_and_the_signal_the_configured_noise():
    cfg = sg.from_config(
        signal_p_none=0.25, signal_p_high=0.5, signal_sd_low=30.0, signal_sd_high=6.0
    )
    q = np.asarray(sg.draw_quality(cfg, jax.random.PRNGKey(0), 40000))
    assert (
        abs((q == sg.NONE).mean() - 0.25) < 0.01
        and abs((q == sg.HIGH).mean() - 0.5) < 0.01
        and abs((q == sg.LOW).mean() - 0.25) < 0.01
    )
    quality = jnp.asarray([sg.NONE, sg.LOW, sg.HIGH] * 20000, jnp.int32)
    s = np.asarray(sg.signal(cfg, jax.random.PRNGKey(1), 1000.0, quality), np.float64)
    assert (s[::3] == 0).all()  # none sees nothing
    assert abs(s[1::3].mean() - 1000) < 1.0 and abs(s[1::3].std() - 30) < 0.6
    assert abs(s[2::3].mean() - 1000) < 0.3 and abs(s[2::3].std() - 6) < 0.15
    block = np.asarray(
        sg.block(
            cfg,
            jnp.asarray([100.0, 1030.0, 1006.0], jnp.float32),
            jnp.asarray([sg.NONE, sg.LOW, sg.HIGH]),
            1000.0,
        )
    )
    np.testing.assert_allclose(block, [[0, 1, 0, 0], [1.0, 0, 1, 0], [0.2, 0, 0, 1]], atol=1e-6)
    assert (
        sg.probabilities(cfg).dtype == jnp.float32
        and abs(float(sg.probabilities(cfg).sum()) - 1) < 1e-6
    )


def _rollout(extra, steps=10, seed=3):
    env = continuousDoubleAuctionEnv(dict(BASE, **extra))
    state, obs, _ = env.reset(jax.random.PRNGKey(seed))
    obs_list, rewards, dones, last = [obs], [], [], None
    step = jax.jit(env.step_auto)
    for t in range(steps):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(10 + t)), jax.random.PRNGKey(500 + t)
        )
        obs_list.append(out.terminal_obs)
        rewards.append(out.reward)
        dones.append(out.done)
        last = out
    return (
        env,
        state,
        np.stack([np.asarray(o) for o in obs_list]),
        np.stack(rewards),
        np.stack(dones),
        last,
    )


def test_an_overlay_leaves_the_exchanges_own_outputs_bit_identical_and_adds_only_its_channels():
    env0, _, obs0, rew0, done0, _ = _rollout({})
    env_v, state_v, obs_v, rew_v, done_v, last_v = _rollout({"research": {"value": {}}})
    assert env_v.obs_dim == env0.obs_dim
    np.testing.assert_array_equal(obs_v, obs0)
    np.testing.assert_array_equal(rew_v, rew0)
    np.testing.assert_array_equal(done_v, done0)
    env_s, state_s, obs_s, rew_s, done_s, last_s = _rollout({"research": {"signals": {}}})
    assert env_s.obs_dim == env0.obs_dim + 4 and obs_s.shape[-1] == env0.obs_dim + 4
    m = env0.cfg.action.category_n
    np.testing.assert_array_equal(
        np.delete(obs_s, np.s_[-m - 4 : -m], axis=-1), obs0
    )  # nothing else moved
    np.testing.assert_array_equal(rew_s, rew0)
    np.testing.assert_array_equal(done_s, done0)
    assert set(np.unique(obs_s[..., -m:])) <= {0.0, 1.0}  # the action mask is still last
    # the hidden value is the step's `fundamental` when there is no exogenous market
    assert float(last_s.fundamental) == float(state_s.res.value.value) and float(
        last_v.fundamental
    ) == float(state_v.res.value.value)
    assert float(_rollout({})[5].fundamental) == 0.0


def test_the_channels_are_the_signals_distance_from_the_reference_and_the_quality_flags():
    env, state, obs, *_ = _rollout(
        {"research": {"signals": {"signal_p_none": 0.0, "signal_p_high": 0.0}}}, steps=4
    )
    m = env.cfg.action.category_n
    channels = obs[0, :, -m - 4 : -m]  # the reset observation
    assert (
        (channels[:, 3] == 0).all() and (channels[:, 1] == 0).all() and (channels[:, 2] == 1).all()
    )  # all low
    assert np.abs(channels[:, 0]).max() < 6  # a signal within a few sd of the reference, early on
    # the channels of a later step are the block of that step's state
    state, out = env.step(state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2))
    raw = state.obs.raw
    from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh

    ref = sh.reference_price(env.cfg.state, raw, state.last_price)
    want = np.asarray(sg.block(env.cfg.research.signals, state.res.signal, state.res.quality, ref))
    np.testing.assert_array_equal(np.asarray(out.obs)[:, -m - 4 : -m], want)


def test_a_batch_resets_qualities_per_episode_and_runs_under_vmap():
    env = continuousDoubleAuctionEnv(dict(BASE, max_step=3, research={"signals": {}}))
    states, obs, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(0), 64))
    q0 = np.asarray(states.res.quality)
    assert len({tuple(r) for r in q0}) > 5 and q0.shape == (64, 4)
    for t in range(4):  # past the horizon: every episode auto-resets
        states, out = env.step_batch(
            states,
            jax.vmap(env.sample_action)(jax.random.split(jax.random.PRNGKey(t), 64)),
            jax.random.split(jax.random.PRNGKey(99 + t), 64),
        )
    assert not np.array_equal(np.asarray(states.res.quality), q0) and np.asarray(out.obs).shape == (
        64,
        4,
        env.obs_dim,
    )
    shares = np.bincount(q0.ravel(), minlength=3) / q0.size
    assert abs(shares[sg.NONE] - 0.4) < 0.1 and abs(shares[sg.HIGH] - 0.2) < 0.1


def test_the_layout_stamp_names_the_overlay_and_a_checkpoint_under_another_is_refused():
    # no overlay: gym-CDA's stamp exactly (`golden/interface_cases.json`)
    assert layout.layout_stamp() == load("interface_cases.json")["stamps"]["default"]
    assert "overlays" not in layout.layout_stamp(overlays=())
    stamp = layout.layout_stamp(overlays=("signals",))
    assert stamp["overlays"] == {"signals": list(sg.CHANNELS)}
    on, off = {layout.LAYOUT_KEY: stamp}, {layout.LAYOUT_KEY: layout.layout_stamp()}
    layout.check_layout_stamp(on, "p", overlays=("signals",))
    layout.check_layout_stamp(off, "p", overlays=())
    layout.check_layout_stamp(on, "p")  # None: not compared
    with pytest.raises(ValueError, match="overlays.*signals.*checkpoint.*none"):
        layout.check_layout_stamp(on, "p", overlays=())
    with pytest.raises(ValueError, match="overlays.*none.*checkpoint.*signals"):
        layout.check_layout_stamp(off, "p", overlays=("signals",))


def test_a_run_trains_with_signals_and_a_restore_without_them_is_refused(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    def cfg(**kw):
        base = dict(
            num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
            chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
            env_overrides={"init_cash": 20000, "research": {"signals": {}}},
            ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
        )  # fmt: skip
        return tr.RunConfig(**dict(base, **kw))

    state, _, _, result = tr.train(cfg())
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
    with pytest.raises(ValueError, match="overlays"):
        tr.train(cfg(num_iters=3, is_restore=True, env_overrides={"init_cash": 20000}))
    assert (
        tr.train(cfg(num_iters=3, is_restore=True))[3]["training_iteration"] == 3
    )  # the same overlay restores
