"""Stage 2 on the JAX trainer (Phase 7h): `cda_selfplay/stage2.py` and `scripts/stage2.py`.

A population seed trains every learning seat with one shared network (the research market's loop: `research_ppo` settings on the Phase 5 rollout and update) through the
fixed curriculum, then plays fresh episodes of the last phase, greedy, with the random seats' order probability at zero, and measures them. `judge` applies the plan's six
criteria across the seeds. Runs resume on their own: a seed checkpoints at every evaluation, a finished seed writes `result.json` and is skipped on the next start.

The plan and the curriculum are `config/tunable_constants.json` -> `jax_stage2` (rule 1); `--plan FILE` reads one of the same shape instead.

    python -m gym_continuousDoubleAuction_jax.train.stage2 --out RUN_DIR [--plan FILE]
"""

import argparse
import hashlib
import json
import os
import time
from typing import Any, Dict

import jax
import jax.numpy as jnp
import numpy as np

from .. import config_loader
from ..envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from ..envs.research import signals as sg
from . import gae, ppo, research_ppo, rollout, trainer, update
from . import instruments as ins
from .model import action_dist as ad
from .model import model_handler as mh

PLAN_KEYS = (
    "seeds",
    "seeds_required",
    "phases",
    "eval_every",
    "eval_episodes",
    "advance_after",
    "completion_target",
    "max_early_phase_iterations",
    "final_phase_iterations",
    "final_eval_episodes",
    "criteria",
)
CRITERIA_KEYS = ("target_completion", "trade_floor", "census_presence")

# ---------------------------------------------------------------------------
# The plan, the curriculum and the market
# ---------------------------------------------------------------------------


def _plain(group):
    return {k: v for k, v in group.items() if not k.startswith("_")}


def validate_plan(raw: dict) -> dict:
    """The plan's keys, refusing a missing or unknown one by name, and the phases' and criteria's."""
    plan = _plain(raw)
    if set(plan) != set(PLAN_KEYS):
        raise KeyError(f"plan: keys must be {sorted(PLAN_KEYS)}, got {sorted(plan)}")
    if set(plan["criteria"]) != set(CRITERIA_KEYS):
        raise KeyError(
            f"plan criteria: keys must be {sorted(CRITERIA_KEYS)}, got {sorted(plan['criteria'])}"
        )
    if not plan["phases"]:
        raise ValueError("plan: at least one phase")
    for ph in plan["phases"]:
        extra = set(ph) - {"name", "market", "research"}
        if "name" not in ph or extra:
            raise KeyError(f"plan phase {ph.get('name')!r}: keys are name, market, research")
    return plan


def load_plan(path: str | None = None) -> dict:
    """Stage 2's plan: `jax_stage2` of the config, or the JSON file `path` of the same shape."""
    if path is None:
        return validate_plan(config_loader.constants("jax_stage2"))
    with open(path, encoding="utf-8") as fh:
        return validate_plan(json.load(fh))


def plan_digest(plan: dict) -> str:
    """The sha-256 of the plan as canonical JSON (what a run logs, as the research runner logs its plan file's)."""
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def env_config(phase=None, num_agents=None, random_order_prob_max=None, **market_settings) -> dict:
    """The Stage 2 market of a curriculum `phase` (a dict of `plan['phases']`; None is the market with nothing changed): the research market's settings
    (`jax_research_ppo.market`) with the overlays of the research market (value, signals, need, reward, action, random seats, the record), then the phase's
    `market` keys and `research` settings laid over them. `random_order_prob_max` replaces the random seats' (the final evaluation's 0), and any other keyword replaces an env-config key last (a smaller market for a test)."""
    market = dict(research_ppo.settings()["market"])
    overlays: Dict[str, Dict[str, Any]] = {
        n: {} for n in ("value", "signals", "need", "reward", "action", "seats")
    }
    overlays["instruments"] = {}
    if num_agents is not None:
        market["num_of_agents"] = num_agents
    if phase is not None:
        market.update(phase.get("market", {}))
        for name, settings in phase.get("research", {}).items():
            overlays[name] = {**overlays.get(name, {}), **settings}
    if random_order_prob_max is not None:
        overlays["seats"] = {**overlays["seats"], "random_order_prob_max": random_order_prob_max}
    market.update(market_settings)
    return {**market, "research": overlays}


