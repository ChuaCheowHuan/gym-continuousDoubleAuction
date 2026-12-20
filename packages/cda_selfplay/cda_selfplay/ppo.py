"""The core PPO loop (L0.1) on the core market, in pure JAX.

One shared network drives every *controlled* learning seat: separate policy and
value MLPs, three categorical heads (target, bid offset, ask offset). Seats that
are not controlled act uniformly at random, which is how a single seat is trained
against a fixed background (the K1 check). Seats sitting out an episode, and seats
not controlled, contribute nothing to the loss.

Settings come from `config/ppo.json`. The whole iteration (rollout, GAE, update)
is `jit`-ed; `make` returns plain functions so callers own the loop and its logging.
"""

from __future__ import annotations

from typing import Callable, NamedTuple, Tuple

import jax
import jax.numpy as jnp
import numpy as np
import optax

from . import market as mk
from .config import MarketConfig, PPOConfig


def _dense(key, n_in, n_out, scale):
    return {
        "w": jax.nn.initializers.orthogonal(scale)(key, (n_in, n_out)),
        "b": jnp.zeros((n_out,)),
    }


def init_params(cfg: MarketConfig, pcfg: PPOConfig, key):
    d = mk.obs_dim(cfg)
    h = pcfg.hidden
    n_out = sum(mk.action_dims(cfg))
    if cfg.paired_offset:
        n_out += 1
    if cfg.relative_window:
        n_out += cfg.target_bins - 1
    ks = jax.random.split(key, 6)
    return {
        "pi": [
            _dense(ks[0], d, h, 2**0.5),
            _dense(ks[1], h, h, 2**0.5),
            _dense(ks[2], h, n_out, 0.01),
        ],
        "vf": [
            _dense(ks[3], d, h, 2**0.5),
            _dense(ks[4], h, h, 2**0.5),
            _dense(ks[5], h, 1, 1.0),
        ],
    }


def features(params, obs):
    """The policy network's last hidden layer (Probe 2 reads this)."""
    x = obs
    for layer in params["pi"][:-1]:
        x = jnp.tanh(x @ layer["w"] + layer["b"])
    return x


def live_targets(cfg, states):
    remaining = states.deadline - states.t[..., None]
    return states.has_target & (remaining > 0) & (remaining <= cfg.relative_window)


def target_loss(scores, labels, mask):
    """Mean cross-entropy over eligible inventory choices, zero for empty batches."""
    loss = optax.softmax_cross_entropy_with_integer_labels(scores, labels)
    return jnp.where(mask, loss, 0.0).sum() / jnp.maximum(mask.sum(), 1)


