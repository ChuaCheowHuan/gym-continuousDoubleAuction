"""PPO in pure JAX (PureJaxRL style) on the benchmark market, set like gym-CDA's run.

Matched to gym-CDA's defaults so the timing compares like with like:
separate policy and value networks of 256 x 256 tanh units, 4 epochs, minibatches
of 128 (RLlib's default, which gym-CDA keeps), clip 0.3, value clip 10,
learning rate 5e-5, gamma 0.999, lambda 0.95, entropy 0.01, Adam.

All agents share one network. An iteration collects `envs x steps` env steps
(16,384 at gym-CDA's batch size), each of `N_AGENTS` agent steps.
"""

from __future__ import annotations

from typing import NamedTuple

import jax
import jax.numpy as jnp
import optax

from . import market as mk

HIDDEN = 256
LR = 5e-5
GAMMA = 0.999
LAMBDA = 0.95
CLIP = 0.3
VF_CLIP = 10.0
ENT = 0.01
EPOCHS = 4
_SPLITS = tuple(int(x) for x in jnp.cumsum(jnp.array(mk.ACTION_DIMS))[:-1])


def _dense(key, n_in, n_out, scale):
    w = jax.nn.initializers.orthogonal(scale)(key, (n_in, n_out))
    return {"w": w, "b": jnp.zeros((n_out,))}


def init_params(key):
    ks = jax.random.split(key, 6)
    n_out = sum(mk.ACTION_DIMS)
    return {
        "pi": [
            _dense(ks[0], mk.OBS_DIM, HIDDEN, 2**0.5),
            _dense(ks[1], HIDDEN, HIDDEN, 2**0.5),
            _dense(ks[2], HIDDEN, n_out, 0.01),
        ],
        "vf": [
            _dense(ks[3], mk.OBS_DIM, HIDDEN, 2**0.5),
            _dense(ks[4], HIDDEN, HIDDEN, 2**0.5),
            _dense(ks[5], HIDDEN, 1, 1.0),
        ],
    }


def _mlp(layers, x):
    for layer in layers[:-1]:
        x = jnp.tanh(x @ layer["w"] + layer["b"])
    return x @ layers[-1]["w"] + layers[-1]["b"]


def forward(params, obs):
    logits = _mlp(params["pi"], obs)
    value = _mlp(params["vf"], obs)[..., 0]
    return jnp.split(logits, _SPLITS, axis=-1), value


def _logp_ent(heads, actions):
    logp = 0.0
    ent = 0.0
    for h, logits in enumerate(heads):
        lp = jax.nn.log_softmax(logits)
        logp = logp + jnp.take_along_axis(lp, actions[..., h : h + 1], axis=-1)[..., 0]
        ent = ent - jnp.sum(jnp.exp(lp) * lp, axis=-1)
    return logp, ent


class Runner(NamedTuple):
    params: dict
    opt_state: optax.OptState
    states: mk.State  # batched over envs
    key: jax.Array


def make(envs: int, steps: int, minibatch: int):
    """Build (init, iteration) for a run with `envs` markets and `steps` per rollout."""
    opt = optax.adam(LR, eps=1e-5)
    batch = steps * envs * mk.N_AGENTS
    assert batch % minibatch == 0, "minibatch must divide the batch"

    def init(key):
        k1, k2, k3 = jax.random.split(key, 3)
        params = init_params(k1)
        states = jax.vmap(mk.reset)(jax.random.split(k2, envs))
        return Runner(params, opt.init(params), states, k3)

    def rollout(r: Runner):
        def one(carry, _):
            states, key = carry
            key, k_obs, k_act = jax.random.split(key, 3)
            obs = jax.vmap(mk.observe)(states, jax.random.split(k_obs, envs))  # [E,N,D]
            heads, value = forward(r.params, obs)
            ka = jax.random.split(k_act, len(heads))
            actions = jnp.stack(
                [jax.random.categorical(ka[h], heads[h]) for h in range(len(heads))], axis=-1
            ).astype(jnp.int32)
            logp, _ = _logp_ent(heads, actions)
            states, reward, done = jax.vmap(mk.step_autoreset)(states, actions)
            return (states, key), (obs, actions, logp, value, reward, done)

        (states, key), traj = jax.lax.scan(one, (r.states, r.key), None, length=steps)
        obs_last = jax.vmap(mk.observe)(states, jax.random.split(key, envs))
        _, last_v = forward(r.params, obs_last)
        return r._replace(states=states, key=key), traj, last_v

    def gae(traj, last_v):
        _, _, _, value, reward, done = traj
        done_b = jnp.broadcast_to(done[..., None], reward.shape).astype(jnp.float32)

        def back(carry, x):
            adv, next_v = carry
            v, rew, d = x
            delta = rew + GAMMA * next_v * (1 - d) - v
            adv = delta + GAMMA * LAMBDA * (1 - d) * adv
            return (adv, v), adv

        _, adv = jax.lax.scan(
            back, (jnp.zeros_like(last_v), last_v), (value, reward, done_b), reverse=True
        )
        return adv, adv + value

    def loss(params, mb):
        obs, actions, old_logp, old_v, adv, ret = mb
        heads, v = forward(params, obs)
        logp, ent = _logp_ent(heads, actions)
        ratio = jnp.exp(logp - old_logp)
        adv = (adv - adv.mean()) / (adv.std() + 1e-8)
        pg = -jnp.minimum(ratio * adv, jnp.clip(ratio, 1 - CLIP, 1 + CLIP) * adv).mean()
        vf = jnp.minimum((v - ret) ** 2, VF_CLIP).mean()
        return pg + vf - ENT * ent.mean()

    def update(r: Runner, traj, adv, ret):
        obs, actions, logp, value, _, _ = traj
        flat = jax.tree.map(
            lambda x: x.reshape((batch,) + x.shape[3:]), (obs, actions, logp, value, adv, ret)
        )

        def epoch(carry, _):
            params, opt_state, key = carry
            key, k = jax.random.split(key)
            perm = jax.random.permutation(k, batch)
            mbs = jax.tree.map(
                lambda x: x[perm].reshape((batch // minibatch, minibatch) + x.shape[1:]), flat
            )

            def sgd(c, mb):
                p, s = c
                g = jax.grad(loss)(p, mb)
                upd, s = opt.update(g, s, p)
                return (optax.apply_updates(p, upd), s), None

            (params, opt_state), _ = jax.lax.scan(sgd, (params, opt_state), mbs)
            return (params, opt_state, key), None

        (params, opt_state, key), _ = jax.lax.scan(
            epoch, (r.params, r.opt_state, r.key), None, length=EPOCHS
        )
        return r._replace(params=params, opt_state=opt_state, key=key)

    @jax.jit
    def collect(r: Runner):
        r, traj, last_v = rollout(r)
        adv, ret = gae(traj, last_v)
        return r, traj, adv, ret

    learn = jax.jit(update)
    return init, collect, learn
