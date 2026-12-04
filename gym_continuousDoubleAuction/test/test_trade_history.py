"""The recent-trade history block: the last N prints, as they printed (`trade_history`).

Off by default (`trade_history: 0`), which leaves the observation as it was. With N > 0
the shared public prefix gains N prints after the book stack and before the private
block, newest first, three floats each: the aggressor-signed size on the book's
`sqrt(q / limit_max_size)` scale, the price's distance from the current midpoint in
grid widths (`ticks / k_rows`), and `log1p` of the print's age in steps. A slot with
no print is all zeros; a real print never has size 0.
"""

import gymnasium as gym
import numpy as np
import pytest

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction.envs.exchg.state_helper import (
    MASK_FIELDS,
    PRIVATE_FIELDS,
    TRADE_HISTORY_FIELDS,
)
from gym_continuousDoubleAuction.envs.layout_version import check_layout_stamp, layout_stamp
from gym_continuousDoubleAuction.train.model.action_mask import mask_slice
from gym_continuousDoubleAuction.train.model.encoders.obs_layout import ObsLayout, split_private

N = 8
WIDTH = len(TRADE_HISTORY_FIELDS)


def _env(**overrides):
    config = {
        "num_of_agents": 4,
        "is_render": False,
        "max_step": 60,
        "initial_price_min": 100,
        "initial_price_max": 100,
    }
    config.update(overrides)
    env = continuousDoubleAuctionEnv(config)
    return env


def _block(env, obs):
    start = env.n_hist * env.snapshot_dim
    return obs[start : start + env.trade_history * WIDTH].reshape(env.trade_history, WIDTH)


def _random_steps(env, steps, seed=0):
    rng = np.random.default_rng(seed)
    obs, _ = env.reset(seed=seed)
    for _ in range(steps):
        actions = {}
        for agent in env.agents:
            a = env.action_spaces[agent].sample()
            a["category"] = int(rng.choice([1, 5, 2, 6]))
            actions[agent] = a
        before = len(env.LOB.tape)
        obs, _r, term, trunc, _i = env.step(actions)
        yield obs, before
        if term.get("__all__") or trunc.get("__all__"):
            return


def _first_trade(env, seed):
    """The observation after the first step that printed."""
    for obs, before in _random_steps(env, 40, seed=seed):
        if len(env.LOB.tape) > before:
            return obs
    pytest.fail("no trade in 40 steps of random market and limit orders")


def _last(env, steps, seed):
    """The observation after `steps` steps of random play, and the prints they made."""
    obs, made = None, 0
    for obs, before in _random_steps(env, steps, seed=seed):  # noqa: B007
        made += len(env.LOB.tape) - before
    return obs, made


def test_off_by_default_leaves_the_observation_as_it_was():
    env = _env()
    assert env.trade_history == 0
    assert env.observation_spaces["agent_0"].shape == (
        env.n_hist * env.snapshot_dim + len(PRIVATE_FIELDS),
    )


def test_the_block_sits_between_the_stack_and_the_private_block():
    off, on = _env(), _env(trade_history=N)
    width = on.observation_spaces["agent_0"].shape[0]
    assert width == off.observation_spaces["agent_0"].shape[0] + N * WIDTH
    # The private block, and the mask that closes it, are still the tail.
    assert mask_slice(on.observation_spaces["agent_0"]) == slice(width - len(MASK_FIELDS), width)


def test_reset_shows_no_prints():
    env = _env(trade_history=N)
    obs, _ = env.reset(seed=3)
    assert not _block(env, obs["agent_0"]).any()


def test_newest_print_is_the_last_tape_entry():
    env = _env(trade_history=N)
    obs = _first_trade(env, 5)
    last = env.LOB.tape[-1]
    sign = 1.0 if last["init_party"]["side"] == "bid" else -1.0
    size = sign * np.sqrt(float(last["quantity"]) / float(env.limit_max_size))
    ticks = (float(last["price"]) - env.mid_price()) / float(env.min_tick)
    newest = _block(env, obs["agent_0"])[0]
    assert newest[0] == pytest.approx(size, rel=1e-5)
    assert newest[1] == pytest.approx(ticks / env.k_rows, rel=1e-5, abs=1e-6)
    assert newest[2] == 0.0  # printed on the step just taken
    # Shared: every agent sees the same prints.
    for agent in env.agents:
        assert np.array_equal(_block(env, obs[agent]), _block(env, obs["agent_0"]))


