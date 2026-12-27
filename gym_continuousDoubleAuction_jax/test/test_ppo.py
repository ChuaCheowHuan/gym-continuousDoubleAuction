"""The JAX PPO against RLlib's learner as gym-CDA trains with it (Phase 5b).

A real `CDAPPOTorchLearner` was built for the env's spaces, given this network's initial weights,
and its `compute_loss_for_module` was the oracle (`golden/generate_train.py` (tag `rllib-final`)): on real observations
with real masks, behaviour logits that differ from the current ones (so the ratio and the KL are
not trivial), random advantages and value targets, its loss, its gradient and six Adam steps are
stored in `golden/ppo_cases.json` with the batch, and the JAX PPO must give the same. A gradient or
weight array too large to store whole is stored as a sketch (`frozen.sketch`): its norm and its
projections on fixed random directions, held to the elementwise tolerance the comparison always
had. GAE equals RLlib's `compute_value_targets` on episodes that terminate and that are cut off;
the entropy schedule and the KL coefficient follow RLlib's `Scheduler` and
`_update_module_kl_coeff`; the `jax_ppo` constants equal RLlib's defaults and the rest are what
gym-CDA's `TrainConfig` says.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import assert_tree_close, load, unpack
from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.train import gae, ppo
from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

CASES = "ppo_cases.json"
HEADS = ("category", "order_slot", "price", "price_offset", "size")
BATCH_SEEDS = (0, 5)
ADAM_STEPS = 6


def initial(obs_dim):
    """The weights the learner started from: this network's initial ones, RLlib's size head."""
    mcfg = mh.model_config(obs_dim, size_dist="gaussian")
    return mcfg, mh.init(mcfg, jax.random.PRNGKey(0))


def _batch(seed):
    """A stored batch as a JAX `Batch`: behaviour logits are the learner's current ones plus noise
    on the live categories, the actions were drawn from the behaviour policy by RLlib."""
    b = load(CASES)[f"batch/{seed}"]
    acts = {k: jnp.asarray(unpack(b["actions"][k])) for k in HEADS}
    acts = {k: v.astype(jnp.int32 if k != "size" else jnp.float32) for k, v in acts.items()}
    obs = unpack(load(CASES)["observations"])
    return obs, ppo.Batch(
        jnp.asarray(obs), acts, jnp.asarray(unpack(b["logp"])), jnp.asarray(unpack(b["logits"])),
        jnp.asarray(unpack(b["adv"])), jnp.asarray(unpack(b["targets"])),
    )  # fmt: skip


def noisy_batch(rng, n, cur):
    """The noise on the behaviour logits and the advantages and targets of a batch of `n`."""
    noise = rng.normal(0, 0.15, cur.shape).astype(np.float32)
    adv = rng.normal(size=n).astype(np.float32)
    targets = rng.normal(0, 3, size=n).astype(np.float32)
    targets[::7] += 40.0  # some value errors past the clip
    return noise, adv, targets


def _cfg(**over):
    """The reference's settings: no gradient clip, which RLlib leaves unset."""
    ref = {"gamma": 0.99, "lambda_": 0.95, "lr": 5e-5, "grad_clip": None}
    return ppo.from_config(256, **{**ref, **over})


def test_the_loss_its_metrics_and_its_gradient_equal_rllibs():
    stored = load(CASES)["loss"]
    obs, jb = _batch(0)
    mcfg, params = initial(obs.shape[1])
    cfg = _cfg(entropy_coeff=0.01, entropy_coeff_final=0.01)
    kl_coeff, ent = stored["kl_coeff"], stored["entropy_coeff"]
    (loss_j, metrics), grads = jax.value_and_grad(
        lambda p: ppo.loss(cfg, mcfg, p, jb, kl_coeff, ent), has_aux=True
    )(params)
    loss_t = stored["loss"]
    assert abs(float(loss_j) - loss_t) < 1e-4 * max(1.0, abs(loss_t)), (loss_j, loss_t)
    assert float(metrics["mean_kl"]) > 1e-4 and float(metrics["vf_loss_unclipped"]) > float(
        metrics["vf_loss"]
    )
    assert_tree_close(jax.tree_util.tree_leaves(grads), stored["grads"], rtol=2e-3, atol=2e-5)


def test_without_the_kl_term_and_with_a_mask_the_loss_is_the_mean_over_valid_samples():
    obs, jb = _batch(0)
    mcfg, params = initial(obs.shape[1])
    cfg = _cfg(entropy_coeff=0.0, entropy_coeff_final=0.0)
    keep = np.arange(len(obs)) % 3 != 0
    masked = jb._replace(mask=jnp.asarray(keep))
    sub = jax.tree_util.tree_map(lambda x: x[jnp.asarray(keep)], jb._replace(mask=None))
    a, _ = ppo.loss(cfg, mcfg, params, masked, 0.2, 0.0)
    b, _ = ppo.loss(cfg, mcfg, params, sub, 0.2, 0.0)
    assert abs(float(a) - float(b)) < 1e-5
    off = cfg._replace(use_kl_loss=False)
    with_kl, m1 = ppo.loss(cfg, mcfg, params, jb, 0.2, 0.0)
    no_kl, m2 = ppo.loss(off, mcfg, params, jb, 0.2, 0.0)
    assert (
        abs(float(with_kl - no_kl) - 0.2 * float(m1["mean_kl"])) < 1e-6
        and float(m2["mean_kl"]) == 0.0
    )


