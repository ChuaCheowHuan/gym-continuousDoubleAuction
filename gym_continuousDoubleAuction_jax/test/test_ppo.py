"""The JAX PPO against RLlib's learner as gym-CDA trains with it (Phase 5b).

A real `CDAPPOTorchLearner` is built for the env's spaces and its `compute_loss_for_module` is the
oracle: on real observations with real masks, behaviour logits that differ from the current ones
(so the ratio and the KL are not trivial), random advantages and value targets, the loss, its
gradient and an Adam step must equal torch's. GAE equals RLlib's `compute_value_targets` on
episodes that terminate and that are cut off; the entropy schedule and the KL coefficient follow
RLlib's `Scheduler` and `_update_module_kl_coeff`; the `jax_ppo` constants equal RLlib's defaults
and the rest are what gym-CDA's `TrainConfig` says.
"""

import copy

import numpy as np
import pytest
import torch

import jax
import jax.numpy as jnp

from ray.rllib.algorithms.ppo import PPOConfig as RLlibPPOConfig
from ray.rllib.core.columns import Columns
from ray.rllib.evaluation.postprocessing import Postprocessing
from ray.rllib.utils.postprocessing.value_predictions import compute_value_targets
from ray.rllib.utils.schedules.scheduler import Scheduler

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction.train.config import TrainConfig
from gym_continuousDoubleAuction.train.model import model_handler as gym_mh
from gym_continuousDoubleAuction.train.model.moe_learner import CDAPPOTorchLearner
from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.train import gae, ppo
from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

MODULE = "default_policy"
TOL = dict(rtol=2e-4, atol=2e-5)


@pytest.fixture(scope="module")
def world():
    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000})
    obs_sp, act_sp = env.observation_spaces["agent_0"], env.action_spaces["agent_0"]
    torch.manual_seed(0)  # the module's weights, so a tolerance is never met on a lucky draw
    spec = gym_mh.build_trainable_module_spec(obs_sp, act_sp)
    rl_cfg = (
        RLlibPPOConfig()
        .framework("torch")
        .environment(observation_space=obs_sp, action_space=act_sp)
        .rl_module(rl_module_spec=spec)
        .training(
            gamma=0.99, lambda_=0.95, entropy_coeff=0.01, lr=5e-5, train_batch_size_per_learner=64,
            learner_class=CDAPPOTorchLearner,
        )
        .learners(num_learners=0)
    )  # fmt: skip
    learner = rl_cfg.build_learner(spaces={"__all__": (obs_sp, act_sp), MODULE: (obs_sp, act_sp)})
    obs, _ = env.reset(seed=0)
    for i, sp in enumerate(env.action_spaces.values()):
        sp.seed(i)
    rows = list(obs.values())
    for _ in range(40):
        obs, *_ = env.step({a: env.action_spaces[a].sample() for a in env.agents})
        rows += list(obs.values())
    return env, learner, rl_cfg, np.stack(rows).astype(np.float32)


def _batch(learner, observations, seed=0):
    """A torch batch and the same as a JAX `Batch`: behaviour logits are the current ones plus
    noise on the live categories, the actions are drawn from the behaviour policy."""
    module = learner.module[MODULE].unwrapped()
    rng = np.random.default_rng(seed)
    o = torch.tensor(observations)
    with torch.no_grad():
        cur = module.forward_train({Columns.OBS: o})[Columns.ACTION_DIST_INPUTS]
        noise = torch.tensor(rng.normal(0, 0.15, cur.shape).astype(np.float32))
        old = cur + noise * (cur > -1e8)
        dist = module.get_train_action_dist_cls().from_logits(old)
        torch.manual_seed(seed)
        actions = dist.sample()
        old_logp = dist.logp(actions)
    n = len(observations)
    adv = rng.normal(size=n).astype(np.float32)
    targets = rng.normal(0, 3, size=n).astype(np.float32)
    targets[::7] += 40.0  # some value errors past the clip
    batch = {
        Columns.OBS: o,
        Columns.ACTIONS: actions,
        Columns.ACTION_LOGP: old_logp,
        Columns.ACTION_DIST_INPUTS: old,
        Postprocessing.ADVANTAGES: torch.tensor(adv),
        Postprocessing.VALUE_TARGETS: torch.tensor(targets),
    }
    acts = {
        k: jnp.asarray(v.numpy())
        .reshape(n, -1)[:, 0]
        .astype(jnp.int32 if k != "size" else jnp.float32)
        for k, v in actions.items()
    }
    jbatch = ppo.Batch(
        jnp.asarray(observations), acts, jnp.asarray(old_logp.numpy()), jnp.asarray(old.numpy()),
        jnp.asarray(adv), jnp.asarray(targets),
    )  # fmt: skip
    return batch, jbatch