def make_env(phase=None, **kw):
    return continuousDoubleAuctionEnv(env_config(phase, **kw))


# ---------------------------------------------------------------------------
# Playing and the evaluation's measures
# ---------------------------------------------------------------------------


def play(env, mcfg, params, key, n_env: int, greedy: bool = True, baseline: bool = False):
    """The `Episode` of `n_env` whole episodes of the market: every learning seat plays the network `params` (its most likely action if `greedy`, else a sample),
    or acts at random if `baseline` (the census baseline); the random seats are the market's."""
    cfg = env.cfg
    a = cfg.action
    k0, k1 = jax.random.split(key)
    states, obs, _ = env.reset_batch(jax.random.split(k0, n_env))

    def one(carry, k):
        states, obs = carry
        k_act, k_step = jax.random.split(k)
        if baseline:
            heads = rollout.random_action(k_act, obs, mcfg, a.size_low, a.size_high)
        else:
            logits, _ = mh.forward(mcfg, params, obs)
            heads = ad.mode(logits, mcfg.heads) if greedy else ad.sample(k_act, logits, mcfg.heads)
        # no auto-reset (`step_batch` has one): the final state is the episode's
        step = jax.vmap(env.step)
        states, out = step(states, env.action_from(heads), jax.random.split(k_step, n_env))
        return (states, out.obs), None

    run = jax.jit(
        lambda s, o, k: jax.lax.scan(one, (s, o), jax.random.split(k, cfg.max_step))[0][0]
    )
    return ins.snapshot(cfg, run(states, obs, k1))


def target_metrics(ep, cen: ins.Census, learning_seats: int):
    """(mean completion, mean taker cost) over the learning seats that hold a target and take part; nan if none does."""
    L = learning_seats
    has = np.asarray(ep.has_target) & np.asarray(ep.active)[..., :L]
    comp = np.where(has, np.nan_to_num(cen.completion[..., :L], nan=0.0), np.nan)
    slip = np.where(has, np.asarray(ep.rec.slip)[..., :L], np.nan)
    if not np.any(has):
        return float("nan"), float("nan")
    return float(np.nanmean(comp)), float(np.nanmean(slip))


def quick_eval(ep, learning_seats: int) -> dict:
    """The curriculum's learning target on finished episodes: the trade floor met and need-driven completion."""
    _, floor_ok = ins.trade_floor(ep, learning_seats)
    completion, cost = target_metrics(ep, ins.census(ep, learning_seats), learning_seats)
    return {"floor_ok": float(np.mean(floor_ok)), "completion": completion, "cost": cost}


def strict_cells(ep, cen: ins.Census) -> np.ndarray:
    """Census cells with the maker rule of the plan: spread capture above the maker fee.

    Random quoting already meets the Stage 0 maker thresholds, so a maker must capture more per contract than its own maker fee. A seat that only met the loose maker
    rule falls through to the next cell it qualifies for."""
    fee = np.asarray(ep.maker_fee)
    cell = np.array(cen.cell)
    was_maker = cell == ins.MAKER
    real_maker = was_maker & (cen.spread_capture > fee)
    fallback = np.where(
        cen.alignment >= 0.2,
        ins.INFORMED,
        np.where(np.nan_to_num(cen.completion, nan=0.0) >= 0.95, ins.EXECUTOR, ins.OTHER),
    )
    return np.where(was_maker & ~real_maker, fallback, cell)


