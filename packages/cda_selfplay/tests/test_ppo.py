"""The core PPO loop (L0.1) and the K1 market: shapes, masks, and one cheap end-to-end pass."""

from __future__ import annotations

import numpy as np
import pytest

jax = pytest.importorskip("jax")
pytest.importorskip("optax")

import jax.numpy as jnp  # noqa: E402

from cda_selfplay import config as cfgmod  # noqa: E402
from cda_selfplay import known_truth as kt  # noqa: E402
from cda_selfplay import market as mk  # noqa: E402
from cda_selfplay import ppo  # noqa: E402

CFG = cfgmod.load(episode_len=16)
PCFG = cfgmod.load_ppo(hidden=32, n_envs=4, rollout_len=8, minibatches=2, epochs=2)


def test_ppo_config_rejects_unknown_and_out_of_range():
    with pytest.raises(KeyError):
        cfgmod.load_ppo(not_a_key=1)
    with pytest.raises(ValueError):
        cfgmod.load_ppo(clip=1.5)


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_relative_actions_cover_grid_and_respect_deadline(offset):
    cfg = cfgmod.load()
    assert cfg.progress_coefficient == 0 and cfg.target_penalty == 0.05
    assert cfg.urgency_window == cfg.relative_window == 20
    init, _, act = ppo.make(cfg, PCFG)
    runner = init(jax.random.PRNGKey(8))
    s = runner.states
    s = s._replace(
        t=jnp.full_like(s.t, 150),
        target=jnp.broadcast_to(jnp.array([30, -30, 40, -40, 30, 30, 30, 30]), s.target.shape),
        deadline=150 + jnp.broadcast_to(jnp.array([20, 1, 1, 1, 21, 0, -1, 1]), s.target.shape),
        has_target=jnp.broadcast_to(jnp.arange(8) != 7, s.target.shape),
    )
    layer = runner.params["pi"][-1]
    layer["w"] = jnp.zeros_like(layer["w"])
    layer["b"] = jnp.arange(layer["b"].size, dtype=jnp.float32).at[10 + offset].set(100)
    acts, obs, heads, _ = act(runner.params, s, runner.key, True)
    anchors = np.array([8, 2, 9, 1, 5, 5, 5, 5])
    np.testing.assert_array_equal(acts[0, :, 0], anchors + offset)
    for i, anchor in enumerate(anchors):
        np.testing.assert_array_equal(heads[0][0, i], layer["b"][10 - anchor : 21 - anchor])
    np.testing.assert_array_equal(heads[1][0, 0], layer["b"][21:26])
    np.testing.assert_array_equal(heads[2][0, 0], layer["b"][26:])
    d = cfgmod.load(relative_window=0)
    np.testing.assert_array_equal(obs, jax.vmap(lambda state: mk.observe(d, state))(s))


def test_the_told_market_tells_seat_zero_only():
    s = kt.reset_told(CFG, jax.random.PRNGKey(0))
    assert int(s.quality[0]) == mk.HIGH and bool(jnp.all(s.quality[1:] == mk.NONE))
    assert float(s.signal[0]) == float(s.value)
    s, _, _, _ = mk.step(
        CFG, s, ppo.random_actions(CFG, jax.random.PRNGKey(1), (CFG.learning_seats,))
    )
    assert float(s.signal[0]) == pytest.approx(float(s.value))
    assert bool(s.active[0])
    assert float(s.risk[0]) == 0.0 and not bool(s.has_target[0])


def test_an_iteration_runs_and_changes_the_policy():
    init, iterate, act = ppo.make(CFG, PCFG)
    r = init(jax.random.PRNGKey(2))
    before = jax.tree.map(lambda x: x.copy(), r.params)
    for _ in range(3):  # 24 steps over 16-step episodes: at least one episode ends
        r, st = iterate(r)
        assert all(np.isfinite(float(x)) for x in st)
    assert int(st.episodes) >= 0
    diff = jax.tree.map(lambda a, b: float(jnp.max(jnp.abs(a - b))), before, r.params)
    assert max(jax.tree.leaves(diff)) > 0
    acts, obs, heads, value = act(r.params, r.states, jax.random.PRNGKey(3))
    assert acts.shape == (PCFG.n_envs, CFG.learning_seats, 3)
    assert obs.shape == (PCFG.n_envs, CFG.learning_seats, mk.obs_dim(CFG))
    assert ppo.features(r.params, obs).shape == (PCFG.n_envs, CFG.learning_seats, PCFG.hidden)


@pytest.mark.parametrize("window", [0, 20])
def test_uncontrolled_seats_act_at_random_and_are_left_out_of_the_loss(window):
    cfg = cfgmod.load(episode_len=16, relative_window=window)
    controlled = (True,) + (False,) * (CFG.learning_seats - 1)
    init, iterate, act = ppo.make(cfg, PCFG, controlled)
    r = init(jax.random.PRNGKey(4))
    # Decreasing scores prefer legal bin 0 for every target, even when the
    # most negative raw offset is outside the allowed range.
    params = jax.tree.map(lambda x: x, r.params)
    layer = params["pi"][-1]
    layer["w"] = jnp.zeros_like(layer["w"])
    layer["b"] = -jnp.arange(layer["b"].size, dtype=jnp.float32)
    acts, *_ = act(params, r.states, jax.random.PRNGKey(5), greedy=True)
    assert bool(jnp.all(acts[:, 0, 0] == 0))
    assert float(jnp.mean(acts[:, 1:, 0] == 0)) < 0.5
    r, st = iterate(r)
    assert np.isfinite(float(st.loss))


def test_k1_check_runs_end_to_end():
    res = kt.k1_check(
        CFG, PCFG, iterations=2, seed=0, eval_episodes=4, log_every=1, log=lambda row: None
    )
    for key in ("trained_mean_pnl", "scripted_mean_pnl", "passed", "curve"):
        assert key in res
    assert len(res["curve"]) == 2
