"""Stage 1 of the pure-RL roadmap (design review §11, Phase A item 3 and Phase B's first stage).

Huan's choice of 13 Dec 2026 ("Build them"): build Phase A (the fixes and the reward check) and
stage 1, test it, and ask before anything runs on his PC. docs/stage1.md has the design, the
decision log and the PC runbook; this module is the code.

**Question.** Can PPO from scratch learn to trade on the hidden value at all, in the easiest
market that still has one, once the reward reaches it on the step it trades and the action
space and inputs stop hiding the problem? Every L0 arm so far collapsed to about one trade an
episode, in harder markets, so there is no point climbing the curriculum until this works.

**Market.** The panel's dial market (`arms.training_market`) with the informed traders 16
steps late instead of 4, so a mispricing lasts four times as long; the protocol's order sizes and
16-print tape; the two trained seats against the env's background traders only (market makers,
noise traders, the informed trader): the two other seats are `idle`.

**Arms** (`ARMS`):

- `S1`: Phase A on: the reward at the fundamental with the ramped order charge
  (`l0/fundreward.py`; gym-CDA's own charges off), pass / buy / sell only (`l0/takeonly.py`), the
  position in lots and the time left as inputs (`l0/posscale.py`), the mirror loss
  (`l0/mirror.py`), the head log (`l0/headlog.py`).
- `S1c`, the control: the same market, seats and log, with the reward the D arms trained on
  (gym-CDA's mark-to-market reward and its default charges, settlement at the end) and none of
  the other fixes. `rsi_fundreward` runs in log-only mode.

Both: 1M env steps per seed, seeds 0-2, `long_explore`, checked every 100k steps by the stop
rule. The run's settings, rules and their hash are in `plan.json` (`plan`).

**Stop rule** (`stop_rule`): from 300k steps on, a seed whose trained seats averaged fewer than
2 trades an episode over their last 50 episodes while the category head's entropy is below 0.05
nats has collapsed, and stops there.

**Pass rule** (`judge`), per seed of `S1`, all four:

1. the policy leans the way the market then goes: `rsi_headlog_lean_move` >= 0.2 (mean of the
   two modules over the last 5 iterations);
2. its position follows the mispricing: the per-episode correlation of position with gap,
   averaged over the trained seats' last 100 episodes, >= 0.2;
3. it trades: >= 10 trades an episode in the evaluation below;
4. it has an edge over passing: in 64 evaluation episodes per module (the final checkpoint, both
   modules, against three idle seats, the protocol's sampled actions), the mean return at
   settlement is above 0 (an idle seat's exactly) with one-sided p < 0.05.

Stage 1 passes if at least 2 of the 3 seeds pass. The control is reported beside it.

**Reward check** (`reward_check`, run first): in the same market against three idle seats, the
training reward summed over an episode (full order charge) must equal each seat's return at
settlement less that charge, episode by episode; the seat that reads the hidden value (oracle)
must earn more than idle, and idle more than a seat that trades at random, each paired by
episode seed with one-sided p < 0.05. Training refuses to start until it passes. The predictor
plays too, as information only: its ridge model was fitted against the panel's opponents and
noise seats, and against three idle seats it loses money even at the panel's lag 4 (13 Dec 2026,
32 episodes: -0.09% at threshold 2), so it cannot rank the reward here (docs/stage1.md).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.l0 import arms

#: The informed traders' delay in stage 1 (the panel's dial markets use 4).
LAG = 16
REGIME = f"stage1_lag{LAG}"
#: The plan's budget, checking interval and seeds.
STEPS = 1_000_000
CHUNK = 100_000
SEEDS = (0, 1, 2)
AGENTS, TRAINED, MAX_STEP = arms.AGENTS, arms.TRAINED, arms.MAX_STEP

#: The stop rule.
STOP_FROM = 300_000
STOP_EPISODES = 50
STOP_TRADES = 2.0
STOP_ENTROPY = 0.05
#: The pass rule.
PASS_LEAN_MOVE = 0.2
PASS_POS_GAP = 0.2
PASS_TRADES = 10.0
PASS_ALPHA = 0.05
PASS_SEEDS = 2
LEARNER_ROWS = 5
EPISODE_ROWS = 100
EVAL_EPISODES = 64
EVAL_SEED = 20261213
#: The reward check.
CHECK_EPISODES = 32
CHECK_SEED = 20261214
#: Repo-relative (the plan records it so); read from the repo, whatever folder the run is in.
PREDICTOR_MODEL = os.path.join("docs", "results", "v6_20261212", "c1", "model_c1.json")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK_SEATS = {
    "oracle": {"kind": "oracle", "params": {"threshold": 1.0, "contracts": 5}},
    "predictor": {"kind": "predictor", "params": {"threshold": 2.0, "contracts": 5}},
    "idle": {"kind": "idle"},
    "random": {"kind": "random"},
}
#: The seats played, and the ranking the check requires (each step one-sided p < CHECK_ALPHA).
CHECK_PLAYED = ("oracle", "predictor", "idle", "random")
CHECK_ORDER = ("oracle", "idle", "random")
CHECK_ALPHA = 0.05
CHECK_TOLERANCE = 1e-9

#: gym-CDA's reward charges, all off under `S1` (the order charge is `rsi_fundreward`'s).
CHARGES_OFF: Dict[str, Any] = {
    "order_penalty": 0.0,
    "trade_penalty": 0.0,
    "drawdown_penalty": 0.0,
    "passive_bonus": 0.0,
    "loss_multiplier": 1.0,
    "dead_action_penalty": 0.0,
}

ARMS: Dict[str, Dict[str, Any]] = {
    "S1": {
        "phase_a": True,
        "note": "Phase A: reward at the fundamental with the ramped order charge, pass/buy/sell "
        "only, position in lots and time left as inputs, mirror loss, head log",
    },
    "S1c": {
        "phase_a": False,
        "note": "control: the D arms' reward (mark to market, gym-CDA's default charges) and "
        "none of the other fixes; the same market, seats and log",
    },
}

PLAN_FILE = "plan.json"
CHECK_FILE = "reward_check.json"
EVAL_FILE = "evaluation.json"
SUMMARY_FILE = "summary.json"
REPORT_FILE = "report.md"
STATE_FILE = "curriculum_state.json"
CONFIG_FILE = "train_overrides.json"
STATUS_FILE = "status.json"
EPISODES_DIR = "episodes"


# --------------------------------------------------------------------------- the market


def market() -> Dict[str, Any]:
    """Stage 1's env keys: the dial market with the informed traders `LAG` steps late."""
    return arms.merge(
        arms.training_market(), {"exogenous": {"informed_traders": {"lag_steps": LAG}}}
    )