def presence(ep, learning_seats: int, cells: np.ndarray) -> dict:
    """The share of markets with each named cell among the learning seats. Informed takers are counted only in markets with a high-signal seat, executors only
    in markets with a seat holding a target."""
    c = cells[:, :learning_seats]
    high = np.any(np.asarray(ep.quality) == sg.HIGH, axis=1)
    tgt = np.any(np.asarray(ep.has_target), axis=1)

    def share(code, among):
        hit = np.any(c == code, axis=1)
        return float(np.mean(hit[among])) if np.any(among) else float("nan")

    return {
        "maker": share(ins.MAKER, np.ones(c.shape[0], bool)),
        "informed": share(ins.INFORMED, high),
        "executor": share(ins.EXECUTOR, tgt),
    }


def final_measures(ep, learning_seats: int) -> dict:
    """Stage 2's measurements of one population's finished evaluation episodes (a batch)."""
    ins.check_accounting(ep)
    ins.check_positions(ep)
    L, n = learning_seats, np.asarray(ep.t).shape[0]
    cen = ins.census(ep, L)
    cells = strict_cells(ep, cen)
    completion, cost = target_metrics(ep, cen, L)
    rate, floor_ok = ins.trade_floor(ep, L)
    facts = [ins.market_facts(jax.tree_util.tree_map(lambda x, i=i: x[i], ep)) for i in range(n)]
    med = {k: float(np.nanmedian([f[k] for f in facts])) for k in ins.bands()}
    navs = (np.asarray(ep.cash) + np.asarray(ep.pos) * np.asarray(ep.value)[..., None])[:, :L]
    high = np.asarray(ep.quality) == sg.HIGH
    abs_pos = np.abs(np.asarray(ep.pos)[:, :L]) / np.asarray(ep.cap)[:, :L]
    return {
        "completion": completion,
        "cost": cost,
        "max_abs_position_over_cap": float(abs_pos.max()),
        "mean_abs_end_position_over_cap": float(abs_pos.mean()),
        "trade_floor_median_rate": float(np.median(rate)),
        "trade_floor_share_met": float(np.mean(floor_ok)),
        "facts_median": med,
        "facts_in_band": ins.facts_in_bands(med),
        "presence": presence(ep, L, cells),
        "cell_share": {
            name: float(np.mean(cells[:, :L] == code)) for code, name in ins.CELL_NAMES.items()
        },
        "informed_pnl_mean": float(navs[high].mean()) if high.any() else float("nan"),
        "learner_pnl_mean": float(navs.mean()),
    }


def random_baseline(env, mcfg, key, n) -> dict:
    """The presence measurements of a population acting at random (the census baseline)."""
    ep = play(env, mcfg, None, key, n, baseline=True)
    L = env.cfg.n_agents
    return {"presence": presence(ep, L, strict_cells(ep, ins.census(ep, L)))}


# ---------------------------------------------------------------------------
# Training: one shared network in every learning seat
# ---------------------------------------------------------------------------


def shared_batch(cfg: ppo.PPOConfig, traj) -> ppo.Batch:
    """The PPO batch of the one network playing every learning seat: value targets and advantages per seat, the advantages standardised over all reported transitions,
    every seat's samples flattened together."""
    targets, adv = gae.value_targets(
        traj.value, traj.next_value, traj.reward, traj.terminated, traj.truncated,
        cfg.gamma, cfg.lambda_,
    )  # fmt: skip
    mask = traj.reported
    adv = gae.standardize(adv, mask, cfg.adv_std_floor)
    flat = lambda x: x.reshape((-1,) + x.shape[3:])  # noqa: E731
    return ppo.Batch(
        flat(traj.obs), {k: flat(v) for k, v in traj.actions.items()}, flat(traj.logp),
        flat(traj.logits), flat(adv), flat(targets), flat(mask),
    )  # fmt: skip


