"""The JAX environment wrapper against gym-CDA's env: the spaces, the layout stamp, the horizon,
the end of an episode, auto-reset, batching under `vmap`, and the `CDA_rand` smoke run.

The step itself is compared with gym-CDA in `test_exchg_helper`; here it is the interface around
it. The action and observation spaces and the stamp were read off a real gym-CDA env and stored
(`golden/interface_cases.json`, written by `golden/generate_env.py` (tag `rllib-final`)), and must be the same;
episodes must end where gym-CDA's end; a batch of environments must equal the environments run one
by one.
"""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import jax

from frozen import load
from gym_continuousDoubleAuction_jax import CDA_rand
from gym_continuousDoubleAuction_jax.envs import layout_version
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)

ROOT = Path(__file__).resolve().parents[2]
CONFIG = {"num_of_agents": 4, "init_cash": 20000, "max_step": 6}
RANDOM_HORIZON = {**CONFIG, "episode_length_mode": "random", "max_step_min": 3, "max_step_max": 9}
TRADE_BLOCK = {"num_of_agents": 3, "max_step": 5, "trade_history": 2}


def _gym():
    return load("interface_cases.json")


def test_the_layout_stamp_equals_gym_cdas():
    stamps = _gym()["stamps"]
    assert layout_version.layout_stamp() == stamps["default"]
    assert layout_version.layout_stamp(trade_history=3) == stamps["trade_history=3"]
    assert "trade_history" not in layout_version.layout_stamp()


def test_a_checkpoint_stamped_with_research_overlays_is_refused():
    """The research layer was removed (changelog 235); a checkpoint it trained has extra observation channels or
    another action, so its stamp's `overlays` is refused even though nothing else in the stamp differs."""
    stamp = dict(layout_version.layout_stamp(), overlays={"signals": ["signal", "q_none"]})
    with pytest.raises(ValueError, match="research overlays"):
        layout_version.check_layout_stamp({layout_version.LAYOUT_KEY: stamp}, "ckpt")
    layout_version.check_layout_stamp(
        {layout_version.LAYOUT_KEY: layout_version.layout_stamp()}, "ckpt"
    )


def test_a_research_overlay_in_the_env_config_is_refused():
    """The env config's `research` key named the removed research layer; it is refused like any key not ported."""
    with pytest.raises(NotImplementedError, match="research"):
        continuousDoubleAuctionEnv({"research": {"value": {}}})


def test_the_spaces_equal_gym_cdas_and_samples_stay_inside_them():
    gym = _gym()["spaces"]
    env = continuousDoubleAuctionEnv(CONFIG)
    assert env.obs_dim == gym["obs_dim"]
    assert env.action_heads == {**gym["heads"], "size": 1}
    assert env.agent_ids == gym["agents"]
    low, high = gym["size"]
    keys = jax.random.split(jax.random.PRNGKey(0), 400)
    acts = jax.vmap(env.sample_action)(keys)
    for head, n in env.action_heads.items():
        v = np.asarray(getattr(acts, head))
        if head == "size":
            assert v.min() >= low and v.max() <= high and v.dtype == np.float32
        else:
            assert v.min() == 0 and v.max() == n - 1, head  # every code is reached, none outside
    assert env.noop_action().category.tolist() == [0] * 4


def test_reset_is_deterministic_in_its_key_and_matches_gym_cdas_shapes_and_start():
    gym = _gym()["reset"]
    env = continuousDoubleAuctionEnv(CONFIG)
    reset = jax.jit(env.reset)
    s1, o1, i1 = reset(jax.random.PRNGKey(7))
    s2, o2, _ = reset(jax.random.PRNGKey(7))
    s3, _, _ = reset(jax.random.PRNGKey(8))
    assert o1.shape == (4, env.obs_dim) == (4, gym["width"])
    assert np.array_equal(np.asarray(o1), np.asarray(o2))
    assert float(s1.last_price) == float(s2.last_price)
    assert int(i1["episode_horizon"]) == gym["horizon"] == 6
    assert np.asarray(s1.accs.cash).tolist() == [20000 * 10**8] * 4
    prices = {float(reset(jax.random.PRNGKey(k))[0].last_price) for k in range(60)}
    assert min(prices) >= 10 and max(prices) <= 100 and len(prices) > 20  # the config's range
    assert float(s3.last_price) != float(s1.last_price) or len(prices) > 1


