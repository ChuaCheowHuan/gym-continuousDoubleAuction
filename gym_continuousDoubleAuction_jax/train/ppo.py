"""PPO: the counterpart of RLlib's `PPOTorchLearner` loss as gym-CDA trains with it.

The loss of one minibatch is the mean of: minus the clipped surrogate `min(A r, A clip(r, 1 -/+ clip))`
(`r` the probability ratio of the action under the current and the behaviour policy, `A` the
standardised advantage), plus `vf_loss_coeff` times the squared value error clipped at
`vf_clip_param`, minus `entropy_coeff` times the entropy; plus `kl_coeff` times the mean KL from the
behaviour policy to the current. The entropy coefficient follows a schedule in environment steps
(`ppo.entropy_coeff` to `entropy_coeff_final` over `entropy_decay_iters` iterations of
`train_batch_size` steps), and `kl_coeff` adapts after each update toward `kl_target`. The optimizer
is Adam as torch's, with the betas and weight decay of the `optimizer` group.

The settings RLlib's `PPOConfig` supplies and gym-CDA leaves alone are `tunable_constants.json` ->
`jax_ppo`; the rest are read from `train_config.json` as gym-CDA reads them.
"""

from typing import Any, Callable, Dict, NamedTuple, Optional

import jax
import jax.numpy as jnp
import optax

from .. import config_loader
from .model import action_dist as ad
from .model import model_handler as mh


class PPOConfig(NamedTuple):
    gamma: float
    lambda_: float
    lr: float
    num_epochs: int
    minibatch_size: Optional[int]
    entropy_coeff: float
    entropy_coeff_final: float
    entropy_decay_steps: int
    clip_param: float
    vf_clip_param: float
    vf_loss_coeff: float
    use_kl_loss: bool
    kl_coeff: float
    kl_target: float
    adv_std_floor: float
    adam_betas: tuple
    adam_weight_decay: float
    adam_eps: float
    grad_clip: Optional[float]


def from_config(train_batch_size: int, **override) -> PPOConfig:
    """The settings from `config/`. `train_batch_size` is the environment steps of one iteration
    (gym-CDA's `expected_episode_length x num_episodes_per_iter`), which the entropy schedule counts
    in."""
    ppo = config_loader.group("train_config.json", "ppo")
    opt = config_loader.group("train_config.json", "optimizer")
    const = config_loader.constants("jax_ppo")
    values: Dict[str, Any] = dict(
        gamma=float(ppo["gamma"]),
        lambda_=float(ppo["lambda_"]),
        lr=float(ppo["lr"]),
        num_epochs=int(ppo["num_epochs"]),
        minibatch_size=int(
            const["minibatch_size"] if ppo["minibatch_size"] is None else ppo["minibatch_size"]
        ),
        entropy_coeff=float(ppo["entropy_coeff"]),
        entropy_coeff_final=float(ppo["entropy_coeff_final"]),
        entropy_decay_steps=int(train_batch_size) * int(ppo["entropy_decay_iters"]),
        clip_param=float(const["clip_param"]),
        vf_clip_param=float(const["vf_clip_param"]),
        vf_loss_coeff=float(const["vf_loss_coeff"]),
        use_kl_loss=bool(const["use_kl_loss"]),
        kl_coeff=float(const["kl_coeff"]),
        kl_target=float(const["kl_target"]),
        adv_std_floor=float(const["adv_std_floor"]),
        adam_betas=tuple(opt["adam_betas"]) if opt.get("adam_betas") else (0.9, 0.999),
        adam_weight_decay=float(opt.get("adam_weight_decay") or 0.0),
        adam_eps=float(const["adam_eps"]),
        grad_clip=None if const["grad_clip"] is None else float(const["grad_clip"]),
    )
    unknown = set(override) - set(values)
    if unknown:
        raise ValueError(f"unknown PPO settings {sorted(unknown)}")
    values.update(override)
    return PPOConfig(**values)


class Batch(NamedTuple):
    """One minibatch of one module's experience (leading axis: samples)."""

    obs: jax.Array
    actions: dict
    logp: jax.Array  # log-probability under the behaviour policy
    logits: jax.Array  # the behaviour policy's (masked) action logits
    advantages: jax.Array  # standardised
    value_targets: jax.Array
    mask: Optional[jax.Array] = None  # valid samples; None: all