def action_anchor(cfg, states):
    """Bin corresponding to zero offset, computed before the market turns."""
    live = live_targets(cfg, states)
    grid = mk.targets(cfg, states.ep.cap[..., : cfg.learning_seats])
    nearest = jnp.argmin(jnp.abs(grid - states.target[..., None]), axis=-1)
    return jnp.where(live, nearest, cfg.target_bins // 2)


def joint_quotes(bid, ask, gate):
    """Conditional independent quotes plus one alternative. Flat scores start equiprobable."""
    normal = jax.nn.log_softmax(bid)[..., :, None] + jax.nn.log_softmax(ask)[..., None, :]
    n = bid.shape[-1] * ask.shape[-1]
    return jnp.concatenate((normal.reshape((*bid.shape[:-1], n)), gate - np.log(n)), axis=-1)


def unpack_quotes(actions, n):
    """Flattened index n*n becomes the canonical pair code (n,0)."""
    target, quote = actions[..., 0], actions[..., 1]
    return jnp.stack((target, quote // n, quote % n), axis=-1)


def forward(cfg: MarketConfig, params, obs, anchor=None):
    logits = features(params, obs) @ params["pi"][-1]["w"] + params["pi"][-1]["b"]
    if cfg.relative_window:
        # Each legal absolute bin gets exactly one score, indexed by its signed
        # offset. Never sample an impossible offset or clip it to a boundary.
        n = cfg.target_bins
        if anchor is None:
            raise ValueError("Relative inventory actions require a decision-time anchor")
        indices = n - 1 + jnp.arange(n) - anchor[..., None]
        legal = jnp.take_along_axis(logits[..., : 2 * n - 1], indices, axis=-1)
        logits = jnp.concatenate([legal, logits[..., 2 * n - 1 :]], axis=-1)
    x = obs
    for layer in params["vf"][:-1]:
        x = jnp.tanh(x @ layer["w"] + layer["b"])
    value = (x @ params["vf"][-1]["w"] + params["vf"][-1]["b"])[..., 0]
    splits = np.cumsum(mk.action_dims(cfg))[:-1].tolist()
    if cfg.paired_offset:
        inv, bid, ask, gate = jnp.split(logits, [*splits, logits.shape[-1] - 1], axis=-1)
        return [inv, joint_quotes(bid, ask, gate)], value
    return jnp.split(logits, splits, axis=-1), value


def logp_entropy(heads, actions):
    if len(heads) == 2:
        n = int(np.sqrt(heads[1].shape[-1] - 1))
        actions = jnp.stack((actions[..., 0], actions[..., 1] * n + actions[..., 2]), axis=-1)
    logp = 0.0
    ent = 0.0
    for h, logits in enumerate(heads):
        lp = jax.nn.log_softmax(logits)
        logp = logp + jnp.take_along_axis(lp, actions[..., h : h + 1], axis=-1)[..., 0]
        ent = ent - jnp.sum(jnp.exp(lp) * lp, axis=-1)
    return logp, ent


def random_actions(cfg: MarketConfig, key, shape):
    dims = mk.action_dims(cfg)
    if cfg.paired_offset:
        ki, kq = jax.random.split(key)
        flat = jnp.stack(
            (
                jax.random.randint(ki, shape, 0, dims[0]),
                jax.random.randint(kq, shape, 0, dims[1] ** 2 + 1),
            ),
            axis=-1,
        )
        return unpack_quotes(flat, dims[1]).astype(jnp.int32)
    ks = jax.random.split(key, len(dims))
    return jnp.stack(
        [jax.random.randint(ks[h], shape, 0, dims[h]) for h in range(len(dims))], axis=-1
    ).astype(jnp.int32)


class Runner(NamedTuple):
    params: dict
    opt_state: optax.OptState
    states: mk.State  # batched over n_envs
    key: jax.Array


class Stats(NamedTuple):
    loss: jax.Array
    pg_loss: jax.Array
    vf_loss: jax.Array
    entropy: jax.Array
    reward: jax.Array  # mean reward per controlled seat-step
    episodes: jax.Array  # episodes finished this iteration
    episode_pnl: jax.Array  # summed final P&L of controlled seats over finished episodes


ResetFn = Callable[[MarketConfig, jax.Array], mk.State]


def make(
    cfg: MarketConfig,
    pcfg: PPOConfig,
    controlled: Tuple[bool, ...] | None = None,
    reset_fn: ResetFn | None = None,
):
    """Build (init, iterate, act) for the core market.

    `controlled[i]` says whether learning seat i is driven by the network (default:
    all). `reset_fn(cfg, key)` starts an episode (default `market.reset`; the K1
    check passes one that tells seat 0 the value).
    """
    L = cfg.learning_seats
    ctrl = np.array(controlled if controlled is not None else (True,) * L, bool)
    assert ctrl.shape == (L,) and ctrl.any(), "at least one learning seat must be controlled"
    cidx = np.nonzero(ctrl)[0]
    reset = reset_fn or mk.reset
    E, T = pcfg.n_envs, pcfg.rollout_len
    batch = T * E * len(cidx)
    mb_size = batch // pcfg.minibatches
    assert mb_size >= 1, "more minibatches than samples"
    opt = optax.chain(optax.clip_by_global_norm(pcfg.max_grad_norm), optax.adam(pcfg.lr, eps=1e-5))

    def step_auto(s, a):
        s2, reward, done, pnl = mk.step(cfg, s, a)
        fresh = reset(cfg, s2.key)
        s3 = jax.tree.map(lambda x, y: jnp.where(done, x, y), fresh, s2)
        return s3, reward, done, pnl, s.active

    def act(params, states, key, greedy=False):
        """Actions for every learning seat [E, L, 3]: the network for controlled seats, random otherwise."""
        obs = jax.vmap(lambda s: mk.observe(cfg, s))(states)
        heads, value = forward(cfg, params, obs, action_anchor(cfg, states))
        k1, k2 = jax.random.split(key)
        ks = jax.random.split(k1, len(heads))
        if greedy:
            net = jnp.stack([jnp.argmax(h, axis=-1) for h in heads], axis=-1)
        else:
            net = jnp.stack(
                [jax.random.categorical(ks[i], h) for i, h in enumerate(heads)], axis=-1
            )
        if cfg.paired_offset:
            net = unpack_quotes(net, len(cfg.quote_offsets))
        rnd = random_actions(cfg, k2, net.shape[:-1])
        acts = jnp.where(jnp.asarray(ctrl)[None, :, None], net, rnd).astype(jnp.int32)
        return acts, obs, heads, value

    def init(key):
        k1, k2, k3 = jax.random.split(key, 3)
        params = init_params(cfg, pcfg, k1)
        states = jax.vmap(lambda k: reset(cfg, k))(jax.random.split(k2, E))
        return Runner(params, opt.init(params), states, k3)

    def rollout(r: Runner):
        def one(carry, _):
            states, key = carry
            key, k = jax.random.split(key)
            acts, obs, heads, value = act(r.params, states, k)
            logp, _ = logp_entropy(heads, acts)
            anchor = action_anchor(cfg, states)
            live = live_targets(cfg, states)
            states, reward, done, pnl, active = jax.vmap(step_auto)(states, acts)
            mask = active[:, :L] & jnp.asarray(ctrl)[None, :]
            ep_pnl = jnp.where(done[:, None], pnl[:, :L] * jnp.asarray(ctrl)[None, :], 0.0)
            out = (
                (obs[:, cidx], anchor[:, cidx], live[:, cidx]),
                acts[:, cidx],
                logp[:, cidx],
                value[:, cidx],
                reward[:, cidx],
                done,
                mask[:, cidx],
                ep_pnl.sum(-1),
            )
            return (states, key), out

        (states, key), traj = jax.lax.scan(one, (r.states, r.key), None, length=T)
        obs_last = jax.vmap(lambda s: mk.observe(cfg, s))(states)
        _, last_v = forward(cfg, r.params, obs_last, action_anchor(cfg, states))
        return r._replace(states=states, key=key), traj, last_v[:, cidx]

    def gae(traj, last_v):
        _, _, _, value, reward, done, _, _ = traj
        d = jnp.broadcast_to(done[..., None], reward.shape).astype(jnp.float32)

        def back(carry, x):
            adv, next_v = carry
            v, rew, dn = x
            delta = rew + pcfg.gamma * next_v * (1 - dn) - v
            adv = delta + pcfg.gamma * pcfg.gae_lambda * (1 - dn) * adv
            return (adv, v), adv

        _, adv = jax.lax.scan(
            back, (jnp.zeros_like(last_v), last_v), (value, reward, d), reverse=True
        )
        return adv, adv + value

    def loss_fn(params, mb):
        (obs, anchor, live), acts, old_logp, old_v, adv, ret, m = mb
        w = m.astype(jnp.float32)
        n = jnp.maximum(w.sum(), 1.0)
        heads, v = forward(cfg, params, obs, anchor)
        logp, ent = logp_entropy(heads, acts)
        mean = (adv * w).sum() / n
        std = jnp.sqrt((((adv - mean) ** 2) * w).sum() / n)
        a = (adv - mean) / (std + 1e-8)
        ratio = jnp.exp(logp - old_logp)
        pg = (
            -(jnp.minimum(ratio * a, jnp.clip(ratio, 1 - pcfg.clip, 1 + pcfg.clip) * a) * w).sum()
            / n
        )
        v_clipped = old_v + jnp.clip(v - old_v, -pcfg.vf_clip, pcfg.vf_clip)
        vf = 0.5 * (jnp.maximum((v - ret) ** 2, (v_clipped - ret) ** 2) * w).sum() / n
        en = (ent * w).sum() / n
        total = pg + pcfg.vf_coef * vf - pcfg.ent_coef * en
        if pcfg.target_aux_coef:
            total += pcfg.target_aux_coef * target_loss(heads[0], anchor, live & m)
        return total, (pg, vf, en)

    def update(r: Runner, traj, adv, ret):
        obs, acts, logp, value, _, _, mask, _ = traj
        flat = jax.tree.map(
            lambda x: x.reshape((batch,) + x.shape[3:]), (obs, acts, logp, value, adv, ret, mask)
        )

        def epoch(carry, _):
            params, opt_state, key = carry
            key, k = jax.random.split(key)
            perm = jax.random.permutation(k, batch)[: mb_size * pcfg.minibatches]
            mbs = jax.tree.map(
                lambda x: x[perm].reshape((pcfg.minibatches, mb_size) + x.shape[1:]), flat
            )

            def sgd(c, mb):
                p, s = c
                (l, aux), g = jax.value_and_grad(loss_fn, has_aux=True)(p, mb)
                upd, s = opt.update(g, s, p)
                return (optax.apply_updates(p, upd), s), (l,) + aux

            (params, opt_state), losses = jax.lax.scan(sgd, (params, opt_state), mbs)
            return (params, opt_state, key), losses

        (params, opt_state, key), losses = jax.lax.scan(
            epoch, (r.params, r.opt_state, r.key), None, length=pcfg.epochs
        )
        return r._replace(params=params, opt_state=opt_state, key=key), losses

    @jax.jit
    def iterate(r: Runner):
        r, traj, last_v = rollout(r)
        adv, ret = gae(traj, last_v)
        r, losses = update(r, traj, adv, ret)
        _, _, _, _, reward, done, mask, ep_pnl = traj
        w = mask.astype(jnp.float32)
        stats = Stats(
            loss=losses[0].mean(),
            pg_loss=losses[1].mean(),
            vf_loss=losses[2].mean(),
            entropy=losses[3].mean(),
            reward=(reward * w).sum() / jnp.maximum(w.sum(), 1.0),
            episodes=done.sum(),
            episode_pnl=ep_pnl.sum(),
        )
        return r, stats

    return init, iterate, act


def evaluate(
    cfg: MarketConfig, act, params, key, n_env: int, reset_fn: ResetFn | None = None, greedy=False
):
    """Play `n_env` whole episodes with `params`; return the final states (for the instruments)."""
    reset = reset_fn or mk.reset
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: reset(cfg, k))(jax.random.split(k0, n_env))

    @jax.jit
    def run(states, key):
        def one(states, k):
            acts, _, _, _ = act(params, states, k, greedy)
            states, _, _, _ = jax.vmap(lambda s, a: mk.step(cfg, s, a))(states, acts)
            return states, None

        return jax.lax.scan(one, states, jax.random.split(key, cfg.episode_len))[0]

    return run(states, k1)