def test_a_random_horizon_is_drawn_at_reset_inside_the_configured_range():
    env = continuousDoubleAuctionEnv(RANDOM_HORIZON)
    horizons = {
        int(jax.jit(env.reset)(jax.random.PRNGKey(k))[2]["episode_horizon"]) for k in range(80)
    }
    assert min(horizons) >= 3 and max(horizons) <= 9 and len(horizons) >= 6
    drawn = _gym()["random_horizons"]  # gym-CDA's, over 40 seeds
    assert min(drawn) >= 3 and max(drawn) <= 9


def test_an_episode_ends_at_the_horizon_as_gym_cdas_does_and_auto_reset_starts_a_new_one():
    gym_steps = _gym()["episode_steps"]  # where gym-CDA's episode ended
    env = continuousDoubleAuctionEnv(CONFIG)
    state, obs, _ = jax.jit(env.reset)(jax.random.PRNGKey(0))
    step = jax.jit(env.step_auto)
    steps, done_at = 0, None
    for t in range(12):
        key = jax.random.PRNGKey(100 + t)
        act = env.sample_action(jax.random.PRNGKey(200 + t))
        before = state
        state, out = step(state, act, key)
        steps += 1
        if bool(out.done):
            done_at = steps
            break
    assert done_at == gym_steps == 6
    # the horizon is a termination of every agent still in the episode, not a truncation (#506)
    assert bool(out.all_terminated) and not bool(out.all_truncated)
    assert np.asarray(out.terminated)[np.asarray(out.reported)].all()
    # the step's own last observation is kept; the state and obs returned are a fresh episode's
    assert not np.array_equal(np.asarray(out.terminal_obs), np.asarray(out.obs))
    assert int(state.t_step) == 0 and int(before.t_step) == 5
    assert np.asarray(state.accs.cash).tolist() == [20000 * 10**8] * 4
    assert not bool(np.asarray(state.done).any()) and int(state.book.clock) == 0
    fresh_obs = jax.jit(env.reset)(jax.random.split(jax.random.PRNGKey(100 + 5))[1])[1]
    assert np.array_equal(np.asarray(out.obs), np.asarray(fresh_obs))


def test_an_unfinished_step_is_the_same_with_or_without_auto_reset():
    env = continuousDoubleAuctionEnv(CONFIG)
    state, _, _ = env.reset(jax.random.PRNGKey(3))
    act = env.sample_action(jax.random.PRNGKey(4))
    key = jax.random.PRNGKey(5)
    plain_state, plain = jax.jit(env.step)(state, act, jax.random.split(key)[0])
    auto_state, auto = jax.jit(env.step_auto)(state, act, key)
    assert not bool(auto.done)
    assert np.array_equal(np.asarray(auto.obs), np.asarray(plain.obs))
    assert np.array_equal(np.asarray(auto.reward), np.asarray(plain.reward))
    for a, b in zip(jax.tree_util.tree_leaves(plain_state), jax.tree_util.tree_leaves(auto_state)):
        assert np.array_equal(np.asarray(a), np.asarray(b))


