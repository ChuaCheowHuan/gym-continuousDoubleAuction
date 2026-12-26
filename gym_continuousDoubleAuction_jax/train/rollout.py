"""Collecting experience from a batch of environments: the counterpart of the RLlib runners and
connectors gym-CDA's `train/runtime.py` and `build.py` set up.

Every agent seat of every environment is played by a module: a trainable network, a frozen one
(a league champion), or the uniform random baseline (`RANDOM`). `Seating.module[env, seat]` names
it as an index into a stack of parameter sets (all with one network shape), or `RANDOM`. The
trainable modules sit in fixed seats, the opponents are drawn per episode: when an episode ends the
`reseat` function you pass draws the next one's opponents (the league does this, Phase 5d); with
none, the seating stays.

A step runs every module of the stack on every observation and keeps each seat's own output (a
network is cheap beside the exchange, and it avoids gathering a copy of the parameters for every
seat). The random baseline is `RandomRLModule`: every head uniform over its range, and a category
the observation's mask refuses redrawn uniformly among the allowed ones.

The result is a `Trajectory` of arrays `[time, env, seat, ...]` with what the update needs: the
action and its log-probability and logits under the behaviour policy, the value, the reward, and
the flags and bootstrap values that cut the advantage recursion at the end of an episode.
"""

from typing import Callable, NamedTuple, Optional

import jax
import jax.numpy as jnp

from ..envs.agent import trader as jt
from ..envs.exchg import action_helper as ah
from .model import action_dist as ad
from .model import model_handler as mh

RANDOM = -1


class Seating(NamedTuple):
    module: jax.Array  # int32 [envs, seats]: an index into the parameter stack, or RANDOM


def constant_seating(n_envs, modules) -> Seating:
    """Every environment seats `modules` (a list over seats) in the same way."""
    return Seating(jnp.tile(jnp.asarray(modules, jnp.int32)[None, :], (n_envs, 1)))


class Trajectory(NamedTuple):
    """Arrays `[T, envs, seats, ...]` unless noted. Rows with `reported` False (the agent is out of
    the episode) are padding."""

    obs: jax.Array
    actions: dict
    logp: jax.Array
    logits: jax.Array
    value: jax.Array
    next_value: (
        jax.Array
    )  # the value of the state after the step (the terminal one at an episode's end)
    reward: jax.Array
    reported: jax.Array
    terminated: jax.Array  # the agent terminated on this step
    truncated: jax.Array  # the episode ended on this step without the agent terminating
    module: jax.Array  # int32: who played the seat
    done: jax.Array  # bool [T, envs]: the episode ended on this step
    activity: Optional[jax.Array] = (
        None  # int32 [T, envs, seats, 3]: trades, rejected orders, unmatched modify/cancels this step
    )
    residual: Optional[jax.Array] = (
        None  # int64 [T, envs]: the step's NAV conservation residual (`nav_residual`)
    )
    capacity: Optional[jax.Array] = (
        None  # int32 [T, envs, 3]: dropped for lack of room (`callbk/capacity.py`)
    )


def random_action(key, obs, mcfg: mh.ModelConfig, size_low, size_high):
    """The `RandomRLModule` draw for observations `obs [..., D]`: every head uniform over its
    range, `size` over [`size_low`, `size_high`], and a category the mask refuses redrawn
    uniformly among the allowed ones."""
    k = jax.random.split(key, 6)
    shape = obs.shape[:-1]
    h = mcfg.heads
    if not h.has_size:  # a research action: every head uniform, no mask to respect
        return {n: jax.random.randint(kk, shape, 0, getattr(h, n)) for n, kk in zip(h.discrete, k)}
    assert isinstance(h, ad.Heads)  # every head with a size is gym-CDA's
    first = jax.random.randint(k[0], shape, 0, h.category)
    allowed = obs[..., -h.category :] > 0.5
    refused = ~jnp.take_along_axis(allowed, first[..., None], -1)[..., 0]
    redraw = jax.random.categorical(k[1], jnp.where(allowed, 0.0, -1e9), axis=-1)
    category = jnp.where(refused & allowed.any(-1), redraw, first)
    return {
        "category": category,
        "order_slot": jax.random.randint(k[2], shape, 0, h.order_slot),
        "price": jax.random.randint(k[3], shape, 0, h.price),
        "price_offset": jax.random.randint(k[4], shape, 0, h.price_offset),
        "size": jax.random.uniform(k[5], shape, jnp.float32, size_low, size_high),
    }


def size_fraction(acfg, category, u, mapping: str):
    """The fraction of the env's size range (what its unchanged decoding reads) that sends the order
    the Beta draw `u` in [0, 1] stands for (issue #518): `round(min x (M / min)^u)` contracts under the
    "log" mapping, `min + u x (M - min)` under "linear", `M` the largest order of the type `category`
    asks for (market or limit). The env clips the fraction to `[size_low, size_high]`, so `u = 1` is
    exactly the largest order."""
    c = jnp.maximum(jnp.asarray(category, jnp.int32) - 1, 0)
    market = ah._KINDS[c % 4] == jt.MARKET
    mul = jnp.where(market, acfg.mkt_size_mul, acfg.limit_size_mul)
    lo = jnp.asarray(acfg.min_size, jnp.float64)
    top = jnp.rint(mul) + lo  # the largest order the decoding can send
    u = jnp.clip(jnp.asarray(u, jnp.float64), 0.0, 1.0)
    target = lo * (top / lo) ** u if mapping == "log" else lo + u * (top - lo)
    return ((target - lo) / mul).astype(jnp.float32)


