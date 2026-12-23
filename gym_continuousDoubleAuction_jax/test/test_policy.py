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
    cfg = mh.model_config(observations.shape[1], vf_share_layers=share, size_dist="gaussian")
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
    cfg = mh.model_config(233, size_dist="gaussian")  # RLlib's head: the statistics below are its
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
    cfg = mh.model_config(observations.shape[1], size_dist="gaussian")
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


# --- the Beta size head (issues #516-#518) ---------------------------------------------------------


def _beta_heads():
    return ad.Heads(9, 5, 10, 3, size_dist="beta", size_map="log", size_eps=1e-6)


def test_the_default_size_head_is_the_configured_beta_and_the_gaussian_stays_rllibs():
    from gym_continuousDoubleAuction_jax import config_loader

    policy = config_loader.constants("jax_policy")
    assert (policy["size_distribution"], policy["size_mapping"]) == ("beta", "log")
    beta, gauss = mh.model_config(233), mh.model_config(233, size_dist="gaussian")
    assert (beta.heads.size_dist, beta.heads.size_map) == ("beta", "log")
    assert gauss.heads.size_dist == "gaussian"
    assert beta.heads.n_logits == gauss.heads.n_logits == 9 + 5 + 10 + 3 + 2  # the same two outputs


def test_the_beta_size_head_is_an_exact_beta_distribution():
    from scipy import integrate, stats

    h = _beta_heads()
    rng = np.random.default_rng(0)
    logits = jnp.asarray(rng.normal(0, 1.5, (64, h.n_logits)), jnp.float32)
    raw = np.asarray(logits[:, -2:], np.float64)
    a, b = 1 + np.log1p(np.exp(raw[:, 0])), 1 + np.log1p(np.exp(raw[:, 1]))  # 1 + softplus
    act = ad.sample(jax.random.PRNGKey(1), logits, h)
    u = np.asarray(act["size"], np.float64)
    assert ((0 < u) & (u < 1)).all()  # every draw is a legal size: nothing to clip
    lp_size = np.asarray(ad.logp(logits, act, h)) - np.asarray(
        ad.logp(logits, dict(act, size=jnp.full_like(act["size"], 0.5)), h)
    )
    np.testing.assert_allclose(
        lp_size, stats.beta.logpdf(u, a, b) - stats.beta.logpdf(0.5, a, b), rtol=1e-4, atol=1e-4
    )
    discrete = ad.Heads(9, 5, 10, 3)
    ent = np.asarray(ad.entropy(logits, h)) - np.asarray(ad.entropy(logits, discrete))
    gauss_part = 0.5 + 0.5 * np.log(2 * np.pi) + np.asarray(logits[:, -1])
    np.testing.assert_allclose(ent + gauss_part, stats.beta.entropy(a, b), rtol=1e-4, atol=1e-4)
    assert (stats.beta.entropy(a, b) <= 1e-9).all()  # bounded above by the flat distribution's 0
    mode = np.asarray(ad.mode(logits, h)["size"])
    np.testing.assert_allclose(mode, (a - 1) / (a + b - 2), rtol=1e-4, atol=1e-5)
    # KL(p || q) of the size head against a numerical integral
    other = jnp.asarray(rng.normal(0, 1.5, logits.shape), jnp.float32)
    ra = np.asarray(other[:, -2:], np.float64)
    a2, b2 = 1 + np.log1p(np.exp(ra[:, 0])), 1 + np.log1p(np.exp(ra[:, 1]))
    kl_size = np.asarray(ad.kl(logits, other, h)) - np.asarray(ad.kl(logits, other, discrete))
    for i in range(4):
        num, _ = integrate.quad(
            lambda x, i=i: (
                stats.beta.pdf(x, a[i], b[i])
                * (stats.beta.logpdf(x, a[i], b[i]) - stats.beta.logpdf(x, a2[i], b2[i]))
            ),
            0,
            1,
        )
        g = (logits[i, -1], other[i, -1], logits[i, -2], other[i, -2])
        gauss_kl = float(
            g[1] - g[0] + (np.exp(2 * g[0]) + (g[2] - g[3]) ** 2) / (2 * np.exp(2 * g[1])) - 0.5
        )
        assert abs(kl_size[i] + gauss_kl - num) < 1e-3, i
    # a stored draw at an edge (float32 rounding) gives a finite log-probability
    edge = dict(act, size=jnp.where(jnp.arange(64) % 2 == 0, 0.0, 1.0).astype(jnp.float32))
    assert np.isfinite(np.asarray(ad.logp(logits, edge, h))).all()


def test_the_log_mapping_makes_the_orders_the_env_sends():
    """The policy turns its draw `u` into the fraction the env's unchanged decoding expects, so a
    market order of `u` sends round(51^u) contracts and a limit order round(501^u)."""
    from gym_continuousDoubleAuction_jax.envs.exchg import action_helper as ah
    from gym_continuousDoubleAuction_jax.train import rollout

    acfg = ah.from_config()
    u = jnp.linspace(0.0, 1.0, 11)
    for category, kind, top in (
        (1, "market", 51),
        (2, "limit", 501),
        (5, "market", 51),
        (6, "limit", 501),
    ):
        cat = jnp.full(u.shape, category)
        frac = rollout.size_fraction(acfg, cat, u, "log")
        otype = ah.decode(
            acfg, cat, frac, jnp.zeros_like(cat), jnp.ones_like(cat), jnp.zeros_like(cat), 100
        ).otype
        sizes = np.asarray(ah._size(acfg, otype, frac))
        np.testing.assert_array_equal(
            sizes, np.rint(top ** np.asarray(u)).astype(int), err_msg=kind
        )
    lin = np.asarray(
        ah._size(
            acfg,
            jnp.full(u.shape, 1),
            rollout.size_fraction(acfg, jnp.full(u.shape, 1), u, "linear"),
        )
    )
    assert lin[0] == 1 and lin[-1] == 51 and (np.diff(lin) >= 0).all()


def test_a_checkpoint_of_another_size_distribution_is_refused():
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    current = {"vf_share_layers": False, "size_distribution": "beta"}
    with pytest.raises(ValueError, match="size_distribution"):
        ck.check_config({"vf_share_layers": False}, current)  # a checkpoint from before: Gaussian
    ck.check_config({"vf_share_layers": False, "size_distribution": "beta"}, current)
