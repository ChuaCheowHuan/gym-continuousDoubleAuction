"""Known-truth markets (judge.md section 2) and the K1 training check (Stage 1b part 3).

K1, the told-value market: seat 0 sees the hidden value exactly; every other learning
seat has no signal. The check trains the core PPO loop with seat 0 controlled and
the other learning seats acting at random, then plays fresh episodes and compares
seat 0's after-fee P&L with a scripted told seat's on the same market. The training
loop "reproduces the told-value seat's earnings" when the trained seat earns at
least `share` of the scripted one's mean, and more than zero by 3 standard errors.
The trained seat is judged playing its greedy (most likely) action, fixed before the
first greedy result was seen; its sampled-policy P&L is reported beside it.
"""

from __future__ import annotations

import time

import jax
import jax.numpy as jnp
import numpy as np

from . import market as mk
from . import ppo
from .config import MarketConfig, PPOConfig


def reset_told(cfg: MarketConfig, key) -> mk.State:
    """K1: seat 0 is told the value (a perfect signal), takes part and has no need traits
    (no inventory penalty, no target), so its reward is its P&L alone, the same thing
    the scripted told seat goes after. The other learning seats have no signal."""
    s = mk.reset(cfg, key)
    L = cfg.learning_seats
    quality = jnp.full((L,), mk.NONE, jnp.int32).at[0].set(mk.HIGH)
    ep = s.ep._replace(signal_sd_high=jnp.float32(0.0))
    signal = jnp.where(quality == mk.HIGH, s.value, 0.0)
    return s._replace(
        ep=ep,
        quality=quality,
        signal=signal,
        active=s.active.at[0].set(True),
        risk=s.risk.at[0].set(0.0),
        has_target=s.has_target.at[0].set(False),
    )


def told_actions(cfg: MarketConfig, s: mk.State, key):
    """The scripted told seat (seat 0); every other learning seat acts at random.

    It buys only when the value is more than three taker fees above the reference
    price, sells only when it is that far below, and otherwise holds.
    """
    a = ppo.random_actions(cfg, key, (cfg.learning_seats,))
    ref = mk.ref_price(s.book, s.last, s.ep.tick_size).astype(jnp.float32)
    edge = s.value - ref
    fee = cfg.start_price * s.ep.taker_fee_bps * s.ep.fee_mult[0] / 1e4
    cap = s.ep.cap[0]
    hold = jnp.round((s.pos[0] + cap) / (2 * cap) * (cfg.target_bins - 1))
    tgt = jnp.where(edge > 3 * fee, cfg.target_bins - 1, jnp.where(edge < -3 * fee, 0, hold))
    return a.at[0].set(jnp.array([tgt, 0, 0]).astype(jnp.int32))


def scripted_episodes(cfg: MarketConfig, key, n_env: int):
    """Final states of `n_env` K1 episodes played by the scripted told seat."""
    k0, k1 = jax.random.split(key)
    states = jax.vmap(lambda k: reset_told(cfg, k))(jax.random.split(k0, n_env))

    @jax.jit
    def run(states, key):
        def one(states, k):
            acts = jax.vmap(lambda s, kk: told_actions(cfg, s, kk))(
                states, jax.random.split(k, n_env)
            )
            states, _, _, _ = jax.vmap(lambda s, a: mk.step(cfg, s, a))(states, acts)
            return states, None

        return jax.lax.scan(one, states, jax.random.split(key, cfg.episode_len))[0]

    return run(states, k1)


def k1_check(
    cfg: MarketConfig,
    pcfg: PPOConfig,
    iterations: int,
    seed: int = 0,
    eval_episodes: int = 256,
    share: float = 0.5,
    log_every: int = 25,
    log=print,
) -> dict:
    """Train seat 0 in K1 with the core loop, then score it against the scripted told seat."""
    controlled = (True,) + (False,) * (cfg.learning_seats - 1)
    init, iterate, act = ppo.make(cfg, pcfg, controlled, reset_told)
    r = init(jax.random.PRNGKey(seed))
    curve = []
    t0 = time.perf_counter()
    for i in range(1, iterations + 1):
        r, st = iterate(r)
        if i % log_every == 0 or i == iterations:
            eps = float(st.episodes)
            row = {
                "iteration": i,
                "seconds": round(time.perf_counter() - t0, 1),
                "env_steps": i * pcfg.n_envs * pcfg.rollout_len,
                "reward_per_step": float(st.reward),
                "entropy": float(st.entropy),
                "episode_pnl": float(st.episode_pnl) / eps if eps else None,
            }
            curve.append(row)
            log(row)
    train_s = time.perf_counter() - t0
    eval_key = jax.random.PRNGKey(10_000 + seed)
    trained = ppo.evaluate(cfg, act, r.params, eval_key, eval_episodes, reset_told, greedy=True)
    sampled = ppo.evaluate(cfg, act, r.params, eval_key, eval_episodes, reset_told, greedy=False)
    scripted = scripted_episodes(cfg, eval_key, eval_episodes)
    tp = np.asarray(jax.vmap(mk.nav)(trained))[:, 0]
    smp = np.asarray(jax.vmap(mk.nav)(sampled))[:, 0]
    sp = np.asarray(jax.vmap(mk.nav)(scripted))[:, 0]
    t_se = tp.std() / np.sqrt(tp.size)
    passed = bool(tp.mean() >= share * sp.mean() and tp.mean() > 3 * t_se)
    return {
        "iterations": iterations,
        "env_steps": iterations * pcfg.n_envs * pcfg.rollout_len,
        "train_seconds": round(train_s, 1),
        "trained_mean_pnl": float(tp.mean()),
        "trained_se": float(t_se),
        "scripted_mean_pnl": float(sp.mean()),
        "scripted_se": float(sp.std() / np.sqrt(sp.size)),
        "share_of_scripted": float(tp.mean() / sp.mean()) if sp.mean() else None,
        "trained_fees": float(np.asarray(trained.fees_paid)[:, 0].mean()),
        "sampled_mean_pnl": float(smp.mean()),
        "sampled_se": float(smp.std() / np.sqrt(smp.size)),
        "sampled_fees": float(np.asarray(sampled.fees_paid)[:, 0].mean()),
        "share_required": share,
        "passed": passed,
        "curve": curve,
        "params": r.params,
    }