def env_config(agents: int = AGENTS) -> Dict[str, Any]:
    """The evaluator protocol's env in stage 1's market (for the reward check and evaluation)."""
    cfg = arms.merge(arms.PROTOCOL_ENV, market())
    cfg["num_of_agents"] = int(agents)
    return cfg


def curriculum_state(path: str) -> Dict[str, Any]:
    """The `rsi_curriculum` state: stage 1's market, `idle` in every opponent seat."""
    from cda_rsi.curriculum import state as state_mod

    st = state_mod.initial(REGIME)
    st["population"] = [state_mod.scripted_member({"name": "idle", "kind": "idle"})]
    st["opponent_mix"] = [{"member": "idle", "weight": 1.0}]
    st["regimes"] = [{"name": REGIME, "env": market(), "weight": 1.0}]
    state_mod.write(st, path)
    return st


def _enable(over: Dict[str, Any], name: str, settings: Dict[str, Any]) -> None:
    enabled = list(over.get("extensions_enabled", []))
    if name not in enabled:
        enabled.append(name)
    over["extensions_enabled"] = enabled
    over.setdefault("extension_settings", {})[name] = dict(settings)


def overrides(
    arm: str,
    seed_dir: str,
    trained: int = TRAINED,
    speed: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """The gym-CDA config overrides of one seed of `arm` (writes its curriculum state)."""
    from cda_rsi.l0 import fundreward, headlog, mirror, posscale, takeonly

    if arm not in ARMS:
        raise ValueError(f"unknown stage 1 arm {arm!r}; known: {sorted(ARMS)}")
    phase_a = bool(ARMS[arm]["phase_a"])
    over = dict(arms.EXO)
    for part in ("small_orders", "trade_tape", "long_explore"):
        over = arms.merge(over, arms.PARTS[part])
    over = arms.merge(over, market())
    if phase_a:
        over.update(CHARGES_OFF)
    state_path = os.path.abspath(os.path.join(seed_dir, STATE_FILE))
    curriculum_state(state_path)
    _enable(over, "rsi_curriculum", {"state_file": state_path, "trained_seats": int(trained)})
    fr = dict(fundreward.DEFAULTS)
    fr.update(
        trained_seats=int(trained),
        episode_log=os.path.abspath(os.path.join(seed_dir, EPISODES_DIR)),
        replace_reward=phase_a,
    )
    _enable(over, fundreward.NAME, fr)
    _enable(over, headlog.NAME, headlog.DEFAULTS)
    if phase_a:
        _enable(over, takeonly.NAME, takeonly.DEFAULTS)
        ps = dict(posscale.DEFAULTS)
        ps["position_scale"] = float(over.get("position_scale", ps["position_scale"]))
        _enable(over, posscale.NAME, ps)
        mi = dict(mirror.DEFAULTS)
        mi["prints"] = int(arms.PROTOCOL_ENV["trade_history"])
        _enable(over, mirror.NAME, mi)
    over.update({"chkpt_freq": 1, "chkpt_keep": 3})
    if speed:
        over = arms.merge(over, dict(speed))
    return over


def write_config(arm: str, seed_dir: str, speed=None, trained: int = TRAINED) -> str:
    os.makedirs(seed_dir, exist_ok=True)
    over = overrides(arm, seed_dir, trained, speed)
    path = os.path.join(seed_dir, CONFIG_FILE)
    with open(path, "w") as fh:
        json.dump({"_note": f"cda_rsi.stage1 arm {arm}", "overrides": over}, fh, indent=2)
    return path


# --------------------------------------------------------------------------- the plan


def _digest() -> str:
    from cda_rsi.evaluator import freeze

    return freeze.digest(freeze.current())


def plan_body() -> Dict[str, Any]:
    """Every setting and rule of the run, as pre-registered."""
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.l0 import fundreward, headlog, mirror, posscale

    return {
        "version": 1,
        "experiment": "stage1",
        "question": "can PPO from scratch learn to trade on the hidden value in the easiest "
        "market that has one, with Phase A's fixes on",
        "hypothesis": "S1 passes the pass rule on at least 2 of 3 seeds; S1c, the D arms' "
        "recipe in the same market, does not",
        "market": {"regime": REGIME, "env": market(), "opponents": "idle in the 2 other seats"},
        "arms": {k: v["note"] for k, v in ARMS.items()},
        "settings": {
            "rsi_fundreward": {
                k: v for k, v in fundreward.DEFAULTS.items() if k not in ("episode_log",)
            },
            "rsi_posscale": dict(posscale.DEFAULTS),
            "rsi_mirror": dict(mirror.DEFAULTS),
            "rsi_headlog": dict(headlog.DEFAULTS),
            "charges_off_in_S1": dict(CHARGES_OFF),
            "parts": ["small_orders", "trade_tape", "long_explore"],
        },
        "budget": {"env_steps": STEPS, "check_every": CHUNK, "seeds": list(SEEDS)},
        "tier": {"agents": AGENTS, "trained": TRAINED, "max_step": MAX_STEP},
        "stop_rule": f"from {STOP_FROM} env steps, stop a seed whose trained seats averaged "
        f"< {STOP_TRADES} trades an episode over their last {STOP_EPISODES} episodes while "
        f"the category entropy (mean of the modules, newest iteration) is < {STOP_ENTROPY}",
        "pass_rule": {
            "lean_move": f">= {PASS_LEAN_MOVE}, mean of the modules over the last "
            f"{LEARNER_ROWS} iterations",
            "pos_gap": f">= {PASS_POS_GAP}, mean per-episode corr(position, gap) over the "
            f"trained seats' last {EPISODE_ROWS} episodes",
            "trades": f">= {PASS_TRADES} trades an episode in the evaluation",
            "edge": f"evaluation mean return at settlement > 0 with one-sided p < {PASS_ALPHA}",
            "evaluation": f"final checkpoint, both modules, {EVAL_EPISODES} episodes each "
            f"from seed {EVAL_SEED}, against 3 idle seats, sampled actions",
            "stage": f"S1 passes on >= {PASS_SEEDS} of {len(SEEDS)} seeds",
        },
        "reward_check": {
            "episodes": CHECK_EPISODES,
            "seed": CHECK_SEED,
            "seats": CHECK_SEATS,
            "predictor_model": PREDICTOR_MODEL.replace(os.sep, "/"),
            "rule": "the training reward (full order charge) ranks "
            + " > ".join(CHECK_ORDER)
            + f", each step paired by episode seed with one-sided p < {CHECK_ALPHA}, and each "
            f"episode's sum equals the return at settlement less the charge within "
            f"{CHECK_TOLERANCE}; predictor played for information only",
        },
        "evaluator_digest": _digest(),
        "panel_version": panel_mod.load_panel()["version"],
        "sealed_test": "not touched",
    }


def plan_sha(body: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def write_plan(out: str) -> Dict[str, Any]:
    body = plan_body()
    plan = {**body, "plan_sha256": plan_sha(body)}
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, PLAN_FILE), "w") as fh:
        json.dump(plan, fh, indent=2)
    return plan