def test_a_quiet_step_ages_the_prints():
    env = _env(trade_history=N)
    obs = _first_trade(env, 5)
    first = _block(env, obs["agent_0"]).copy()
    passing = {
        agent: {
            "category": 0,
            "order_slot": 0,
            "price": 0,
            "price_offset": 1,
            "size": np.zeros(1, dtype=np.float32),
        }
        for agent in env.agents
    }
    tape = len(env.LOB.tape)
    obs, *_ = env.step(passing)
    if len(env.LOB.tape) != tape:
        pytest.skip("a resting order crossed on a pass step")
    later = _block(env, obs["agent_0"])
    present = first[:, 0] != 0
    assert np.array_equal(later[present, 0], first[present, 0])
    assert np.allclose(np.expm1(later[present, 2]), np.expm1(first[present, 2]) + 1.0)


def test_the_block_keeps_the_newest_n_and_resets():
    env = _env(trade_history=2)
    obs, seen = _last(env, 60, 7)
    assert seen > 2, "the test needs more prints than slots"
    assert (_block(env, obs["agent_0"])[:, 0] != 0).all()
    obs, _ = env.reset(seed=8)
    assert not _block(env, obs["agent_0"]).any()


def test_random_play_stays_inside_the_declared_bounds():
    env = _env(trade_history=16)
    clipped = 0
    for _obs, _before in _random_steps(env, 60, seed=11):
        clipped += sum(t.acc.num_obs_clipped_step for t in env.agent_traders)
    assert clipped == 0


@pytest.mark.parametrize("bad", [-1, 1.5, "8", True, 10_000])
def test_bad_lengths_are_refused_by_name(bad):
    with pytest.raises(ValueError, match="trade_history"):
        _env(trade_history=bad)


def test_obs_layout_reads_past_the_block_when_told_its_width():
    env = _env(trade_history=N)
    space = env.observation_spaces["agent_0"]
    layout = ObsLayout.from_obs_space(space, book_mode=env.book_mode, tape_dim=N * WIDTH)
    assert layout.n_hist == env.n_hist
    assert layout.flat_dim == space.shape[0]
    obs, _ = env.reset(seed=2)
    book, private = split_private(obs["agent_0"], layout)
    assert book.shape[0] == env.n_hist * env.snapshot_dim
    assert private.shape[0] == len(PRIVATE_FIELDS)
    assert np.array_equal(private[-len(MASK_FIELDS) :], obs["agent_0"][-len(MASK_FIELDS) :])


def test_a_space_that_is_not_this_env_still_has_no_mask():
    space = gym.spaces.Box(-1, 1, shape=(4 * 48 + 9,), dtype=np.float32)
    assert mask_slice(space) is None


def test_the_layout_stamp_records_the_length():
    assert "trade_history" not in layout_stamp("grid")  # old stamps stay equal
    assert layout_stamp("grid", trade_history=N)["trade_history"] == N
    sidecar = {"layout": layout_stamp("grid", trade_history=N)}
    check_layout_stamp(sidecar, "ckpt", book_mode="grid", trade_history=N)
    with pytest.raises(ValueError, match="trade_history"):
        check_layout_stamp(sidecar, "ckpt", book_mode="grid", trade_history=0)
    with pytest.raises(ValueError, match="trade_history"):
        check_layout_stamp({"layout": layout_stamp("grid")}, "ckpt", trade_history=N)


def test_train_config_passes_it_to_the_env_and_refuses_tokenising_encoders():
    from gym_continuousDoubleAuction.train.config import TrainConfig

    assert TrainConfig(trade_history=N).env_config["trade_history"] == N
    with pytest.raises(ValueError, match="trade_history"):
        TrainConfig(trade_history=N, encoder_type="transformer")
