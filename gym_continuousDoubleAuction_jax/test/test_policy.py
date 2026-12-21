"""The JAX policy against gym-CDA's RLlib module (Phase 5a).

gym-CDA's default `mlp` module is built for the env's real spaces (with `vf_share_layers` both
ways), its weights are copied into the JAX network, and then, on real observations (with their
action masks) and on random ones: the masked logits, the value, the log-probability and the entropy
of actions drawn by RLlib's own distribution must be equal. The mask and logit slices equal the ones
gym-CDA derives; sampling must never draw a masked category and must follow the distribution; a new
network must start where torch's layers start.
"""

import numpy as np
import pytest
import torch

import jax
import jax.numpy as jnp

from ray.rllib.core.columns import Columns

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.train.model import action_mask as gym_mask
from gym_continuousDoubleAuction.train.model import model_handler as gym_mh
from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

TOL = dict(rtol=1e-4, atol=1e-4)


@pytest.fixture(scope="module")
def env():
    return continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000})


@pytest.fixture(scope="module")
def observations(env):
    """Real observations, with real masks (some categories refused), from random play."""
    out = []
    obs, _ = env.reset(seed=0)
    for i, sp in enumerate(env.action_spaces.values()):
        sp.seed(i)
    out += list(obs.values())
    for _ in range(25):
        obs, *_ = env.step({a: env.action_spaces[a].sample() for a in env.agents})
        out += list(obs.values())
    return np.stack(out).astype(np.float32)


def _torch_module(env, share):
    spec = gym_mh.build_trainable_module_spec(
        env.observation_spaces["agent_0"], env.action_spaces["agent_0"], vf_share_layers=share
    )
    return spec.build()


def test_the_mask_and_logit_slices_equal_gym_cdas(env):
    obs_mask, cat = gym_mask.slices_for(
        env.observation_spaces["agent_0"], env.action_spaces["agent_0"]
    )
    cfg = mh.model_config(env.observation_spaces["agent_0"].shape[0])
    n = cfg.category_n
    assert obs_mask == slice(cfg.obs_dim - n, cfg.obs_dim)
    assert cat == slice(0, n)
    assert (
        cfg.heads.n_logits
        == 29
        == gym_mh.build_trainable_module_spec(
            env.observation_spaces["agent_0"], env.action_spaces["agent_0"]
        )
        .build()
        .pi.net.mlp[0]
        .out_features
    )


@pytest.mark.parametrize("share", [False, True])
def test_logits_value_logp_and_entropy_equal_gym_cdas_on_real_observations(
    env, observations, share
):
    module = _torch_module(env, share)
    cfg = mh.model_config(observations.shape[1], vf_share_layers=share)
    params = mh.from_torch(cfg, module)
    o = torch.tensor(observations)
    with torch.no_grad():
        out = module.forward_train({Columns.OBS: o})
        want_logits = out[Columns.ACTION_DIST_INPUTS].numpy()
        want_value = module.compute_values({Columns.OBS: o}).numpy()
        dist = module.get_train_action_dist_cls().from_logits(out[Columns.ACTION_DIST_INPUTS])
        torch.manual_seed(0)
        sampled = dist.sample()
        want_logp = dist.logp(sampled).numpy()
        want_entropy = dist.entropy().numpy()
    logits, value = jax.jit(lambda p, x: mh.forward(cfg, p, x))(params, jnp.asarray(observations))
    # a masked logit is -1e9 + a small number: compare the live ones, and that the same are masked
    live = want_logits > -1e8
    assert (np.asarray(logits) > -1e8).tolist() == live.tolist()
    np.testing.assert_allclose(np.asarray(logits)[live], want_logits[live], **TOL)
    np.testing.assert_allclose(np.asarray(value), want_value, **TOL)
    assert (~live).sum() > 20, "the real observations never refused a category"
    action = {
        k: jnp.asarray(v.numpy()).reshape(len(observations), -1)[:, 0] for k, v in sampled.items()
    }
    action = {k: (v.astype(jnp.int32) if k != "size" else v) for k, v in action.items()}
    got_logp = ad.logp(logits, action, cfg.heads)
    np.testing.assert_allclose(np.asarray(got_logp), want_logp, **TOL)
    np.testing.assert_allclose(np.asarray(ad.entropy(logits, cfg.heads)), want_entropy, **TOL)
    # the value head alone, and the logits alone, equal the pair
    np.testing.assert_allclose(
        np.asarray(mh.value(cfg, params, jnp.asarray(observations))), want_value, **TOL
    )


def test_random_observations_and_random_weights_agree_too(env):
    module = _torch_module(env, False)
    for p in module.parameters():  # the default init is small; make the layers matter
        torch.nn.init.normal_(p, 0.0, 0.3)
    cfg = mh.model_config(233)
    params = mh.from_torch(cfg, module)
    rng = np.random.default_rng(1)
    x = rng.normal(size=(64, 233)).astype(np.float32)
    x[:, -9:] = (rng.random((64, 9)) < 0.6).astype(np.float32)
    x[:, -9] = 1.0  # pass is always possible
    with torch.no_grad():
        out = module.forward_train({Columns.OBS: torch.tensor(x)})
        want = out[Columns.ACTION_DIST_INPUTS].numpy()
        want_v = module.compute_values({Columns.OBS: torch.tensor(x)}).numpy()
    logits, v = mh.forward(cfg, params, jnp.asarray(x))
    live = want > -1e8
    np.testing.assert_allclose(np.asarray(logits)[live], want[live], rtol=1e-3, atol=1e-3)
    np.testing.assert_allclose(np.asarray(v), want_v, rtol=1e-3, atol=1e-3)