def check_plan(out: str) -> Dict[str, Any]:
    """The run's plan, refused if this code would run it differently."""
    path = os.path.join(out, PLAN_FILE)
    if not os.path.exists(path):
        raise SystemExit(f"{path}: no plan; run `python -m cda_rsi.stage1 plan --out {out}`")
    with open(path) as fh:
        plan = json.load(fh)
    body = {k: v for k, v in plan.items() if k != "plan_sha256"}
    if plan_sha(body) != plan.get("plan_sha256"):
        raise SystemExit(f"{path}: edited after it was written (its hash does not match)")
    now = plan_body()
    if plan_sha(now) != plan["plan_sha256"]:
        diff = sorted(k for k in set(now) | set(body) if now.get(k) != body.get(k))
        raise SystemExit(f"{path}: this code would run a different plan (changed: {diff})")
    return plan


# --------------------------------------------------------------------------- the reward check


def _init_worker() -> None:
    from cda_rsi.evaluator import panel as panel_mod

    panel_mod._init_worker()


def _check_episode(task: Dict[str, Any]) -> Dict[str, Any]:
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.evaluator.play import final_nav, make_env
    from cda_rsi.l0.fundreward import FundRewardEnv

    env_cfg = task["env"]
    base = make_env(env_cfg)
    wrapped = FundRewardEnv(
        base, {"start": 1.0, "trained_seats": 1, "full_weight": task["full_weight"]}
    )
    seats = [panel_mod.build_policy(s, False) for s in task["seats"]]
    obs, _ = wrapped.reset(seed=task["seed"])
    for i, policy in enumerate(seats):
        policy.reset(int(np.random.SeedSequence([task["seed"], i]).generate_state(1)[0]))
    total, orders = 0.0, 0
    while True:
        actions = {}
        for agent in base.agents:
            i = base.possible_agents.index(agent)
            actions[agent] = seats[i].act(base, i, obs[agent])
        obs, rewards, terminateds, truncateds, infos = wrapped.step(actions)
        agent0 = base.possible_agents[0]
        total += float(rewards.get(agent0, 0.0))
        orders += int((infos.get(agent0) or {}).get("order_step_placed", 0) or 0)
        if terminateds.get("__all__") or truncateds.get("__all__"):
            break
    init = float(base.init_cash)
    ret = (final_nav(base, 0, 0.5) - init) / init
    return {
        "seat": task["name"],
        "seed": task["seed"],
        "reward": total,
        "settled_return": ret,
        "orders": orders,
        "trades": int(base.traders[0].acc.num_trades),
        "mismatch": abs(total - (ret - task["full_weight"] * orders)),
    }