def env_actions(acfg, heads, actions, module):
    """The actions as the env takes them: a Beta seat's stored size draw becomes the env's fraction
    (`size_fraction`); a Gaussian head's raw sample and a random seat's uniform fraction (RLlib's
    `RandomRLModule` draw, never trained on) go through unchanged."""
    if not getattr(heads, "has_size", False) or not ad.is_beta(heads):
        return actions
    frac = size_fraction(acfg, actions["category"], actions["size"], heads.size_map)
    return dict(actions, size=jnp.where(module == RANDOM, actions["size"], frac))


def policy_all(mcfg, params_stack, obs):
    """(logits [M, ..., L], values [M, ...]) of every module in the stack on `obs`."""
    return jax.vmap(lambda p: mh.forward(mcfg, p, obs))(params_stack)


def _pick(per_module, module):
    """`per_module [M, envs, seats, ...]` at each seat's module (a RANDOM seat reads module 0)."""
    idx = jnp.maximum(module, 0)
    extra = per_module.ndim - 3
    idx = idx.reshape(idx.shape[:2] + (1,) * extra)[None]
    return jnp.take_along_axis(per_module, jnp.broadcast_to(idx, (1,) + per_module.shape[1:]), 0)[0]


def act(mcfg, params_stack, obs, module, key, size_low, size_high):
    """The seats' actions for `obs [envs, seats, D]`. Returns (actions, logp, logits, value)."""
    logits_all, values_all = policy_all(mcfg, params_stack, obs)
    logits = _pick(logits_all, module)
    value = _pick(values_all, module)
    k_net, k_rand = jax.random.split(key)
    net = ad.sample(k_net, logits, mcfg.heads)
    rnd = random_action(k_rand, obs, mcfg, size_low, size_high)
    is_random = module == RANDOM
    actions = {n: jnp.where(is_random, rnd[n], net[n]) for n in net}
    logp = jnp.where(is_random, 0.0, ad.logp(logits, actions, mcfg.heads))
    return actions, logp, logits, value


def values_of(mcfg, params_stack, obs, module):
    """The value each seat's module gives `obs`."""
    return _pick(policy_all(mcfg, params_stack, obs)[1], module)


def collect(
    env,
    mcfg: mh.ModelConfig,
    params_stack,
    states,
    obs,
    seating: Seating,
    key,
    n_steps: int,
    reseat: Optional[Callable] = None,
):
    """Play `n_steps` of a batch of environments under `seating`. `states` and `obs` are the
    batch's (`env.reset_batch`). `reseat(key, n_envs)` returns the `Seating` an environment takes
    when its episode ends. Returns (states, obs, seating, Trajectory)."""
    a = env.cfg.action
    n_envs, n_seats = obs.shape[:2]

    def body(carry, k):
        states, obs, seating = carry
        k_act, k_step, k_seat = jax.random.split(k, 3)
        actions, logp, logits, value = act(
            mcfg, params_stack, obs, seating.module, k_act, a.size_low, a.size_high
        )
        action = env.action_from(env_actions(a, mcfg.heads, actions, seating.module))
        new_states, out = env.step_batch(states, action, jax.random.split(k_step, n_envs))
        v_terminal = jax.lax.cond(
            out.done.any(),
            lambda: values_of(mcfg, params_stack, out.terminal_obs, seating.module),
            lambda: jnp.zeros_like(value),
        )
        next_seating = seating
        if reseat is not None:
            drawn = reseat(k_seat, n_envs)
            next_seating = Seating(jnp.where(out.done[:, None], drawn.module, seating.module))
        row = {
            "obs": obs, "actions": actions, "logp": logp, "logits": logits, "value": value,
            "v_terminal": v_terminal, "reward": out.reward, "reported": out.reported,
            "terminated": out.terminated, "done": out.done, "module": seating.module,
            "activity": jnp.stack(
                [out.info.num_trades_step[:, :n_seats], out.info.num_rejected_step[:, :n_seats],
                 out.info.num_unmatched_step[:, :n_seats]], axis=-1,
            ).astype(jnp.int32),
            "residual": out.nav_residual,
            "capacity": jnp.stack(
                [out.info.book_overflow_step, out.info.batch_dropped_step, out.info.tape_dropped_step], axis=-1,
            ).astype(jnp.int32),
        }  # fmt: skip
        return (new_states, out.obs, next_seating), row

    (states, obs, seating), rows = jax.lax.scan(
        body, (states, obs, seating), jax.random.split(key, n_steps)
    )
    v_last = values_of(mcfg, params_stack, obs, seating.module)
    values = rows["value"]
    after = jnp.concatenate([values[1:], v_last[None]], axis=0)
    done = rows["done"][:, :, None]
    # a step that ends the episode bootstraps from the terminal observation, the others from the
    # next step's value (the last of the chunk from the observation the chunk stopped at)
    next_value = jnp.where(done, rows["v_terminal"], after)
    truncated = done & ~rows["terminated"]
    traj = Trajectory(
        rows["obs"], rows["actions"], rows["logp"], rows["logits"], values, next_value,
        rows["reward"], rows["reported"], rows["terminated"], truncated, rows["module"],
        rows["done"], rows["activity"], rows["residual"], rows["capacity"],
    )  # fmt: skip
    return states, obs, seating, traj
