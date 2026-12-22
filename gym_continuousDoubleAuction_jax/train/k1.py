"""The K1 training check (Phase 7h): `cda_selfplay/known_truth.k1_check` on the JAX trainer.

K1 is the told-value market (`research.told`, `train/known_truth.py`): seat 0 sees the hidden value; every other agent has no signal and acts at random. The
check trains seat 0 with the trainer (`trainer.init` seats one trainable module in seat 0 and the random baseline in the others) under the research
market's PPO settings (`research_ppo`), then plays fresh episodes and compares seat 0's after-fee P&L with the scripted told seat's on the same markets. The
training "reproduces the told-value seat's earnings" when the trained seat earns at least `share` of the scripted one's mean, and more than zero by 3 standard
errors. The trained seat is judged playing its greedy (most likely) action, fixed before the first greedy result was seen; its sampled-policy P&L is reported beside.

    python -m gym_continuousDoubleAuction_jax.train.k1 --iterations 300 --seed 0 --eval-episodes 256 --out k1.json
"""

import argparse
import json
import time

import jax
import jax.numpy as jnp
import numpy as np

from ..envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from . import instruments as ins
from . import known_truth as kt
from . import research_ppo, rollout, trainer
from . import ppo as jppo
from .model import action_dist as ad
from .model import model_handler as mh


def env_config(num_agents=None, **research) -> dict:
    """An env config for the told-value market: the research overlays K1 needs (`value`, `signals` with the told seat's signal exact, `need`, `action`, `told`)
    and the record the scoring reads (`instruments`), over the research market's settings (`jax_research_ppo.market`: its agents, capital, one opening price, episode length
    and fees; `num_agents` replaces the agents). `research` overlays or replaces any of the overlays."""
    overlays = {
        "value": {},
        "signals": {"signal_sd_high": 1e-6},
        "need": {},
        "action": {},
        "instruments": {},
        "told": {},
    }
    overlays.update(research)
    market = dict(research_ppo.settings()["market"])
    if num_agents is not None:
        market["num_of_agents"] = num_agents
    return {**market, "research": overlays}


def choose(env, mcfg, params, obs, k_act, k_rnd, greedy: bool):
    """The heads of every seat of `obs [envs, seats, D]`: seat 0 plays the network `params` (its most likely action if `greedy`, else a sample), every other seat
    the random baseline."""
    a = env.cfg.action
    logits, _ = mh.forward(mcfg, params, obs)
    net = ad.mode(logits, mcfg.heads) if greedy else ad.sample(k_act, logits, mcfg.heads)
    rnd = rollout.random_action(k_rnd, obs, mcfg, a.size_low, a.size_high)
    seat0 = (jnp.arange(obs.shape[1]) == 0)[None, :]
    return {n: jnp.where(seat0, net[n], rnd[n]) for n in net}


def eval_key(seed: int):
    """The key of the evaluation episodes, fixed by the seed and apart from the training's (the research market's `10_000 + seed`)."""
    return jax.random.PRNGKey(10_000 + seed)


def play_trained(env, mcfg, params, key, n_env: int, greedy: bool = True):
    """Final states of `n_env` K1 episodes with seat 0 played by the network `params` (its most likely action if `greedy`, else sampled) and every other
    agent at random. The reset keys are `scripted_episodes`', so the same `key` plays the same markets."""
    kt._check(env)
    cfg = env.cfg
    k0, k1 = jax.random.split(key)
    states, obs = jax.vmap(lambda k: kt.reset_told(env, k))(jax.random.split(k0, n_env))

    def one(carry, k):
        states, obs = carry
        k_act, k_rnd, k_step = jax.random.split(k, 3)
        actions = choose(env, mcfg, params, obs, k_act, k_rnd, greedy)
        action = env.action_from(actions)
        states, out = jax.vmap(env.step)(states, action, jax.random.split(k_step, n_env))
        return (states, out.obs), None

    run = jax.jit(
        lambda s, o, k: jax.lax.scan(one, (s, o), jax.random.split(k, cfg.max_step))[0][0]
    )
    return run(states, obs, k1)