def ranking(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Each neighbouring pair of `CHECK_ORDER`: the higher seat's episode reward less the lower's
    on the same episode seed, mean > 0 with one-sided p < `CHECK_ALPHA` (paired t-test)."""
    by: Dict[str, Dict[int, float]] = {}
    for r in rows:
        by.setdefault(r["seat"], {})[r["seed"]] = float(r["reward"])
    out = []
    for hi, lo in zip(CHECK_ORDER, CHECK_ORDER[1:]):
        seeds = sorted(set(by.get(hi, {})) & set(by.get(lo, {})))
        diff = [by[hi][k] - by[lo][k] for k in seeds]
        mean = float(np.mean(diff)) if diff else None
        p = one_sided_p(diff)
        ok = mean is not None and mean > 0 and p is not None and p < CHECK_ALPHA
        out.append({"higher": hi, "lower": lo, "mean_diff": mean, "p": p, "pass": ok})
    return out


def reward_check(
    out: str,
    episodes: int = CHECK_EPISODES,
    workers: int = 4,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Play each check seat against 3 idle seats; write and return `reward_check.json`."""
    from cda_rsi.l0.fundreward import DEFAULTS as FR

    model = model or os.path.join(REPO, PREDICTOR_MODEL)
    if not os.path.exists(model):
        raise SystemExit(f"the predictor's model {model} is missing (pass --model)")
    tasks = []
    for name in CHECK_PLAYED:
        spec = copy.deepcopy(CHECK_SEATS[name])
        spec["name"] = name
        if name == "predictor":
            spec["params"]["model"] = os.path.abspath(model)
        seats = [spec] + [{"kind": "idle", "name": "idle"}] * (AGENTS - 1)
        for e in range(int(episodes)):
            tasks.append(
                {
                    "name": name,
                    "env": env_config(),
                    "seats": seats,
                    "seed": CHECK_SEED + e,
                    "full_weight": float(FR["full_weight"]),
                }
            )
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as pool:
            rows = list(pool.map(_check_episode, tasks))
    else:
        rows = [_check_episode(t) for t in tasks]
    seats = {}
    for name in CHECK_PLAYED:
        mine = [r for r in rows if r["seat"] == name]
        seats[name] = {
            "mean_reward": float(np.mean([r["reward"] for r in mine])),
            "sem_reward": float(np.std([r["reward"] for r in mine], ddof=1) / np.sqrt(len(mine))),
            "mean_settled_return": float(np.mean([r["settled_return"] for r in mine])),
            "mean_orders": float(np.mean([r["orders"] for r in mine])),
            "mean_trades": float(np.mean([r["trades"] for r in mine])),
            "max_mismatch": float(max(r["mismatch"] for r in mine)),
        }
    steps = ranking(rows)
    ranked = all(st["pass"] for st in steps)
    consistent = all(s["max_mismatch"] <= CHECK_TOLERANCE for s in seats.values())
    result = {
        "episodes": int(episodes),
        "seed": CHECK_SEED,
        "order": list(CHECK_ORDER),
        "information_only": [n for n in CHECK_PLAYED if n not in CHECK_ORDER],
        "ranking": steps,
        "seats": seats,
        "ranked": ranked,
        "consistent": consistent,
        "passed": bool(ranked and consistent),
        "rows": rows,
    }
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, CHECK_FILE), "w") as fh:
        json.dump(result, fh, indent=2)
    return result


