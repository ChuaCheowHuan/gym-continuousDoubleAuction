"""The research layer's need traits (7c): against `cda_selfplay`, and wired into the exchange.

Traits, rewards and observation channels are replayed against a golden fixture generated from `cda_selfplay`
(see `test_research_value.py` for why a fixture), bit for bit under `jit`. The wiring is checked for what an overlay must
not do: with need on, the exchange's own observation (minus the channels) and dones are bit-identical to a run without it,
and the reward differs by exactly the two penalties, in the research market's order.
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
from gym_continuousDoubleAuction_jax.envs.research import need as nd
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import signals as sg

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURE = json.loads((GOLDEN / "research_value.json").read_text())["need"]
ROOT = GOLDEN.parents[2]
BASE = {"num_of_agents": 4, "init_cash": 20000, "max_step": 12}


def _hexes(values):
    return np.asarray([float.fromhex(v) for v in values], np.float32)


def test_traits_rewards_and_channels_replay_the_research_markets_recorded_episodes():
    penalties = jax.jit(
        lambda traits, pos, step, cfg: (
            (-nd.risk_term(traits, pos)) - nd.deadline_term(cfg, traits, pos, step)
        ),
        static_argnames="cfg",
    )
    block = nd.block  # eagerly: under `jit` XLA turns the risk channel's division by a constant into a multiplication by
    jitted_block = jax.jit(
        nd.block, static_argnums=0
    )  # its reciprocal, a last-place difference (checked below)
    seen_risk = seen_deadline = False
    for case in FIXTURE:
        cfg = nd.from_config(**case["settings"])
        traits = nd.draw_traits(
            cfg, jnp.asarray(case["reset_key"], jnp.uint32), case["n"], case["horizon"]
        )
        first = case["initial"]
        np.testing.assert_array_equal(np.asarray(traits.risk), _hexes(first["risk"]))
        assert np.asarray(traits.has_target).tolist() == first["has_target"]
        assert np.asarray(traits.target).tolist() == first["target"]
        assert np.asarray(traits.deadline).tolist() == first["deadline"]
        np.testing.assert_array_equal(
            np.asarray(block(cfg, traits, 0, case["horizon"])).reshape(-1), _hexes(first["block"])
        )
        for row in case["steps"]:
            pos = jnp.asarray(row["pos"], jnp.int32)
            want = _hexes(row["reward"])
            got = np.asarray(penalties(traits, pos, row["step"], cfg))
            # the recorded reward is the penalties alone plus a profit of ~1e-28 (see generate_research.py)
            np.testing.assert_allclose(got, want, rtol=1e-6, atol=1e-20)
            nonzero = want < -1e-12
            # wherever a penalty applied: equal to the last place (the research step may fuse `penalty x shortfall` into
            # the subtraction, one rounding fewer than here)
            np.testing.assert_allclose(got[nonzero], want[nonzero], rtol=2e-7, atol=0)
            assert (got[nonzero] != 0).all()
            np.testing.assert_array_equal(
                np.asarray(block(cfg, traits, row["step"], case["horizon"])).reshape(-1),
                _hexes(row["block"]),
            )
            np.testing.assert_allclose(
                np.asarray(jitted_block(cfg, traits, row["step"], case["horizon"])).reshape(-1),
                _hexes(row["block"]),
                rtol=2e-7,
                atol=0,
            )
            seen_risk |= bool(np.asarray(nd.risk_term(traits, pos)).any())
            seen_deadline |= bool(np.asarray(nd.deadline_term(cfg, traits, pos, row["step"])).any())
    assert seen_risk and seen_deadline  # both penalties were exercised
    assert any(any(c["initial"]["has_target"]) for c in FIXTURE) and not any(
        FIXTURE[2]["initial"]["has_target"]
    )


def test_the_defaults_and_ranges_are_cda_selfplays_and_a_bad_setting_is_refused():
    core = json.loads(
        (ROOT / "packages/cda_selfplay/cda_selfplay/config/core_market.json").read_text()
    )
    ours = nd.from_config()
    for name in (
        "risk_max",
        "target_prob",
        "target_max",
        "target_penalty",
        "deadline_min_frac",
        "position_cap",
        "target_bins",
    ):
        assert getattr(ours, name) == core[name], name
    assert set(config_loader.constants("jax_research")) >= set(nd.BOUNDS) | {"target_bins"}
    for name, bad in (
        ("risk_max", -1.0),
        ("target_prob", 2.0),
        ("target_max", 1.5),
        ("target_penalty", -0.1),
        ("deadline_min_frac", 0.0),
        ("position_cap", 0),
        ("risk_max", True),
    ):
        with pytest.raises(ValueError, match=name):
            nd.from_config(**{name: bad})
    with pytest.raises(ValueError, match="target_bins"):
        nd.from_config(target_bins=1)
    with pytest.raises(ValueError, match="must not exceed"):
        nd.from_config(target_max=60, position_cap=50)
    with pytest.raises(ValueError, match="unknown research need settings"):
        nd.from_config(greed=1.0)
    with pytest.raises(ValueError, match="research.need"):
        ro.from_config({"need": 3})


def test_the_traits_have_the_configured_distributions():
    cfg = nd.from_config(
        risk_max=0.01, target_prob=0.3, target_max=20, position_cap=50, deadline_min_frac=0.25
    )
    t = nd.draw_traits(cfg, jax.random.PRNGKey(0), 40000, 100)
    risk = np.asarray(t.risk)
    assert 0 <= risk.min() and risk.max() <= 0.01 and abs(risk.mean() - 0.005) < 0.0002
    assert abs(np.asarray(t.has_target).mean() - 0.3) < 0.01
    target = np.asarray(t.target)
    assert (
        (target != 0).all()
        and (np.abs(target) <= 20).all()
        and set(np.unique(target)) == {-20, -10, 10, 20}
    )  # the grid's nonzero positions within 20
    deadline = np.asarray(t.deadline)
    assert deadline.min() >= 25 and deadline.max() <= 100 and abs(deadline.mean() - 62.5) < 1.0
    assert np.asarray(nd.grid(nd.from_config(position_cap=50, target_bins=11))).tolist() == [
        -50,
        -40,
        -30,
        -20,
        -10,
        0,
        10,
        20,
        30,
        40,
        50,
    ]
    # a grid with no nonzero position within the target limit gives no target
    none = nd.draw_traits(
        nd.from_config(target_max=0, target_prob=1.0), jax.random.PRNGKey(1), 8, 50
    )
    assert (np.asarray(none.target) == 0).all()


def _rollout(extra, steps=10, seed=3):
    env = continuousDoubleAuctionEnv(dict(BASE, **extra))
    state, obs, _ = env.reset(jax.random.PRNGKey(seed))
    rows = {"obs": [obs], "reward": [], "done": [], "pos": [], "step": [], "reported": []}
    step = jax.jit(env.step)
    for t in range(steps):
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(10 + t)), jax.random.PRNGKey(500 + t)
        )
        rows["obs"].append(out.obs)
        rows["reward"].append(out.reward)
        rows["done"].append(out.all_terminated | out.all_truncated)
        rows["pos"].append(state.accs.net_position[:4])
        rows["step"].append(state.t_step)
        rows["reported"].append(out.reported)
    return env, state, {k: np.stack([np.asarray(x) for x in v]) for k, v in rows.items()}


NEED = {
    "risk_max": 1e-3,
    "target_prob": 1.0,
    "target_penalty": 0.5,
    "deadline_min_frac": 0.2,
    "target_max": 30,
}


def test_the_reward_loses_exactly_the_penalties_and_nothing_else_moves():
    env0, _, off = _rollout({})
    env, state, on = _rollout({"research": {"need": NEED}})
    assert env.obs_dim == env0.obs_dim + 4
    m = env0.cfg.action.category_n
    np.testing.assert_array_equal(np.delete(on["obs"], np.s_[-m - 4 : -m], axis=-1), off["obs"])
    np.testing.assert_array_equal(on["done"], off["done"])
    assert set(np.unique(on["obs"][..., -m:])) <= {0.0, 1.0}  # the action mask is still last
    traits = state.res.traits
    # each step's penalties, computed from the recorded positions with float32 terms, in the research order
    pen_risk = np.asarray(nd.risk_term(traits, jnp.asarray(on["pos"])))
    cfg = env.cfg.research.need
    pen_dead = np.stack(
        [
            np.asarray(nd.deadline_term(cfg, traits, jnp.asarray(p), int(s)))
            for p, s in zip(on["pos"], on["step"])
        ]
    )
    expect = (off["reward"] - pen_risk) - pen_dead
    np.testing.assert_array_equal(on["reward"], expect)
    assert (pen_risk > 0).any() and (pen_dead > 0).any()
    # the need channels of each step's observation are the block at that step's count, so the deadline share shrinks
    horizon = int(np.asarray(state.horizon))
    for k, step in enumerate(on["step"]):
        want_block = np.asarray(nd.block(cfg, traits, int(step), horizon))
        np.testing.assert_allclose(
            on["obs"][k + 1][:, -m - 4 : -m], want_block, rtol=2e-7, atol=0
        )  # last place: jit
    assert not np.array_equal(on["obs"][1][:, -m - 1 : -m], on["obs"][-1][:, -m - 1 : -m])
    assert (on["reward"] != off["reward"]).any()


def test_both_overlays_place_their_channels_in_order_before_the_mask_and_the_stamp_follows():
    env, state, rolled = _rollout({"research": {"signals": {}, "need": NEED}}, steps=3)
    env0 = continuousDoubleAuctionEnv(BASE)
    assert env.obs_dim == env0.obs_dim + 8 and env.cfg.research.overlays == ("signals", "need")
    m = env0.cfg.action.category_n
    obs = rolled["obs"][1]
    from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh

    # the reset observation's channels: signals first, then need
    reset_obs = rolled["obs"][0][:, -m - 8 : -m]
    assert (
        set(np.unique(reset_obs[:, 1:4])) <= {0.0, 1.0} and (reset_obs[:, 5] == 1).all()
    )  # quality flags, has_target
    assert obs.shape[-1] == env.obs_dim
    stamp = layout.layout_stamp(overlays=env.cfg.research.overlays)
    assert stamp["overlays"] == {"signals": list(sg.CHANNELS), "need": list(nd.CHANNELS)}
    on = {layout.LAYOUT_KEY: stamp}
    layout.check_layout_stamp(on, "p", overlays=("signals", "need"))
    for other in ((), ("signals",), ("need",)):
        with pytest.raises(ValueError, match="overlays"):
            layout.check_layout_stamp(on, "p", overlays=other)
    assert sh is not None


def test_the_deadline_is_inside_a_random_horizon_and_a_batch_redraws_traits():
    env = continuousDoubleAuctionEnv(
        dict(
            BASE,
            episode_length_mode="random",
            max_step_min=6,
            max_step_max=14,
            research={"need": NEED},
        )
    )
    states, _, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(0), 64))
    deadline, horizon = np.asarray(states.res.traits.deadline), np.asarray(states.horizon)[:, None]
    assert (
        (deadline <= horizon).all()
        and (deadline >= np.floor(0.2 * horizon)).all()
        and len(np.unique(horizon)) > 3
    )
    old = np.asarray(states.res.traits.target)
    for t in range(15):
        states, out = env.step_batch(
            states,
            jax.vmap(env.sample_action)(jax.random.split(jax.random.PRNGKey(t), 64)),
            jax.random.split(jax.random.PRNGKey(99 + t), 64),
        )
    assert not np.array_equal(np.asarray(states.res.traits.target), old)


def test_a_run_trains_with_need_on(tmp_path):
    from gym_continuousDoubleAuction_jax.train import train as tr

    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=2, chkpt_freq=2,
        chkpt_keep=1, log_base_dir=str(tmp_path), run_id="r", num_envs=8, seed=0,
        env_overrides={"init_cash": 20000, "research": {"need": NEED, "signals": {}}},
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
    )  # fmt: skip
    _, _, _, result = tr.train(cfg)
    assert result["training_iteration"] == 2 and result["nav_conservation_error"] == 0