def iterate(env, mcfg, pcfg, tx, state: trainer.TrainState, n_steps: int):
    """One iteration: `n_steps` per environment with the network in every learning seat, then its update. Returns (TrainState, reward per reported step, entropy)."""
    key, k_roll, k_upd = jax.random.split(state.key, 3)
    stack = trainer.stack_params(state.modules, None)
    states, obs, seating, traj = rollout.collect(
        env, mcfg, stack, state.states, state.obs, state.seating, k_roll, n_steps
    )
    env_steps = state.env_steps + obs.shape[0] * n_steps
    module, m = update.update_module(
        pcfg, mcfg, tx, state.modules[0], shared_batch(pcfg, traj), k_upd, env_steps
    )
    reported = traj.reported
    reward = jnp.sum(jnp.where(reported, traj.reward, 0.0)) / jnp.maximum(reported.sum(), 1)
    new = trainer.TrainState((module,), None, states, obs, seating, env_steps, key)
    return new, reward, m["entropy"]


def _pcfg(env, plan_ppo=None, n_envs=None, rollout_len=None):
    """(environments, steps an iteration, PPOConfig) of the research settings; `n_envs` and `rollout_len` replace theirs."""
    g = research_ppo.settings()
    n_envs, t = int(n_envs or g["n_envs"]), int(rollout_len or g["rollout_len"])
    return n_envs, t, research_ppo.ppo_config(n_envs * t * env.cfg.n_agents, **(plan_ppo or {}))


def init_state(env, mcfg, pcfg, tx, key, n_envs):
    seating = rollout.constant_seating(n_envs, [0] * env.cfg.n_agents)
    return trainer.init(env, mcfg, pcfg, tx, key, 1, seating=seating, n_envs=n_envs)


# --- checkpoints: plain arrays (.npz) plus a JSON sidecar, no pickle ----------------------


def _leaves(tree):
    return [np.asarray(x) for x in jax.tree_util.tree_leaves(tree)]