# --------------------------------------------------------------------------- the logs


def learner_rows(seed_dir: str, seed: int) -> List[Dict[str, Any]]:
    """Per iteration: env steps and each module's head-log numbers, from progress.jsonl."""
    path = os.path.join(seed_dir, f"seed{seed}", "progress.jsonl")
    if not os.path.exists(path):
        return []
    rows: Dict[int, Dict[str, Any]] = {}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            it = int(r.get("training_iteration") or 0)
            learners = r.get("learners") or {}
            mods = {}
            for mid, block in learners.items():
                if mid.startswith("__") or not isinstance(block, dict):
                    continue
                vals = {k: block[k] for k in block if str(k).startswith("rsi_")}
                if vals:
                    mods[mid] = vals
            rows[it] = {
                "iteration": it,
                "env_steps": float(r.get("num_env_steps_sampled_lifetime") or 0.0),
                "modules": mods,
            }
    return [rows[k] for k in sorted(rows)]


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def learner_mean(rows: Sequence[Mapping[str, Any]], key: str, last: int) -> Optional[float]:
    """Mean of `key` over the modules and the last `last` iterations that have it."""
    vals = []
    for r in list(rows)[-int(last) :]:
        for block in r["modules"].values():
            v = _num(block.get(key))
            if v is not None:
                vals.append(v)
    return float(np.mean(vals)) if vals else None


def episode_rows(seed_dir: str) -> List[Dict[str, Any]]:
    from cda_rsi.l0.fundreward import read_episodes

    return read_episodes(os.path.join(seed_dir, EPISODES_DIR))


def episode_mean(rows: Sequence[Mapping[str, Any]], key: str, last: int) -> Optional[float]:
    vals = [_num(r.get(key)) for r in list(rows)[-int(last) :]]
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None


def stop_rule(
    env_steps: float, episodes: Sequence[Mapping[str, Any]], learner: Sequence[Mapping[str, Any]]
) -> Optional[str]:
    """`"collapsed"` if the seed meets the stop rule, else None."""
    if env_steps < STOP_FROM:
        return None
    trades = episode_mean(episodes, "trades", STOP_EPISODES)
    entropy = learner_mean(learner, "rsi_headlog_entropy", 1)
    if trades is None or entropy is None:
        return None
    if trades < STOP_TRADES and entropy < STOP_ENTROPY:
        return "collapsed"
    return None


# --------------------------------------------------------------------------- training


def _seed_dir(out: str, arm: str, seed: int) -> str:
    return os.path.join(out, arm, f"seed{seed}")