def k1_verdict(trained, sampled, scripted, share: float) -> dict:
    """The check's numbers from seat 0's P&L in each evaluation episode (arrays over episodes): means, standard errors, the share of the scripted seat's mean and whether
    the trained (greedy) seat earns at least `share` of it and more than zero by 3 standard errors."""
    tp, smp, sp = (np.asarray(x, float) for x in (trained, sampled, scripted))
    t_se = tp.std() / np.sqrt(tp.size)
    return {
        "trained_mean_pnl": float(tp.mean()),
        "trained_se": float(t_se),
        "scripted_mean_pnl": float(sp.mean()),
        "scripted_se": float(sp.std() / np.sqrt(sp.size)),
        "share_of_scripted": float(tp.mean() / sp.mean()) if sp.mean() else None,
        "sampled_mean_pnl": float(smp.mean()),
        "sampled_se": float(smp.std() / np.sqrt(smp.size)),
        "share_required": share,
        "passed": bool(tp.mean() >= share * sp.mean() and tp.mean() > 3 * t_se),
    }


def k1_check(
    env,
    iterations: int,
    seed: int = 0,
    eval_episodes: int = 256,
    share: float = 0.5,
    log_every: int = 25,
    log=print,
    n_envs=None,
    rollout_len=None,
) -> dict:
    """Train seat 0 in K1 with the trainer, then score it against the scripted told seat. `n_envs` and `rollout_len` default to the research settings."""
    g = research_ppo.settings()
    n_envs, rollout_len = int(n_envs or g["n_envs"]), int(rollout_len or g["rollout_len"])
    mcfg = research_ppo.model_config(env)
    pcfg = research_ppo.ppo_config(n_envs * rollout_len)
    tx = jppo.optimizer(pcfg)
    state = trainer.init(env, mcfg, pcfg, tx, jax.random.PRNGKey(seed), 1, n_envs=n_envs)
    curve = []
    step = jax.jit(lambda s: trainer.iteration(env, mcfg, pcfg, tx, s, rollout_len))
    t0 = time.perf_counter()
    for i in range(1, iterations + 1):
        state, metrics = step(state)
        if i % log_every == 0 or i == iterations:
            row = {
                "iteration": i,
                "seconds": round(time.perf_counter() - t0, 1),
                "env_steps": i * n_envs * rollout_len,
                "reward_per_step": float(metrics[0]["mean_reward"]),
                "entropy": float(metrics[0]["entropy"]),
            }
            curve.append(row)
            log(row)
    train_s = time.perf_counter() - t0
    params = state.modules[0].params
    key_eval = eval_key(seed)
    greedy = play_trained(env, mcfg, params, key_eval, eval_episodes, greedy=True)
    sampled = play_trained(env, mcfg, params, key_eval, eval_episodes, greedy=False)
    scripted = kt.scripted_episodes(env, key_eval, eval_episodes)
    seat0 = lambda s: kt.nav_at_value(env, s)[:, 0]  # noqa: E731
    out = k1_verdict(seat0(greedy), seat0(sampled), seat0(scripted), share)
    out.update(
        iterations=iterations,
        env_steps=iterations * n_envs * rollout_len,
        train_seconds=round(train_s, 1),
        trained_fees=float(ins.snapshot(env.cfg, greedy).fees_paid[:, 0].mean()),
        sampled_fees=float(ins.snapshot(env.cfg, sampled).fees_paid[:, 0].mean()),
        curve=curve,
    )
    return out


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--iterations", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--eval-episodes", type=int, required=True)
    p.add_argument(
        "--agents",
        type=int,
        default=None,
        help="the market's agents (default: jax_research_ppo.market.num_of_agents)",
    )
    p.add_argument("--out", type=str, required=True)
    a = p.parse_args(argv)
    res = k1_check(
        continuousDoubleAuctionEnv(env_config(a.agents)), a.iterations, a.seed, a.eval_episodes
    )
    res["device"] = str(jax.devices()[0])
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "curve"}, indent=2))


if __name__ == "__main__":
    main()