def save_ckpt(path: str, ck: dict) -> None:
    """The network and optimizer trees are stored as flat leaf lists; their structure is rebuilt from a fresh `init` when loading."""
    arrays = {}
    for name in ("params", "opt_state"):
        if ck[name] is not None:
            for i, leaf in enumerate(_leaves(ck[name])):
                arrays[f"{name}_{i}"] = leaf
    arrays["key"] = np.asarray(ck["key"])
    tmp = path + ".tmp.npz"
    np.savez(tmp, **arrays)
    os.replace(tmp, path + ".npz")
    meta = {k: v for k, v in ck.items() if k not in ("params", "opt_state", "key")}
    meta["has_params"] = ck["params"] is not None
    with open(path + ".json.tmp", "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    os.replace(path + ".json.tmp", path + ".json")


def load_ckpt(path: str, params_like, opt_like) -> dict:
    with open(path + ".json", encoding="utf-8") as fh:
        ck = json.load(fh)
    data = np.load(path + ".npz", allow_pickle=False)
    ck["key"] = data["key"]
    for name, like in (("params", params_like), ("opt_state", opt_like)):
        if ck["has_params"]:
            leaves = [data[f"{name}_{i}"] for i in range(len(jax.tree_util.tree_leaves(like)))]
            ck[name] = jax.tree_util.tree_unflatten(jax.tree_util.tree_structure(like), leaves)
        else:
            ck[name] = None
    return ck


def _to_np(tree):
    return jax.tree_util.tree_map(np.asarray, tree)


def _to_jnp(tree):
    return jax.tree_util.tree_map(jnp.asarray, tree)


def _fresh_checkpoint(seed: int) -> dict:
    return {
        "iteration": 0, "phase": 0, "phase_iter": 0, "streak": 0, "params": None,
        "opt_state": None, "key": np.asarray(jax.random.PRNGKey(seed)), "history": [],
        "stalled": False,
    }  # fmt: skip


def train_seed(
    seed: int, out_dir: str, plan: dict, log=print, ppo_overrides=None, n_envs=None, rollout_len=None, market=None,
) -> dict:  # fmt: skip
    """Train and evaluate one population seed; resumable; returns its result. `ppo_overrides` replace PPO settings, `n_envs`, `rollout_len` and `market` (env-config keys) the research
    market's (a smaller run for a test)."""
    market = market or {}
    seed_dir = os.path.join(out_dir, f"seed_{seed}")
    os.makedirs(seed_dir, exist_ok=True)
    result_path = os.path.join(seed_dir, "result.json")
    if os.path.exists(result_path):
        with open(result_path, encoding="utf-8") as fh:
            return json.load(fh)
    phases = plan["phases"]
    ckpt_path = os.path.join(seed_dir, "ckpt")
    tx = None
    if os.path.exists(ckpt_path + ".json"):
        env = make_env(phases[0], **market)
        mcfg = research_ppo.model_config(env)
        n_envs, _, pcfg = _pcfg(env, ppo_overrides, n_envs, rollout_len)
        tx = ppo.optimizer(pcfg)
        like = init_state(env, mcfg, pcfg, tx, jax.random.PRNGKey(0), n_envs).modules[0]
        ck = load_ckpt(ckpt_path, like.params, like.opt_state)
        log({"seed": seed, "resumed_at_iteration": ck["iteration"], "phase": ck["phase"]})
    else:
        ck = _fresh_checkpoint(seed)
    t0 = time.perf_counter()
    while ck["phase"] < len(phases) and not ck["stalled"]:
        p = ck["phase"]
        last = p == len(phases) - 1
        env = make_env(phases[p], **market)
        mcfg = research_ppo.model_config(env)
        n_envs, t_len, pcfg = _pcfg(env, ppo_overrides, n_envs, rollout_len)
        tx = ppo.optimizer(pcfg)
        L = env.cfg.n_agents
        key = jnp.asarray(ck["key"])
        key, k_init = jax.random.split(key)
        r = init_state(env, mcfg, pcfg, tx, k_init, n_envs)
        if ck["params"] is not None:
            m0 = r.modules[0]
            module = m0._replace(params=_to_jnp(ck["params"]), opt_state=_to_jnp(ck["opt_state"]))
            r = r._replace(modules=(module,))
        r = r._replace(key=key)
        step = jax.jit(
            lambda s, env=env, mcfg=mcfg, pcfg=pcfg, tx=tx, n=t_len: iterate(
                env, mcfg, pcfg, tx, s, n
            )
        )
        limit = plan["final_phase_iterations"] if last else plan["max_early_phase_iterations"]
        while ck["phase_iter"] < limit:
            r, reward, entropy = step(r)
            ck["iteration"] += 1
            ck["phase_iter"] += 1
            if ck["phase_iter"] % plan["eval_every"] == 0 or ck["phase_iter"] == limit:
                ek = jax.random.fold_in(jax.random.PRNGKey(seed), ck["iteration"])
                ep = play(env, mcfg, r.modules[0].params, ek, plan["eval_episodes"])
                q = quick_eval(ep, L)
                met = (
                    q["floor_ok"] >= 1.0
                    and np.nan_to_num(q["completion"]) >= plan["completion_target"]
                )
                ck["streak"] = ck["streak"] + 1 if met else 0
                row = {
                    "seed": seed,
                    "phase": phases[p]["name"],
                    "iteration": ck["iteration"],
                    "phase_iteration": ck["phase_iter"],
                    "reward": float(reward),
                    "entropy": float(entropy),
                    **q,
                    "streak": ck["streak"],
                    "seconds": round(time.perf_counter() - t0, 1),
                }
                ck["history"].append(row)
                log(row)
                ck["params"] = _to_np(r.modules[0].params)
                ck["opt_state"] = _to_np(r.modules[0].opt_state)
                ck["key"] = np.asarray(r.key)
                save_ckpt(ckpt_path, ck)
                if not last and ck["streak"] >= plan["advance_after"]:
                    break
        if not last and ck["streak"] < plan["advance_after"]:
            ck["stalled"] = True
            break
        ck["phase"] += 1
        ck["phase_iter"] = 0
        ck["streak"] = 0
        ck["params"] = _to_np(r.modules[0].params)
        ck["opt_state"] = _to_np(r.modules[0].opt_state)
        ck["key"] = np.asarray(r.key)
        save_ckpt(ckpt_path, ck)
    result = {
        "seed": seed,
        "stalled": ck["stalled"],
        "iterations": ck["iteration"],
        "phase_reached": phases[min(ck["phase"], len(phases) - 1)]["name"],
        "history": ck["history"],
    }
    if not ck["stalled"]:
        env_eval = make_env(phases[-1], random_order_prob_max=0.0, **market)
        mcfg = research_ppo.model_config(env_eval)
        ek = jax.random.PRNGKey(1_000_000 + seed)
        ep = play(env_eval, mcfg, _to_jnp(ck["params"]), ek, plan["final_eval_episodes"])
        result["final"] = final_measures(ep, env_eval.cfg.n_agents)
        cost = [h["cost"] for h in ck["history"] if h["phase"] == phases[-1]["name"]]
        result["cost_first_last"] = [cost[0], cost[-1]] if cost else None
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    return result


# ---------------------------------------------------------------------------
# Judging
# ---------------------------------------------------------------------------

#: Stage 2's criteria; thresholds come from the plan.
CRITERIA = (
    "target_completion",
    "cost_falling",
    "inventories_bounded",
    "trade_floor",
    "stylized_facts",
    "census",
)


def seed_criteria(res: dict, plan: dict) -> dict:
    """Each Stage 2 criterion for one seed."""
    if res.get("stalled") or "final" not in res:
        return {k: False for k in CRITERIA}
    f = res["final"]
    c = plan["criteria"]
    first, last = res["cost_first_last"] or [np.nan, np.nan]
    pres = f["presence"]
    return {
        "target_completion": bool(np.nan_to_num(f["completion"]) >= c["target_completion"]),
        "cost_falling": bool(np.isfinite(first) and np.isfinite(last) and last < first),
        "inventories_bounded": bool(f["max_abs_position_over_cap"] <= 1.0),
        "trade_floor": bool(f["trade_floor_median_rate"] >= c["trade_floor"]),
        "stylized_facts": bool(all(f["facts_in_band"].values())),
        "census": bool(
            all(
                np.nan_to_num(pres[k]) >= c["census_presence"]
                for k in ("maker", "informed", "executor")
            )
        ),
    }


def judge(results: list, plan: dict) -> dict:
    per_seed = [seed_criteria(r, plan) for r in results]
    need = plan["seeds_required"]
    out = {}
    for k in CRITERIA:
        n = sum(int(p[k]) for p in per_seed)
        out[k] = {"seeds_passed": n, "passed": n >= need}
    return {"criteria": out, "passed": all(v["passed"] for v in out.values()), "per_seed": per_seed}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=str, required=True)
    p.add_argument("--plan", type=str, default=None, help="a plan file (default: jax_stage2)")
    a = p.parse_args(argv)
    plan = load_plan(a.plan)
    digest = plan_digest(plan)
    os.makedirs(a.out, exist_ok=True)
    log_path = os.path.join(a.out, "progress.jsonl")

    def log(row):
        print(json.dumps(row), flush=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    log({"plan_sha256": digest, "device": str(jax.devices()[0])})
    results = [train_seed(s, a.out, plan, log) for s in plan["seeds"]]
    env_eval = make_env(plan["phases"][-1], random_order_prob_max=0.0)
    baseline = random_baseline(
        env_eval, research_ppo.model_config(env_eval), jax.random.PRNGKey(2_000_000),
        plan["final_eval_episodes"],
    )  # fmt: skip
    verdict = judge(results, plan)
    summary = {
        "plan_sha256": digest,
        "verdict": verdict,
        "random_baseline": baseline,
        "seeds": [{k: v for k, v in r.items() if k != "history"} for r in results],
    }
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    log(
        {
            "done": True,
            "passed": verdict["passed"],
            "criteria": {k: v["seeds_passed"] for k, v in verdict["criteria"].items()},
        }
    )


if __name__ == "__main__":
    main()