ADAM = dict(
    entropy_coeff=0.01,
    entropy_coeff_final=0.01,
    adam_betas=(0.9, 0.99),
    adam_weight_decay=0.01,
    lr=1e-3,
)


def test_an_adam_step_and_a_training_loop_equal_torchs():
    stored = load(CASES)["adam"]
    obs, jb = _batch(5)
    mcfg, params = initial(obs.shape[1])
    cfg = _cfg(**ADAM)
    tx = ppo.optimizer(cfg)
    state = tx.init(params)
    kl_coeff = stored["kl_coeff"]
    step = jax.jit(lambda p, s: ppo.train_step(cfg, mcfg, tx, p, s, jb, kl_coeff, 0.01))
    for _ in range(ADAM_STEPS):
        params, state, _ = step(params, state)
    assert_tree_close(jax.tree_util.tree_leaves(params), stored["params"], rtol=2e-3, atol=2e-5)


def test_the_clip_bounds_the_gradient_and_leaves_the_optimizers_state_as_it_was():
    """Issue #594: a gradient past the norm is scaled to it and a smaller one is not touched; the state
    has the same leaves with and without a clip, so a checkpoint from before the clip still restores."""
    params = {"w": jnp.zeros(4)}
    plain, clipped = ppo.optimizer(_cfg()), ppo.optimizer(_cfg(grad_clip=0.5))
    state = clipped.init(params)
    paths = lambda s: [p for p, _ in jax.tree_util.tree_flatten_with_path(s)[0]]  # noqa: E731
    assert paths(state) == paths(plain.init(params))

    def first_moment(tx, g):  # Adam's first moment after one step is (1 - b1) x the gradient it saw
        _, new = tx.update({"w": jnp.full(4, g)}, state, params)
        return np.asarray(new[0].mu["w"]) / (1 - 0.9)

    np.testing.assert_allclose(np.linalg.norm(first_moment(clipped, 100.0)), 0.5, rtol=1e-5)
    np.testing.assert_allclose(first_moment(clipped, 0.1), 0.1, rtol=1e-5)
    np.testing.assert_allclose(first_moment(plain, 100.0), 100.0, rtol=1e-5)


def gae_trials():
    """The 40 seeded episodes of the GAE test: (values, rewards, terminated)."""
    rng = np.random.default_rng(0)
    out = []
    for trial in range(40):
        n = int(rng.integers(1, 30))
        values = rng.normal(size=n + 1).astype(np.float64)  # the last is the bootstrap value
        rewards = rng.normal(size=n)
        out.append((values, rewards, bool(trial % 2)))
    return out, rng


def gae_flags(n, terminated):
    term, trunc = np.zeros(n + 1), np.zeros(n + 1)
    (term if terminated else trunc)[n - 1] = 1.0
    return term, trunc


def test_gae_equals_rllibs_value_targets_on_terminated_and_truncated_episodes():
    gamma, lam = 0.97, 0.9
    trials, rng = gae_trials()
    for (values, rewards, terminated), want in zip(trials, load(CASES)["gae"], strict=True):
        n = len(rewards)
        term, trunc = gae_flags(n, terminated)
        want = unpack(want)
        tj, aj = gae.value_targets(
            jnp.asarray(values[:n]), jnp.asarray(values[1 : n + 1]), jnp.asarray(rewards),
            jnp.asarray(term[:n]), jnp.asarray(trunc[:n]), gamma, lam,
        )  # fmt: skip
        np.testing.assert_allclose(np.asarray(tj), want, rtol=1e-4, atol=1e-5)
        np.testing.assert_allclose(np.asarray(aj), want - values[:n], rtol=1e-4, atol=1e-5)
    # several episodes back to back in one array, and a batch axis
    n = 24
    v, nv = rng.normal(size=(n, 3)), rng.normal(size=(n, 3))
    r = rng.normal(size=(n, 3))
    t = (rng.random((n, 3)) < 0.1).astype(float)
    tr = ((rng.random((n, 3)) < 0.1) & (t == 0)).astype(float)
    full, _ = gae.value_targets(
        jnp.asarray(v), jnp.asarray(nv), jnp.asarray(r), jnp.asarray(t), jnp.asarray(tr), 0.95, 0.9
    )
    for col in range(3):
        one, _ = gae.value_targets(
            jnp.asarray(v[:, col]),
            jnp.asarray(nv[:, col]),
            jnp.asarray(r[:, col]),
            jnp.asarray(t[:, col]),
            jnp.asarray(tr[:, col]),
            0.95,
            0.9,
        )
        np.testing.assert_allclose(np.asarray(full[:, col]), np.asarray(one), rtol=1e-5)


