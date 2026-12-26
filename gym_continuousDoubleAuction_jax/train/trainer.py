"""One training iteration: collect, then update every trainable module (the counterpart of one
`Algorithm.train()` of gym-CDA's run, minus the league bookkeeping of Phase 5d).

The trainable modules sit in the seats `trained_seats` (seat `i` is module `i`); the parameter
stack the rollout plays is the trainable modules' parameters followed by the frozen ones the
seating names. An iteration is `train_batch_size` environment steps across `num_envs`
environments.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from .. import config_loader
from ..envs.exchg import exchg_helper as xh
from . import ppo, rollout, update
from .model import model_handler as mh


class TrainState(NamedTuple):
    modules: tuple  # update.ModuleState, one per trainable module
    frozen: object  # a stack of frozen parameter sets (leading axis), or None
    states: xh.EnvState  # the batch of environment states
    obs: jax.Array
    seating: rollout.Seating
    env_steps: jax.Array  # environment steps sampled so far
    key: jax.Array


def num_envs() -> int:
    return int(config_loader.constant("jax_train", "num_envs"))


def stagger_start() -> bool:
    """Whether the run driver staggers its environments' clocks (`jax_train.stagger_start`)."""
    return bool(config_loader.constant("jax_train", "stagger_start"))


def stagger(state: TrainState) -> TrainState:
    """Set each environment's step clock to a random point of `[0, its horizon)` (issue #503), so
    that environments reset together stop ending their episodes on the same iteration. Only the
    clocks move: the books, accounts and observations are the fresh episode's, nothing is played or
    valued, and the first episode of each environment ends early. The key is advanced."""
    key, k = jax.random.split(state.key)
    horizon = state.states.horizon
    t = jax.random.randint(k, horizon.shape, 0, horizon).astype(state.states.t_step.dtype)
    return state._replace(states=state.states._replace(t_step=t), key=key)


def rollout_length(train_batch_size: int, n_envs: int) -> int:
    """Steps each environment runs in an iteration."""
    return -(-int(train_batch_size) // int(n_envs))


def stack_params(modules, frozen):
    """The parameter stack the rollout plays: the trainable modules, then the frozen ones."""
    trained = [m.params for m in modules]
    stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *trained)
    if frozen is not None:
        stack = jax.tree_util.tree_map(lambda a, b: jnp.concatenate([a, b]), stack, frozen)
    return stack


def init(env, mcfg, cfg: ppo.PPOConfig, tx, key, n_trained, frozen=None, seating=None, n_envs=None):
    """A fresh run: `n_trained` freshly initialised modules in seats `0..n_trained-1`, the other
    seats random unless `seating` says otherwise."""
    n_envs = n_envs or num_envs()
    k_init, k_env, k_run = jax.random.split(key, 3)
    modules = tuple(
        update.init_module(cfg, tx, mh.init(mcfg, k)) for k in jax.random.split(k_init, n_trained)
    )
    states, obs, _ = env.reset_batch(jax.random.split(k_env, n_envs))
    if seating is None:
        row = [i if i < n_trained else rollout.RANDOM for i in range(env.cfg.n_agents)]
        seating = rollout.constant_seating(n_envs, row)
    return TrainState(modules, frozen, states, obs, seating, jnp.asarray(0, jnp.int32), k_run)


def iteration(
    env,
    mcfg,
    cfg: ppo.PPOConfig,
    tx,
    state: TrainState,
    n_steps: int,
    reseat=None,
    return_traj=False,
):
    """Collect `n_steps` per environment, then update every trainable module. Returns
    (TrainState, metrics: a list of dicts, one per module, and the trajectory's mean reward per
    trained seat). With `return_traj`, the trajectory is returned as a third value (the run driver
    reads the episode statistics and the NAV audit from it)."""
    key, k_roll, k_upd = jax.random.split(state.key, 3)
    stack = stack_params(state.modules, state.frozen)
    states, obs, seating, traj = rollout.collect(
        env, mcfg, stack, state.states, state.obs, state.seating, k_roll, n_steps, reseat
    )
    n_envs = obs.shape[0]
    env_steps = state.env_steps + n_envs * n_steps
    new_modules, metrics = [], []
    for i, module in enumerate(state.modules):
        batch = update.prepare(cfg, traj, i)
        new, m = update.update_module(
            cfg, mcfg, tx, module, batch, jax.random.fold_in(k_upd, i), env_steps
        )
        m = dict(m, mean_reward=_mean_reward(traj, i), samples=traj.reported[:, :, i].sum())
        new_modules.append(new)
        metrics.append(m)
    new_state = TrainState(tuple(new_modules), state.frozen, states, obs, seating, env_steps, key)
    return (new_state, metrics, traj) if return_traj else (new_state, metrics)


def _mean_reward(traj, seat):
    r, m = traj.reward[:, :, seat], traj.reported[:, :, seat]
    return jnp.sum(jnp.where(m, r, 0.0)) / jnp.maximum(m.sum(), 1)