def test_sampling_never_draws_a_masked_category_and_follows_the_distribution():
    cfg = mh.model_config(233)
    params = mh.init(cfg, jax.random.PRNGKey(0))
    obs = np.zeros((1, 233), np.float32)
    obs[0, -9:] = [1, 1, 1, 0, 0, 1, 1, 0, 0]
    obs = jnp.asarray(np.repeat(obs, 20000, 0))
    lg, _ = mh.forward(cfg, params, obs)
    lg = lg.at[:, 27].set(0.7).at[:, 28].set(-0.9)  # a size head that is not standard normal
    act = jax.jit(lambda k: ad.sample(k, lg, cfg.heads))(jax.random.PRNGKey(1))
    cats = np.asarray(act["category"])
    assert set(np.unique(cats)) <= {0, 1, 2, 5, 6}
    probs = np.asarray(jax.nn.softmax(lg[0, :9]))
    freq = np.bincount(cats, minlength=9) / len(cats)
    np.testing.assert_allclose(freq, probs, atol=0.02)
    mean, log_std = np.asarray(lg[0, 27]), np.asarray(lg[0, 28])
    size = np.asarray(act["size"])
    assert abs(size.mean() - mean) < 0.05 and abs(size.std() - np.exp(log_std)) < 0.05
    for head, n in (("order_slot", 5), ("price", 10), ("price_offset", 3)):
        assert np.asarray(act[head]).min() == 0 and np.asarray(act[head]).max() == n - 1


def test_act_returns_the_mode_or_a_sample_with_its_own_logp(env, observations):
    cfg = mh.model_config(observations.shape[1])
    params = mh.init(cfg, jax.random.PRNGKey(3))
    x = jnp.asarray(observations[:16])
    a_mode, lp_mode, v = jax.jit(lambda p, o: mh.act(cfg, p, o, None, True))(params, x)
    lg, v2 = mh.forward(cfg, params, x)
    assert np.array_equal(np.asarray(a_mode["category"]), np.asarray(jnp.argmax(lg[:, :9], -1)))
    assert np.array_equal(np.asarray(a_mode["size"]), np.asarray(lg[:, 27]))  # the mean
    np.testing.assert_allclose(np.asarray(lp_mode), np.asarray(ad.logp(lg, a_mode, cfg.heads)))
    a, lp, _ = jax.jit(lambda p, o, k: mh.act(cfg, p, o, k))(params, x, jax.random.PRNGKey(4))
    np.testing.assert_allclose(np.asarray(lp), np.asarray(ad.logp(lg, a, cfg.heads)), rtol=1e-6)
    assert np.allclose(np.asarray(v), np.asarray(v2))


def test_a_new_network_has_torchs_shapes_and_starts_where_torchs_layers_start(env):
    for share in (False, True):
        module = _torch_module(env, share)
        cfg = mh.model_config(233, vf_share_layers=share)
        params = mh.init(cfg, jax.random.PRNGKey(0))
        theirs = mh.from_torch(cfg, module)
        mine = jax.tree_util.tree_map(lambda x: x.shape, params)
        assert mine == jax.tree_util.tree_map(lambda x: x.shape, theirs)
    cfg = mh.model_config(233)
    params = mh.init(cfg, jax.random.PRNGKey(0))
    for layer in params["actor"] + params["critic"] + [params["pi"], params["vf"]]:
        bound = 1.0 / np.sqrt(layer["w"].shape[0])
        for t in (layer["w"], layer["b"]):
            t = np.asarray(t)
            assert np.abs(t).max() <= bound
            if t.size > 100:  # uniform in +/- bound: it reaches the bound and has that std
                assert np.abs(t).max() > 0.9 * bound
                assert abs(t.std() - bound / np.sqrt(3)) < 0.15 * bound
    assert not np.array_equal(
        np.asarray(params["actor"][0]["w"]), np.asarray(params["critic"][0]["w"])
    )


def test_bad_settings_are_refused_and_the_config_is_read():
    cfg = mh.model_config(233)
    assert cfg.fcnet_hiddens == (256, 256) and cfg.fcnet_activation == "tanh"
    assert not cfg.vf_share_layers and cfg.heads.n_logits == 29
    with pytest.raises(ValueError, match="fcnet_activation"):
        mh.model_config(233, fcnet_activation="gelu2")
    small = mh.model_config(233, fcnet_hiddens=[8, 4], fcnet_activation="relu")
    p = mh.init(small, jax.random.PRNGKey(0))
    assert [l["w"].shape for l in p["actor"]] == [(233, 8), (8, 4)] and p["pi"]["w"].shape == (
        4,
        29,
    )