def test_gae_does_not_carry_across_a_cut_or_an_end_and_equals_the_chunks_one_by_one():
    rng = np.random.default_rng(2)
    chunks = []
    for n, term in ((7, False), (5, True), (9, False), (4, True)):
        v, nv, r = rng.normal(size=(3, n))
        t_, tr = np.zeros(n), np.zeros(n)
        (t_ if term else tr)[-1] = 1.0
        chunks.append((v, nv, r, t_, tr))
    cat = [jnp.asarray(np.concatenate([c[i] for c in chunks])) for i in range(5)]
    whole, _ = gae.value_targets(*cat, 0.96, 0.91)
    parts = [gae.value_targets(*[jnp.asarray(x) for x in c], 0.96, 0.91)[0] for c in chunks]
    np.testing.assert_allclose(
        np.asarray(whole), np.concatenate([np.asarray(p) for p in parts]), rtol=1e-5
    )


def test_advantages_are_standardised_as_rllib_does():
    rng = np.random.default_rng(1)
    a = rng.normal(3.0, 2.0, 500)
    got = np.asarray(gae.standardize(jnp.asarray(a)))
    np.testing.assert_allclose(got, (a - a.mean()) / max(1e-4, a.std()), rtol=1e-4, atol=1e-5)
    flat = np.full(10, 2.5)  # no spread: the floor, not a division by zero
    assert np.allclose(np.asarray(gae.standardize(jnp.asarray(flat))), 0.0)
    tiny = rng.normal(0.0, 1e-5, 200)  # a spread below the floor is divided by the floor
    np.testing.assert_allclose(
        np.asarray(gae.standardize(jnp.asarray(tiny))),
        (tiny - tiny.mean()) / 1e-4,
        rtol=1e-3,
        atol=1e-5,
    )
    m = rng.random(500) < 0.7
    np.testing.assert_allclose(
        np.asarray(gae.standardize(jnp.asarray(a), jnp.asarray(m))),
        (a - a[m].mean()) / max(1e-4, a[m].std()), rtol=1e-4, atol=1e-5,
    )  # fmt: skip


SCHEDULE_STEPS = (0, 1, 400, 800, 1599, 1600, 5000)
KL_LOSSES = (0.0, 0.004, 0.006, 0.015, 0.0201, 0.5)


def test_the_entropy_schedule_and_the_kl_coefficient_follow_rllib():
    stored = load(CASES)["schedules"]
    cfg = _cfg(entropy_coeff=0.01, entropy_coeff_final=0.001)
    cfg = cfg._replace(entropy_decay_steps=1600)
    for step, want in zip(SCHEDULE_STEPS, stored["entropy"], strict=True):  # RLlib's Scheduler
        assert abs(float(ppo.entropy_coeff_at(cfg, step)) - want) < 1e-8, step
    const = _cfg(entropy_coeff=0.02, entropy_coeff_final=0.02)
    assert float(ppo.entropy_coeff_at(const, 10**6)) == pytest.approx(0.02)
    for kl, want in zip(KL_LOSSES, stored["kl_coeff"], strict=True):  # from a coefficient of 0.2
        assert abs(float(ppo.adapt_kl_coeff(_cfg(), 0.2, kl)) - want) < 1e-7, kl


RLLIB_KEYS = (
    "clip_param",
    "vf_clip_param",
    "vf_loss_coeff",
    "use_kl_loss",
    "kl_coeff",
    "kl_target",
)
TRAIN_KEYS = ("gamma", "lambda_", "lr", "num_epochs", "entropy_coeff", "entropy_coeff_final")


def test_the_constants_are_rllibs_defaults_and_the_rest_are_gym_cdas_train_config():
    stored = load(CASES)["constants"]
    rl, gym = stored["rllib"], stored["train_config"]
    c = config_loader.constants("jax_ppo")
    for k in RLLIB_KEYS:
        assert c[k] == rl[k], k
    assert rl["grad_clip"] is None and c["grad_clip"] == 0.5  # the one that differs (#594)
    cfg = ppo.from_config(gym["train_batch_size"])
    assert gym["minibatch_size"] is None and cfg.minibatch_size == rl["minibatch_size"] == 128
    for k in TRAIN_KEYS:
        assert getattr(cfg, k) == gym[k], k
    assert cfg.entropy_decay_steps == gym["train_batch_size"] * gym["entropy_decay_iters"]
    for step, want in zip(constant_schedule_steps(cfg, gym), stored["schedule"], strict=True):
        assert abs(float(ppo.entropy_coeff_at(cfg, step)) - want) < 1e-7
    with pytest.raises(ValueError, match="unknown PPO settings"):
        ppo.from_config(256, nonsense=1)
    assert ad.kl is not None


def constant_schedule_steps(cfg, gym):
    """The steps at which the default entropy schedule is compared with RLlib's."""
    return (0, gym["train_batch_size"] * 3, cfg.entropy_decay_steps, cfg.entropy_decay_steps * 4)