def _cfg(**over):
    return ppo.from_config(256, **{"gamma": 0.99, "lambda_": 0.95, "lr": 5e-5, **over})


def _grad_tree(mcfg, module):
    """The gradients of `module` laid out as the JAX parameters are (a copy's weights are set to
    the gradients, and `from_torch` reads them)."""
    grads = {
        n: (p.grad.clone() if p.grad is not None else torch.zeros_like(p))
        for n, p in module.named_parameters()
    }
    twin = copy.deepcopy(module)
    for n, p in twin.named_parameters():
        p.data = grads[n]
    return mh.from_torch(mcfg, twin)


def test_the_loss_its_metrics_and_its_gradient_equal_rllibs(world):
    env, learner, rl_cfg, observations = world
    module = learner.module[MODULE].unwrapped()
    mcfg = mh.model_config(observations.shape[1], size_dist="gaussian")  # RLlib's head
    params = mh.from_torch(mcfg, module)
    cfg = _cfg(entropy_coeff=0.01, entropy_coeff_final=0.01)
    tb, jb = _batch(learner, observations)
    fwd = module.forward_train(tb)
    loss_t = learner.compute_loss_for_module(
        module_id=MODULE, config=rl_cfg.get_config_for_module(MODULE), batch=tb, fwd_out=fwd
    )
    module.zero_grad()
    loss_t.backward()
    kl_coeff = float(learner.curr_kl_coeffs_per_module[MODULE])
    ent = float(learner.entropy_coeff_schedulers_per_module[MODULE].get_current_value())
    (loss_j, metrics), grads = jax.value_and_grad(
        lambda p: ppo.loss(cfg, mcfg, p, jb, kl_coeff, ent), has_aux=True
    )(params)
    assert abs(float(loss_j) - float(loss_t)) < 1e-4 * max(1.0, abs(float(loss_t))), (
        loss_j,
        loss_t,
    )
    assert float(metrics["mean_kl"]) > 1e-4 and float(metrics["vf_loss_unclipped"]) > float(
        metrics["vf_loss"]
    )
    want = _grad_tree(mcfg, module)
    for a, b in zip(jax.tree_util.tree_leaves(grads), jax.tree_util.tree_leaves(want)):
        np.testing.assert_allclose(np.asarray(a), np.asarray(b), rtol=2e-3, atol=2e-5)


def test_without_the_kl_term_and_with_a_mask_the_loss_is_the_mean_over_valid_samples(world):
    env, learner, rl_cfg, observations = world
    module = learner.module[MODULE].unwrapped()
    mcfg = mh.model_config(observations.shape[1], size_dist="gaussian")  # RLlib's head
    params = mh.from_torch(mcfg, module)
    cfg = _cfg(entropy_coeff=0.0, entropy_coeff_final=0.0)
    _, jb = _batch(learner, observations, seed=3)
    keep = np.arange(len(observations)) % 3 != 0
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


def test_an_adam_step_and_a_training_loop_equal_torchs(world):
    env, learner, rl_cfg, observations = world
    base = learner.module[MODULE].unwrapped()
    module = copy.deepcopy(base)
    mcfg = mh.model_config(observations.shape[1], size_dist="gaussian")  # RLlib's head
    cfg = _cfg(
        entropy_coeff=0.01,
        entropy_coeff_final=0.01,
        adam_betas=(0.9, 0.99),
        adam_weight_decay=0.01,
        lr=1e-3,
    )
    opt = torch.optim.Adam(module.parameters(), lr=1e-3, betas=(0.9, 0.99), weight_decay=0.01)
    tx = ppo.optimizer(cfg)
    params = mh.from_torch(mcfg, module)
    state = tx.init(params)
    tb, jb = _batch(learner, observations, seed=5)
    kl_coeff = float(learner.curr_kl_coeffs_per_module[MODULE])
    step = jax.jit(lambda p, s: ppo.train_step(cfg, mcfg, tx, p, s, jb, kl_coeff, 0.01))
    for _ in range(6):
        opt.zero_grad()
        module_loss = _torch_loss(learner, rl_cfg, module, tb, kl_coeff, 0.01)
        module_loss.backward()
        opt.step()
        params, state, _ = step(params, state)
    want = mh.from_torch(mcfg, module)
    for a, b in zip(jax.tree_util.tree_leaves(params), jax.tree_util.tree_leaves(want)):
        np.testing.assert_allclose(np.asarray(a), np.asarray(b), rtol=2e-3, atol=2e-5)