def read_status(seed_dir: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(seed_dir, STATUS_FILE)
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def _write_status(seed_dir: str, status: Dict[str, Any]) -> None:
    with open(os.path.join(seed_dir, STATUS_FILE), "w") as fh:
        json.dump(status, fh, indent=2)


def train_seed(
    out: str,
    arm: str,
    seed: int,
    steps: int = STEPS,
    chunk: int = CHUNK,
    speed: Optional[Mapping[str, Any]] = None,
    trainer=None,
) -> Dict[str, Any]:
    """Train one seed to `steps`, checking the stop rule every `chunk` steps. Resumable: a seed
    with a status file is done; any other picks up from its last checkpoint."""
    from cda_rsi.learner import budget as budget_mod

    seed_dir = _seed_dir(out, arm, seed)
    done = read_status(seed_dir)
    if done is not None:
        return done
    config = write_config(arm, seed_dir, speed)
    iters = arms.iterations(chunk)
    tier = {"agents": AGENTS, "max_step": MAX_STEP}
    log_path = os.path.join(seed_dir, "train.log")
    run = trainer or budget_mod.train_to_budget
    target = chunk
    while True:
        prog = budget_mod.progress_rows(seed_dir, f"seed{seed}")
        have = prog[-1]["env_steps"] if prog else 0.0
        while target <= have and target < steps:
            target += chunk
        run(
            seed_dir,
            seed,
            config,
            budget_mod.Budget(env_steps=int(min(target, steps))),
            tier,
            TRAINED,
            iters,
            log_path,
        )
        prog = budget_mod.progress_rows(seed_dir, f"seed{seed}")
        have = prog[-1]["env_steps"] if prog else 0.0
        verdict = stop_rule(have, episode_rows(seed_dir), learner_rows(seed_dir, seed))
        if verdict is not None or have >= steps:
            status = {
                "arm": arm,
                "seed": seed,
                "status": verdict or "completed",
                "env_steps": have,
                "iterations": prog[-1]["iteration"] if prog else 0,
                "wall_s": prog[-1]["wall_s"] if prog else 0.0,
                "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            _write_status(seed_dir, status)
            return status
        target += chunk


def train(
    out: str,
    arm: str,
    seeds: Sequence[int] = SEEDS,
    parallel: int = 3,
    cores: Optional[int] = None,
    steps: int = STEPS,
    chunk: int = CHUNK,
    use_speed: bool = True,
) -> List[Dict[str, Any]]:
    from cda_rsi.l0 import speed as speed_mod

    check_plan(out)
    check = _read_json(os.path.join(out, CHECK_FILE))
    if not (check or {}).get("passed"):
        raise SystemExit(
            f"{out}: the reward check has not passed; run `python -m cda_rsi.stage1 reward-check`"
        )
    speed = speed_mod.preset(cores, parallel_runs=parallel) if use_speed else None
    lock = threading.Lock()

    def one(seed):
        started = time.time()
        status = train_seed(out, arm, seed, steps, chunk, speed)
        with lock:
            print(
                f"{arm} seed {seed}: {status['status']} at {status['env_steps']:.0f} steps "
                f"({time.time() - started:.0f}s this call)",
                flush=True,
            )
        return status

    with ThreadPoolExecutor(max_workers=max(1, int(parallel))) as pool:
        return list(pool.map(one, seeds))


# --------------------------------------------------------------------------- evaluation


def _eval_episode(task: Dict[str, Any]) -> Dict[str, Any]:
    from cda_rsi.evaluator import panel as panel_mod

    rec = panel_mod._run_task(task)
    seat = rec["seats"][0]
    return {
        "arm": task["arm"],
        "seed": task["train_seed"],
        "module": task["labels"]["module"],
        "episode_seed": task["seed"],
        "settled_return": seat["nav_return"],
        "marked_return": seat["marked_return"],
        "trades": seat["trades"],
        "final_position": seat["final_position"],
        "pass_fraction": seat["pass_fraction"],
    }


def evaluate(
    out: str,
    arms_: Sequence[str] = tuple(ARMS),
    seeds: Sequence[int] = SEEDS,
    episodes: int = EVAL_EPISODES,
    workers: int = 4,
) -> Dict[str, Any]:
    """Each seed's final checkpoint, both modules, against 3 idle seats in stage 1's market."""
    from cda_rsi import noise_floor

    tasks = []
    for arm in arms_:
        for seed in seeds:
            ckpt = noise_floor.final_checkpoint(_seed_dir(out, arm, seed))
            if ckpt is None:
                continue
            for module in [f"policy_{i}" for i in range(TRAINED)]:
                spec = {
                    "kind": "module",
                    "checkpoint": ckpt,
                    "module_id": module,
                    "name": f"{arm}:seed{seed}:{module}",
                }
                seats = [spec] + [{"kind": "idle", "name": "idle"}] * (AGENTS - 1)
                for e in range(int(episodes)):
                    tasks.append(
                        {
                            "arm": arm,
                            "train_seed": seed,
                            "env": env_config(),
                            "seats": seats,
                            "seed": EVAL_SEED + e,
                            "deterministic": False,
                            "haircut": 0.5,
                            "labels": {"arm": arm, "seed": seed, "module": module},
                        }
                    )
    if workers > 1 and tasks:
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as pool:
            rows = list(pool.map(_eval_episode, tasks))
    else:
        rows = [_eval_episode(t) for t in tasks]
    result = {"episodes": int(episodes), "seed": EVAL_SEED, "rows": rows}
    with open(os.path.join(out, EVAL_FILE), "w") as fh:
        json.dump(result, fh, indent=2)
    return result


# --------------------------------------------------------------------------- judging


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def one_sided_p(values: Sequence[float]) -> Optional[float]:
    """p of mean(values) > 0 (one-sample t-test), None when undefined."""
    from scipy import stats as st

    x = np.asarray(values, float)
    if x.size < 2 or x.std(ddof=1) == 0:
        return None
    res = st.ttest_1samp(x, 0.0, alternative="greater")
    p = float(res.pvalue)
    return p if np.isfinite(p) else None


def judge_seed(
    learner: Sequence[Mapping[str, Any]],
    episodes: Sequence[Mapping[str, Any]],
    evals: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """The four checks of the pass rule for one seed."""
    lean = learner_mean(learner, "rsi_headlog_lean_move", LEARNER_ROWS)
    pos_gap = episode_mean(episodes, "corr_pos_gap", EPISODE_ROWS)
    returns = [float(r["settled_return"]) for r in evals]
    trades = float(np.mean([r["trades"] for r in evals])) if evals else None
    mean_ret = float(np.mean(returns)) if returns else None
    p = one_sided_p(returns)
    checks = {
        "lean_move": {"value": lean, "pass": lean is not None and lean >= PASS_LEAN_MOVE},
        "pos_gap": {"value": pos_gap, "pass": pos_gap is not None and pos_gap >= PASS_POS_GAP},
        "trades": {"value": trades, "pass": trades is not None and trades >= PASS_TRADES},
        "edge": {
            "value": mean_ret,
            "p": p,
            "pass": mean_ret is not None and mean_ret > 0 and p is not None and p < PASS_ALPHA,
        },
    }
    return {"checks": checks, "pass": all(c["pass"] for c in checks.values())}


def summarize(out: str, seeds: Sequence[int] = SEEDS) -> Dict[str, Any]:
    evals = (_read_json(os.path.join(out, EVAL_FILE)) or {}).get("rows", [])
    arms_out = {}
    for arm in ARMS:
        per_seed = {}
        for seed in seeds:
            seed_dir = _seed_dir(out, arm, seed)
            if not os.path.isdir(seed_dir):
                continue
            learner = learner_rows(seed_dir, seed)
            episodes = episode_rows(seed_dir)
            mine = [r for r in evals if r["arm"] == arm and r["seed"] == seed]
            verdict = judge_seed(learner, episodes, mine)
            per_seed[str(seed)] = {
                "status": read_status(seed_dir),
                "env_steps": learner[-1]["env_steps"] if learner else 0.0,
                "entropy": learner_mean(learner, "rsi_headlog_entropy", LEARNER_ROWS),
                "p_pass": learner_mean(learner, "rsi_headlog_p_pass", LEARNER_ROWS),
                "train_trades": episode_mean(episodes, "trades", EPISODE_ROWS),
                "train_fund_return": episode_mean(episodes, "fund_return", EPISODE_ROWS),
                "ramp": episode_mean(episodes, "ramp", EPISODE_ROWS),
                **verdict,
            }
        passed = sum(1 for s in per_seed.values() if s["pass"])
        arms_out[arm] = {"seeds": per_seed, "seeds_passed": passed}
    s1 = arms_out.get("S1", {"seeds_passed": 0})
    summary = {
        "arms": arms_out,
        "stage_pass": s1["seeds_passed"] >= PASS_SEEDS,
        "reward_check": {
            k: v
            for k, v in (_read_json(os.path.join(out, CHECK_FILE)) or {}).items()
            if k != "rows"
        },
    }
    with open(os.path.join(out, SUMMARY_FILE), "w") as fh:
        json.dump(summary, fh, indent=2)
    with open(os.path.join(out, REPORT_FILE), "w") as fh:
        fh.write(render(summary))
    return summary


def _fmt(v, pct: bool = False) -> str:
    if v is None:
        return "-"
    return f"{100 * v:+.4f}%" if pct else f"{v:.3f}"


def render(summary: Mapping[str, Any]) -> str:
    lines = ["# Stage 1 report", ""]
    verdict = "PASSED" if summary.get("stage_pass") else "did not pass"
    lines.append(f"Stage 1 {verdict} (S1 needs {PASS_SEEDS} of {len(SEEDS)} seeds).")
    rc = summary.get("reward_check") or {}
    if rc:
        lines.append(
            f"Reward check: {'passed' if rc.get('passed') else 'FAILED'} "
            f"(ranked {rc.get('ranked')}, consistent {rc.get('consistent')})."
        )
    lines.append("")
    lines.append(
        "| Arm | Seed | Status | Steps | Entropy | Lean-move | Pos-gap | Eval trades "
        "| Eval return | p | Pass |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for arm, block in (summary.get("arms") or {}).items():
        for seed, s in block["seeds"].items():
            c = s["checks"]
            status = (s.get("status") or {}).get("status", "running")
            lines.append(
                f"| {arm} | {seed} | {status} | {s['env_steps']:.0f} | {_fmt(s['entropy'])} "
                f"| {_fmt(c['lean_move']['value'])} | {_fmt(c['pos_gap']['value'])} "
                f"| {_fmt(c['trades']['value'])} | {_fmt(c['edge']['value'], True)} "
                f"| {_fmt(c['edge']['p'])} | {'yes' if s['pass'] else 'no'} |"
            )
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- the command line


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.stage1", description=__doc__.split("\n")[0]
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="write the pre-registered plan.json")
    p.add_argument("--out", required=True)
    c = sub.add_parser("reward-check", help="the reward check (run before training)")
    c.add_argument("--out", required=True)
    c.add_argument("--episodes", type=int, default=CHECK_EPISODES)
    c.add_argument("--workers", type=int, default=4)
    c.add_argument("--model", default=None)
    t = sub.add_parser("train", help="train an arm's seeds, resumable")
    t.add_argument("--out", required=True)
    t.add_argument("--arm", choices=sorted(ARMS), required=True)
    t.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    t.add_argument("--parallel", type=int, default=3)
    t.add_argument("--cores", type=int, default=None)
    t.add_argument("--steps", type=int, default=STEPS, help="only for a smoke run")
    t.add_argument("--chunk", type=int, default=CHUNK, help="only for a smoke run")
    e = sub.add_parser("evaluate", help="score each seed's final checkpoint")
    e.add_argument("--out", required=True)
    e.add_argument("--episodes", type=int, default=EVAL_EPISODES)
    e.add_argument("--workers", type=int, default=4)
    r = sub.add_parser("report", help="judge the seeds; write summary.json and report.md")
    r.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "plan":
        plan = write_plan(args.out)
        print(f"wrote {os.path.join(args.out, PLAN_FILE)} (sha256 {plan['plan_sha256'][:12]})")
        return 0
    if args.cmd == "reward-check":
        res = reward_check(args.out, args.episodes, args.workers, args.model)
        for name in CHECK_PLAYED:
            s = res["seats"][name]
            print(
                f"{name:10s} reward {s['mean_reward']:+.6f} +- {s['sem_reward']:.6f}  "
                f"settled {100 * s['mean_settled_return']:+.4f}%  trades {s['mean_trades']:.1f}"
            )
        for st in res["ranking"]:
            print(f"{st['higher']} > {st['lower']}: diff {st['mean_diff']:+.6f}, p {st['p']}")
        print(
            f"ranked {res['ranked']}, consistent {res['consistent']}: "
            f"{'PASSED' if res['passed'] else 'FAILED'}"
        )
        return 0
    if args.cmd == "train":
        if args.steps != STEPS or args.chunk != CHUNK:
            print("smoke run: steps or chunk differ from the plan; not a plan result", flush=True)
        train(args.out, args.arm, args.seeds, args.parallel, args.cores, args.steps, args.chunk)
        return 0
    if args.cmd == "evaluate":
        check_plan(args.out)
        res = evaluate(args.out, episodes=args.episodes, workers=args.workers)
        print(f"{len(res['rows'])} evaluation episodes written to {EVAL_FILE}")
        return 0
    if args.cmd == "report":
        summary = summarize(args.out)
        print(render(summary))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
