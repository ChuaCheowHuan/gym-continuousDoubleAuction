"""From a trajectory to updated parameters: the counterpart of RLlib's learner pipeline as gym-CDA
runs it (the GAE connector, the minibatch iterator, `Learner.update`, the PPO learner's
after-update hooks).

For each trainable module (a fixed seat): the value targets and advantages of its seat's
transitions (`gae`), the advantages standardised over its reported transitions, then
`num_epochs` passes of `minibatch_size` samples each as RLlib's `MiniBatchCyclicIterator` cuts them:
a stream of equal minibatches that cycles through the batch, the first pass in order and a fresh
shuffle at every wrap, ending when every sample has been covered `num_epochs` times. After the
last minibatch the KL coefficient adapts to its KL, and the entropy coefficient follows the
environment steps sampled so far (RLlib applies the value of the previous update to the next, so
`ModuleState.entropy_coeff` is carried).
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp
import optax

from . import gae, ppo
from .model import model_handler as mh


class ModuleState(NamedTuple):
    params: dict
    opt_state: optax.OptState
    kl_coeff: jax.Array
    entropy_coeff: jax.Array  # the coefficient the next update uses


def init_module(cfg: ppo.PPOConfig, tx, params) -> ModuleState:
    return ModuleState(
        params, tx.init(params), jnp.asarray(cfg.kl_coeff, jnp.float32),
        ppo.entropy_coeff_at(cfg, 0),
    )  # fmt: skip


def prepare(cfg: ppo.PPOConfig, traj, seat: int) -> ppo.Batch:
    """The PPO batch of one seat: value targets and standardised advantages over its reported
    transitions, flattened over time and environments (`[T x envs]` samples, `mask` marking the
    reported ones)."""
    sl = lambda x: x[:, :, seat]  # noqa: E731
    targets, adv = gae.value_targets(
        sl(traj.value), sl(traj.next_value), sl(traj.reward), sl(traj.terminated),
        sl(traj.truncated), cfg.gamma, cfg.lambda_,
    )  # fmt: skip
    mask = sl(traj.reported)
    adv = gae.standardize(adv, mask, cfg.adv_std_floor)
    flat = lambda x: x.reshape((-1,) + x.shape[2:])  # noqa: E731
    return ppo.Batch(
        flat(traj.obs[:, :, seat]),
        {k: flat(v[:, :, seat]) for k, v in traj.actions.items()},
        flat(sl(traj.logp)), flat(traj.logits[:, :, seat]), flat(adv), flat(targets), flat(mask),
    )  # fmt: skip


def n_minibatches(n_valid, minibatch_size, num_epochs):
    """How many minibatches cover every one of `n_valid` samples `num_epochs` times."""
    return -(-(num_epochs * n_valid) // minibatch_size)


def epoch_orders(key, mask, num_epochs):
    """int [num_epochs + 2, samples]: the order in which each epoch visits the samples (`mask` marks
    the valid ones). Epoch 0 takes them as they come (RLlib shuffles only at a wrap) and every later
    epoch has its own permutation. The valid samples are first in every order, so padding is never
    drawn. The two extra epochs are for a minibatch that starts in the last epoch and runs past it."""
    size = mask.shape[0]
    ids = jnp.arange(size)

    def order(e):
        noise = jax.random.uniform(jax.random.fold_in(key, e), (size,))
        score = jnp.where(mask, jnp.where(e == 0, ids.astype(noise.dtype), noise), jnp.inf)
        return jnp.argsort(score, stable=True)

    return jnp.stack([order(e) for e in range(num_epochs + 2)])


def minibatch_indices(orders, n_valid, j, minibatch_size):
    """The sample indices of minibatch `j` of the cyclic stream over the `n_valid` valid samples.

    Position `p = j x m + i` of the stream is the `p mod n`-th sample of epoch `p div n`'s order
    (`epoch_orders`, built once an update: a sort of the whole batch is too dear to repeat for every
    minibatch)."""
    n = jnp.maximum(n_valid, 1)
    pos = j * minibatch_size + jnp.arange(minibatch_size)
    epoch, within = pos // n, pos % n
    # a minibatch spans at most two epochs while a module has at least `m / 2` valid samples; with
    # fewer, a position past the third epoch reads the third's order
    return orders[jnp.minimum(epoch, epoch[0] + 2), within]


def update_module(
    cfg: ppo.PPOConfig,
    mcfg: mh.ModelConfig,
    tx,
    state: ModuleState,
    batch: ppo.Batch,
    key,
    env_steps,
):
    """`num_epochs` of minibatch steps on `batch`, then the KL and entropy coefficients' hooks.
    `env_steps` is the environment steps sampled so far, for the entropy schedule. Returns
    (ModuleState, metrics of the last minibatch)."""
    size = batch.obs.shape[0]
    m = cfg.minibatch_size or size
    mask = batch.mask
    assert mask is not None  # the rollout always marks which samples are real
    n_valid = mask.sum().astype(jnp.int32)
    total = n_minibatches(n_valid, m, cfg.num_epochs)
    max_total = -(-(cfg.num_epochs * size) // m)
    orders = epoch_orders(key, mask, cfg.num_epochs)

    def pick(x, idx):
        return x[idx]

    def body(carry, j):
        params, opt_state, last = carry
        idx = minibatch_indices(orders, n_valid, j, m)
        mb = ppo.Batch(
            *[
                jax.tree_util.tree_map(lambda x: pick(x, idx), f) if f is not None else None
                for f in batch
            ]
        )
        mb = mb._replace(mask=jnp.ones(m, bool))
        new_params, new_opt, metrics = ppo.train_step(
            cfg, mcfg, tx, params, opt_state, mb, state.kl_coeff, state.entropy_coeff
        )
        live = j < total
        params = jax.tree_util.tree_map(lambda a, b: jnp.where(live, a, b), new_params, params)
        opt_state = jax.tree_util.tree_map(lambda a, b: jnp.where(live, a, b), new_opt, opt_state)
        last = jax.tree_util.tree_map(lambda a, b: jnp.where(live, a, b), metrics, last)
        return (params, opt_state, last), None

    zero = {
        k: jnp.zeros(())
        for k in (
            "total_loss",
            "policy_loss",
            "vf_loss",
            "vf_loss_unclipped",
            "entropy",
            "mean_kl",
            "vf_explained_var",
        )
    }
    (params, opt_state, metrics), _ = jax.lax.scan(
        body, (state.params, state.opt_state, zero), jnp.arange(max_total)
    )
    kl = metrics["mean_kl"] if cfg.use_kl_loss else jnp.asarray(0.0)
    kl_coeff = ppo.adapt_kl_coeff(cfg, state.kl_coeff, kl) if cfg.use_kl_loss else state.kl_coeff
    new = ModuleState(params, opt_state, kl_coeff, ppo.entropy_coeff_at(cfg, env_steps))
    return new, metrics