def _torch_loss(learner, rl_cfg, module, batch, kl_coeff, entropy_coeff):
    """RLlib's loss for `module`, a copy of the learner's: swap it in for the call."""
    original = learner.module[MODULE]
    try:
        learner.module._rl_modules[MODULE] = module
        learner.curr_kl_coeffs_per_module[MODULE].data = torch.tensor(kl_coeff)
        return learner.compute_loss_for_module(
            module_id=MODULE, config=rl_cfg.get_config_for_module(MODULE), batch=batch,
            fwd_out=module.forward_train(batch),
        )  # fmt: skip
    finally:
        learner.module._rl_modules[MODULE] = original


def test_gae_equals_rllibs_value_targets_on_terminated_and_truncated_episodes():
    rng = np.random.default_rng(0)
    gamma, lam = 0.97, 0.9
    for trial in range(40):
        n = int(rng.integers(1, 30))
        values = rng.normal(size=n + 1).astype(np.float64)  # the last is the bootstrap value
        rewards = rng.normal(size=n)
        terminated = bool(trial % 2)
        term = np.zeros(n + 1)
        trunc = np.zeros(n + 1)
        if terminated:
            term[n - 1] = 1.0
        else:
            trunc[n - 1] = 1.0
        r_full = np.append(rewards, 0.0)
        want = compute_value_targets(
            values=values[: n + 1] if not terminated else values[: n + 1],
            rewards=r_full, terminateds=term, truncateds=trunc, gamma=gamma, lambda_=lam,
        )[:n]  # fmt: skip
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


def test_the_entropy_schedule_and_the_kl_coefficient_follow_rllib(world):
    env, learner, rl_cfg, observations = world
    cfg = _cfg(entropy_coeff=0.01, entropy_coeff_final=0.001)
    cfg = cfg._replace(entropy_decay_steps=1600)
    sched = Scheduler([[0, 0.01], [1600, 0.001]], framework="torch")
    for step in (0, 1, 400, 800, 1599, 1600, 5000):
        want = sched.update(timestep=step)
        assert abs(float(ppo.entropy_coeff_at(cfg, step)) - float(want)) < 1e-8, step
    const = _cfg(entropy_coeff=0.02, entropy_coeff_final=0.02)
    assert float(ppo.entropy_coeff_at(const, 10**6)) == pytest.approx(0.02)
    rl = rl_cfg.get_config_for_module(MODULE)
    for kl in (0.0, 0.004, 0.006, 0.015, 0.0201, 0.5):
        learner.curr_kl_coeffs_per_module[MODULE].data = torch.tensor(0.2)
        learner._update_module_kl_coeff(module_id=MODULE, config=rl, kl_loss=kl)
        want = float(learner.curr_kl_coeffs_per_module[MODULE])
        assert abs(float(ppo.adapt_kl_coeff(_cfg(), 0.2, kl)) - want) < 1e-7, kl


def test_the_constants_are_rllibs_defaults_and_the_rest_are_gym_cdas_train_config():
    rl = RLlibPPOConfig()
    c = config_loader.constants("jax_ppo")
    for k in (
        "clip_param",
        "vf_clip_param",
        "vf_loss_coeff",
        "use_kl_loss",
        "kl_coeff",
        "kl_target",
    ):
        assert c[k] == getattr(rl, k), k
    assert rl.grad_clip is None and c["grad_clip"] is None
    gym = TrainConfig()
    cfg = ppo.from_config(gym.train_batch_size)
    assert gym.minibatch_size is None and cfg.minibatch_size == rl.minibatch_size == 128
    for k in (
        "gamma",
        "lambda_",
        "lr",
        "num_epochs",
        "entropy_coeff",
        "entropy_coeff_final",
    ):
        assert getattr(cfg, k) == getattr(gym, k), k
    assert cfg.entropy_decay_steps == gym.train_batch_size * gym.entropy_decay_iters
    sched = Scheduler(gym.entropy_setting, framework="torch")
    for step in (0, gym.train_batch_size * 3, cfg.entropy_decay_steps, cfg.entropy_decay_steps * 4):
        assert (
            abs(float(ppo.entropy_coeff_at(cfg, step)) - float(sched.update(timestep=step))) < 1e-7
        )
    with pytest.raises(ValueError, match="unknown PPO settings"):
        ppo.from_config(256, nonsense=1)
    assert ad.kl is not None