def entropy_coeff_at(cfg: PPOConfig, env_steps):
    """The entropy coefficient after `env_steps` steps: linear from the start to the final value
    over `entropy_decay_steps`, then held (a constant when the two agree)."""
    if cfg.entropy_coeff == cfg.entropy_coeff_final:
        return jnp.asarray(cfg.entropy_coeff, jnp.float32)
    frac = jnp.clip(jnp.asarray(env_steps, jnp.float32) / cfg.entropy_decay_steps, 0.0, 1.0)
    return cfg.entropy_coeff + frac * (cfg.entropy_coeff_final - cfg.entropy_coeff)


def adapt_kl_coeff(cfg: PPOConfig, kl_coeff, mean_kl):
    """The KL coefficient after an update: x1.5 above twice the target, x0.5 below half of it."""
    return jnp.where(
        mean_kl > 2.0 * cfg.kl_target,
        kl_coeff * 1.5,
        jnp.where(mean_kl < 0.5 * cfg.kl_target, kl_coeff * 0.5, kl_coeff),
    )


def loss(cfg: PPOConfig, mcfg: mh.ModelConfig, params, batch: Batch, kl_coeff, entropy_coeff):
    """The PPO loss of a minibatch and its metrics (RLlib's `compute_loss_for_module`)."""
    logits, value = mh.forward(mcfg, params, batch.obs)
    ratio = jnp.exp(ad.logp(logits, batch.actions, mcfg.heads) - batch.logp)
    entropy = ad.entropy(logits, mcfg.heads)
    adv = batch.advantages
    surrogate = jnp.minimum(
        adv * ratio, adv * jnp.clip(ratio, 1.0 - cfg.clip_param, 1.0 + cfg.clip_param)
    )
    vf = jnp.square(value - batch.value_targets)
    vf_clipped = jnp.clip(vf, 0.0, cfg.vf_clip_param)
    mean: Callable[[jax.Array], jax.Array]
    if batch.mask is None:
        mean = jnp.mean
    else:
        m = batch.mask.astype(logits.dtype)

        def mean(x):
            return jnp.sum(x * m) / jnp.maximum(m.sum(), 1.0)

    total = mean(-surrogate + cfg.vf_loss_coeff * vf_clipped - entropy_coeff * entropy)
    mean_kl = jnp.asarray(0.0, logits.dtype)
    if cfg.use_kl_loss:
        mean_kl = mean(ad.kl(batch.logits, logits, mcfg.heads))
        total = total + kl_coeff * mean_kl
    var_t = jnp.var(batch.value_targets)
    metrics = {
        "total_loss": total,
        "policy_loss": -mean(surrogate),
        "vf_loss": mean(vf_clipped),
        "vf_loss_unclipped": mean(vf),
        "entropy": mean(entropy),
        "mean_kl": mean_kl,
        "vf_explained_var": 1.0 - jnp.var(batch.value_targets - value) / jnp.maximum(var_t, 1e-12),
    }
    return total, metrics


def optimizer(cfg: PPOConfig) -> optax.GradientTransformation:
    """Adam as `torch.optim.Adam` runs it: weight decay added to the gradient, the betas, `eps`
    outside the root; optionally clipped by global norm first. The clip keeps no state and is left out
    of the optimizer's, so a checkpoint restores whether or not either run clips."""
    parts = []
    if cfg.adam_weight_decay:
        parts.append(optax.add_decayed_weights(cfg.adam_weight_decay))
    parts += [
        optax.scale_by_adam(b1=cfg.adam_betas[0], b2=cfg.adam_betas[1], eps=cfg.adam_eps),
        optax.scale(-cfg.lr),
    ]
    adam = optax.chain(*parts)
    if cfg.grad_clip is None:
        return adam
    clip = optax.clip_by_global_norm(cfg.grad_clip)

    def update(grads, state, params=None):
        clipped, _ = clip.update(grads, optax.EmptyState(), params)
        return adam.update(clipped, state, params)

    return optax.GradientTransformation(adam.init, update)


def train_step(cfg, mcfg, tx, params, opt_state, batch: Batch, kl_coeff, entropy_coeff):
    """One minibatch step: gradient of the loss, the optimizer's update. Returns
    (params, opt_state, metrics)."""
    (_, metrics), grads = jax.value_and_grad(
        lambda p: loss(cfg, mcfg, p, batch, kl_coeff, entropy_coeff), has_aux=True
    )(params)
    updates, opt_state = tx.update(grads, opt_state, params)
    return optax.apply_updates(params, updates), opt_state, metrics
