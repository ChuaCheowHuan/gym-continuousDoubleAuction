"""The known-truth markets (Phase 7g-ii): `cda_selfplay/known_truth.py` without its training check (K1's runner is 7h).

K1, the told-value market: seat 0 sees the hidden value exactly; every other agent has no signal. Seat 0 takes part and has no need traits (no inventory
penalty, no target), so its reward is its P&L alone, the same thing the scripted told seat goes after. The market needs the research overlays `signals`
(with `signal_sd_high` at its smallest, so a high-quality signal is the value to within 1e-6), `action`, `need` and `value`, and a single opening price.
"""

import jax
import jax.numpy as jnp
import numpy as np

from ..envs.exchg import exchg_helper as xh
from ..envs.research import action as ra
from ..envs.research import signals as sg


def _check(env):
    cfg = env.cfg
    r = cfg.research
    if r.action is None or r.signals is None or r.need is None:
        raise ValueError(
            "the told-value market needs the research overlays action, signals and need"
        )
    if cfg.initial_price_min != cfg.initial_price_max:
        raise ValueError(
            "the told-value market needs one opening price (initial_price_min == initial_price_max)"
        )


def told(res):
    """The research state with seat 0 told the value and given no need: quality HIGH (the others NONE), its signal the value, no risk or target, taking part."""
    quality = jnp.full(res.quality.shape, sg.NONE, jnp.int32).at[0].set(sg.HIGH)
    signal = jnp.where(quality == sg.HIGH, res.value.value.astype(jnp.float32), 0.0)
    traits = res.traits._replace(
        risk=res.traits.risk.at[0].set(0.0), has_target=res.traits.has_target.at[0].set(False)
    )
    active = None if res.active is None else res.active.at[0].set(True)
    return res._replace(quality=quality, signal=signal, traits=traits, active=active)


def reset_told(env, key, res_key=None):
    """K1's reset: (state, observations) with seat 0 told the value. `res_key` replaces the research key derived from `key` (to replay a recorded episode)."""
    _check(env)
    return xh.reset(env.cfg, key, env.frames, res_edit=told, res_key=res_key)


def told_actions(env, state, key):
    """The scripted told seat (seat 0); every other agent acts at random.

    It buys (the highest target) only when the value is more than three taker fees above the reference price, sells (the lowest) only when it is that far
    below, and otherwise holds the position it has (the grid point nearest it)."""
    cfg, res = env.cfg, state.res
    r = cfg.research
    a = env.sample_action(key)
    ref = ra.reference_ticks(state.book, res.last).astype(jnp.float32) * jnp.float32(cfg.tick)
    edge = res.value.value - ref
    ranged = {} if res.ep is None else res.ep.values  # this episode's drawn settings
    taker_bps = ranged.get("taker_fee_bps", cfg.taker_fee_bps)
    mult = 1.0 if res.ep is None else res.ep.seat_fee_mult[0]
    fee = jnp.float32(cfg.initial_price_min) * taker_bps * mult / 1e4
    cap = r.action.position_cap if res.ep is None else res.ep.seat_cap[0]
    bins = r.action.target_bins
    hold = jnp.round((state.accs.net_position[0] + cap) / (2 * cap) * (bins - 1))
    tgt = jnp.where(edge > 3 * fee, bins - 1, jnp.where(edge < -3 * fee, 0, hold)).astype(jnp.int32)
    return ra.Action(a.target.at[0].set(tgt), a.bid_offset.at[0].set(0), a.ask_offset.at[0].set(0))


def scripted_episodes(env, key, n_env: int):
    """Final states of `n_env` K1 episodes played by the scripted told seat (a batch stacked on the first axis)."""
    _check(env)
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: reset_told(env, k)[0])(jax.random.split(k0, n_env))

    def one(states, k):
        ks = jax.random.split(k, 2 * n_env)
        acts = jax.vmap(lambda s, kk: told_actions(env, s, kk))(states, ks[:n_env])
        return jax.vmap(lambda s, a, kk: env.step(s, a, kk)[0])(states, acts, ks[n_env:]), None

    steps = env.cfg.max_step
    return jax.jit(lambda s, k: jax.lax.scan(one, s, jax.random.split(k, steps))[0])(states, k1)


def nav_at_value(env, states):
    """Each agent's P&L marked at the hidden value, `[n_env, n_agents]` (the research market's `nav`), from a batch of final states."""
    from . import instruments as ins

    ep = ins.snapshot(env.cfg, states)
    return np.asarray(ep.cash + ep.pos * ep.value[..., None])[:, : env.cfg.n_agents]