def test_a_batch_of_environments_equals_the_environments_one_by_one():
    env = continuousDoubleAuctionEnv(CONFIG)
    n = 6
    keys = jax.random.split(jax.random.PRNGKey(0), n)
    states, obs, _ = jax.jit(env.reset_batch)(keys)
    step_b = jax.jit(env.step_batch)
    step_1 = jax.jit(env.step_auto)
    singles = [env.reset(k)[0] for k in keys]
    for t in range(8):  # past the horizon, so auto-reset is in the comparison
        ks = jax.random.split(jax.random.PRNGKey(10 + t), n)
        acts = jax.vmap(env.sample_action)(jax.random.split(jax.random.PRNGKey(50 + t), n))
        states, out = step_b(states, acts, ks)
        for i in range(n):
            act_i = jax.tree_util.tree_map(lambda x, i=i: x[i], acts)
            singles[i], out_i = step_1(singles[i], act_i, ks[i])
            assert np.array_equal(np.asarray(out.obs[i]), np.asarray(out_i.obs)), (t, i)
            assert np.array_equal(np.asarray(out.reward[i]), np.asarray(out_i.reward)), (t, i)
            assert bool(out.done[i]) == bool(out_i.done)
    for i in range(n):
        for a, b in zip(
            jax.tree_util.tree_leaves(jax.tree_util.tree_map(lambda x, i=i: x[i], states)),
            jax.tree_util.tree_leaves(singles[i]),
        ):
            assert np.array_equal(np.asarray(a), np.asarray(b))


def test_a_scanned_rollout_is_deterministic_and_conserves_money():
    env = continuousDoubleAuctionEnv({**CONFIG, "max_step": 40, "taker_fee_bps": 4})
    state, _, _ = env.reset(jax.random.PRNGKey(1))
    roll = jax.jit(lambda s, k: env.rollout(s, k, 30))
    s1, r1, d1 = roll(state, jax.random.PRNGKey(2))
    s2, r2, d2 = roll(state, jax.random.PRNGKey(2))
    assert np.array_equal(np.asarray(r1), np.asarray(r2)) and r1.shape == (30, 4)
    assert not bool(np.asarray(d1).any())  # a 40-step episode does not end in 30
    # NAV conservation: sum(NAV) + fees == the starting cash
    nav, fees = int(np.asarray(s1.accs.nav).sum()), int(np.asarray(s1.accs.fees_paid).sum())
    assert nav + fees == 4 * 20000 * 10**8
    assert float(np.abs(np.asarray(r1)).sum()) > 0  # something happened


def test_the_background_traders_reset_and_step_in_the_wrapper():
    from test_exogenous import HOLDERS, _exo

    exo = _exo(**HOLDERS)
    env = continuousDoubleAuctionEnv({**CONFIG, "init_cash": 20000, "exogenous": exo})
    state, obs, info = jax.jit(env.reset)(jax.random.PRNGKey(0))
    assert float(info["fundamental"]) == float(state.last_price) > 0
    assert state.accs.cash.shape[0] == 4 + 2 + 2 + 3
    state, out = jax.jit(env.step_auto)(
        state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2)
    )
    assert float(out.fundamental) > 0


def test_cda_rand_runs_with_the_configs_defaults_and_from_the_command_line():
    steps = CDA_rand.run_random(num_agents=3, max_step=12, seed=1)
    assert 1 <= steps <= 12 and steps == CDA_rand.run_random(num_agents=3, max_step=12, seed=1)
    assert CDA_rand.run_random(num_agents=3, max_step=12, seed=1, n_envs=4) <= 12
    run = subprocess.run(
        [sys.executable, str(ROOT / "gym_continuousDoubleAuction_jax" / "CDA_rand.py"),
         "--steps", "8", "--agents", "3"],
        capture_output=True, text=True, cwd=ROOT,
    )  # fmt: skip
    assert run.returncode == 0 and "completed 8 steps with 3 random agents" in run.stdout, (
        run.stderr
    )


def test_an_episode_with_a_trade_block_resets_to_gym_cdas_width_with_a_zero_block():
    """`reset` left the recent-trade block out of the first observation, so a run with `trade_history` > 0
    failed at its first step (239-wide bounds against a 233-wide row). gym-CDA's reset has the block, all zeros."""
    theirs = _gym()["trade_block"]
    env = continuousDoubleAuctionEnv(TRADE_BLOCK)
    state, obs, _ = env.reset(jax.random.PRNGKey(0))
    assert obs.shape == (3, 239) == (3, theirs["width"])
    book = 4 * 48
    assert not np.asarray(obs[:, book : book + 6]).any() and theirs["block_zero"]
    state, out = env.step(state, env.sample_action(jax.random.PRNGKey(1)), jax.random.PRNGKey(2))
    assert out.obs.shape == (3, 239)
