"""Stage 2: a market of PPO learners that trades (build plan, Stage 2).

Each population seed trains every learning seat with the core loop (L0.1, one shared
network) through the fixed curriculum (L1.1, `config/curriculum.json`), then is
evaluated in the last phase with the random share at zero (judge.md: bars are
judged at 0 to 2%). The criteria and their thresholds come from the frozen
`plan.json` (docs/stage2_plan.json); `judge` applies them across seeds.

Runs resume on their own: each seed checkpoints every evaluation, and a finished
seed writes `result.json` and is skipped on the next start (P12).
"""

from __future__ import annotations

import json
import os
import time
from importlib import resources

import jax
import jax.numpy as jnp
import numpy as np

from . import config as cfgmod
from . import instruments as ins
from . import market as mk
from . import ppo


def load_curriculum(path: str | None = None) -> dict:
    if path is None:
        text = resources.files("cda_selfplay").joinpath("config/curriculum.json").read_text()
    else:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    raw = {k: v for k, v in json.loads(text).items() if not k.startswith("_")}
    need = {
        "phases",
        "eval_every",
        "eval_episodes",
        "advance_after",
        "completion_target",
        "max_early_phase_iterations",
        "final_phase_iterations",
    }
    if set(raw) != need:
        raise KeyError(f"curriculum: keys must be {sorted(need)}, got {sorted(raw)}")
    return raw


def phase_config(phase: dict, **extra) -> cfgmod.MarketConfig:
    return cfgmod.load(**{**phase["overrides"], **extra})


# --- evaluation -----------------------------------------------------------------------


def _target_metrics(s, cfg):
    cen = ins.census(s, cfg)
    L = cfg.learning_seats
    has = np.asarray(s.has_target) & np.asarray(s.active)[..., :L]
    comp = np.where(has, np.nan_to_num(cen.completion[..., :L], nan=0.0), np.nan)
    slip = np.where(has, np.asarray(s.rec.slip)[..., :L], np.nan)
    return float(np.nanmean(comp)) if np.any(has) else float("nan"), float(
        np.nanmean(slip)
    ) if np.any(has) else float("nan")


def quick_eval(cfg, act, params, key, n):
    """The curriculum's learning target: trade floor met and need-driven completion."""
    s = ppo.evaluate(cfg, act, params, key, n, greedy=True)
    _, floor_ok = ins.trade_floor(s, cfg)
    completion, cost = _target_metrics(s, cfg)
    return {"floor_ok": float(np.mean(floor_ok)), "completion": completion, "cost": cost}


def strict_cells(s, cfg, cen: ins.Census) -> np.ndarray:
    """Census cells with the maker rule of plan.json: spread capture above the maker fee.

    Random quoting already meets the Stage 0 maker thresholds (docs/stage1b.md section 7),
    so a maker must capture more per contract than its own maker fee, in ticks.
    """
    fee_ticks = (
        cfg.start_price
        * np.asarray(s.ep.maker_fee_bps)[..., None]
        * np.asarray(s.ep.fee_mult)
        / 1e4
    )
    cell = np.array(cen.cell)
    was_maker = cell == ins.MAKER
    real_maker = was_maker & (cen.spread_capture > fee_ticks)
    # A seat that only met the loose maker rule falls through to the next cell it qualifies for.
    fallback = np.where(
        cen.alignment >= 0.2,
        ins.INFORMED,
        np.where(np.nan_to_num(cen.completion, nan=0.0) >= 0.95, ins.EXECUTOR, ins.OTHER),
    )
    return np.where(was_maker & ~real_maker, fallback, cell)


def presence(s, cfg, cells: np.ndarray) -> dict:
    """Share of markets with each named cell among the learning seats.

    Informed takers are counted only in markets with a high-signal seat, executors only
    in markets with a seat holding a target (plan.json)."""
    L = cfg.learning_seats
    c = cells[:, :L]
    high = np.any(np.asarray(s.quality) == mk.HIGH, axis=1)
    tgt = np.any(np.asarray(s.has_target), axis=1)

    def share(code, among):
        hit = np.any(c == code, axis=1)
        return float(np.mean(hit[among])) if np.any(among) else float("nan")

    everyone = np.ones(c.shape[0], bool)
    return {
        "maker": share(ins.MAKER, everyone),
        "informed": share(ins.INFORMED, high),
        "executor": share(ins.EXECUTOR, tgt),
    }


def final_eval(cfg, act, params, key, n) -> dict:
    """Stage 2's measurements for one population (greedy policy, random share zero)."""
    s = ppo.evaluate(cfg, act, params, key, n, greedy=True)
    ins.check_accounting(s)
    ins.check_positions(s)
    L = cfg.learning_seats
    cen = ins.census(s, cfg)
    cells = strict_cells(s, cfg, cen)
    completion, cost = _target_metrics(s, cfg)
    rate, floor_ok = ins.trade_floor(s, cfg)
    facts = [ins.market_facts(jax.tree.map(lambda x, i=i: x[i], s)) for i in range(n)]
    med = {k: float(np.nanmedian([f[k] for f in facts])) for k in ins.BANDS}
    navs = np.asarray(jax.vmap(mk.nav)(s))[:, :L]
    high = np.asarray(s.quality) == mk.HIGH
    abs_pos = np.abs(np.asarray(s.pos)[:, :L]) / np.asarray(s.ep.cap)[:, :L]
    return {
        "completion": completion,
        "cost": cost,
        "max_abs_position_over_cap": float(abs_pos.max()),
        "mean_abs_end_position_over_cap": float(abs_pos.mean()),
        "trade_floor_median_rate": float(np.median(rate)),
        "trade_floor_share_met": float(np.mean(floor_ok)),
        "facts_median": med,
        "facts_in_band": ins.facts_in_bands(med),
        "presence": presence(s, cfg, cells),
        "cell_share": {
            name: float(np.mean(cells[:, :L] == code)) for code, name in ins.CELL_NAMES.items()
        },
        "informed_pnl_mean": float(navs[high].mean()) if high.any() else float("nan"),
        "learner_pnl_mean": float(navs.mean()),
    }


def random_baseline(cfg, key, n) -> dict:
    """The same measurements for a population acting at random (the census baseline)."""
    states = jax.vmap(lambda k: mk.reset(cfg, k))(jax.random.split(key, n))

    @jax.jit
    def run(states, key):
        def one(states, k):
            acts = ppo.random_actions(cfg, k, (n, cfg.learning_seats))
            states, _, _, _ = jax.vmap(lambda st, a: mk.step(cfg, st, a))(states, acts)
            return states, None

        return jax.lax.scan(one, states, jax.random.split(key, cfg.episode_len))[0]

    s = run(states, jax.random.fold_in(key, 1))
    cen = ins.census(s, cfg)
    cells = strict_cells(s, cfg, cen)
    return {"presence": presence(s, cfg, cells)}


# --- training with checkpoints --------------------------------------------------------


def _to_np(tree):
    return jax.tree.map(np.asarray, tree)


def _to_jnp(tree):
    return jax.tree.map(jnp.asarray, tree)


def _save_ckpt(path: str, ck: dict) -> None:
    """Checkpoint as plain arrays (.npz) plus a JSON sidecar; no pickle anywhere.

    The network and optimizer trees are stored as flat leaf lists; their structure is
    rebuilt from a fresh `init` when loading.
    """
    arrays = {}
    for name in ("params", "opt_state"):
        if ck[name] is not None:
            for i, leaf in enumerate(jax.tree.leaves(ck[name])):
                arrays[f"{name}_{i}"] = np.asarray(leaf)
    arrays["key"] = np.asarray(ck["key"])
    tmp = path + ".tmp.npz"
    np.savez(tmp, **arrays)
    os.replace(tmp, path + ".npz")
    meta = {k: v for k, v in ck.items() if k not in ("params", "opt_state", "key")}
    meta["has_params"] = ck["params"] is not None
    with open(path + ".json.tmp", "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    os.replace(path + ".json.tmp", path + ".json")


def _load_ckpt(path: str, params_like, opt_like) -> dict:
    with open(path + ".json", encoding="utf-8") as fh:
        ck = json.load(fh)
    data = np.load(path + ".npz", allow_pickle=False)
    ck["key"] = data["key"]
    for name, like in (("params", params_like), ("opt_state", opt_like)):
        if ck["has_params"]:
            leaves = [data[f"{name}_{i}"] for i in range(len(jax.tree.leaves(like)))]
            ck[name] = jax.tree.unflatten(jax.tree.structure(like), leaves)
        else:
            ck[name] = None
    return ck


def train_seed(seed: int, out_dir: str, plan: dict, log=print) -> dict:
    """Train and evaluate one population seed; resumable; returns its result."""
    seed_dir = os.path.join(out_dir, f"seed_{seed}")
    os.makedirs(seed_dir, exist_ok=True)
    result_path = os.path.join(seed_dir, "result.json")
    if os.path.exists(result_path):
        with open(result_path, encoding="utf-8") as fh:
            return json.load(fh)
    cur = plan["curriculum"]
    pcfg = cfgmod.load_ppo(**plan.get("ppo_overrides", {}))
    ckpt_path = os.path.join(seed_dir, "ckpt")
    if os.path.exists(ckpt_path + ".json"):
        like_cfg = phase_config(cur["phases"][0])
        like = ppo.make(like_cfg, pcfg)[0](jax.random.PRNGKey(0))
        ck = _load_ckpt(ckpt_path, like.params, like.opt_state)
        log({"seed": seed, "resumed_at_iteration": ck["iteration"], "phase": ck["phase"]})
    else:
        ck = {
            "iteration": 0,
            "phase": 0,
            "phase_iter": 0,
            "streak": 0,
            "params": None,
            "opt_state": None,
            "key": np.asarray(jax.random.PRNGKey(seed)),
            "history": [],
            "stalled": False,
        }
    t0 = time.perf_counter()
    phases = cur["phases"]
    while ck["phase"] < len(phases) and not ck["stalled"]:
        p = ck["phase"]
        last = p == len(phases) - 1
        cfg = phase_config(phases[p])
        init, iterate, act = ppo.make(cfg, pcfg)
        key = jnp.asarray(ck["key"])
        key, k_init = jax.random.split(key)
        r = init(k_init)
        if ck["params"] is not None:
            r = r._replace(params=_to_jnp(ck["params"]), opt_state=_to_jnp(ck["opt_state"]))
        r = r._replace(key=key)
        limit = cur["final_phase_iterations"] if last else cur["max_early_phase_iterations"]
        while ck["phase_iter"] < limit:
            r, st = iterate(r)
            ck["iteration"] += 1
            ck["phase_iter"] += 1
            if ck["phase_iter"] % cur["eval_every"] == 0 or ck["phase_iter"] == limit:
                ek = jax.random.fold_in(jax.random.PRNGKey(seed), ck["iteration"])
                q = quick_eval(cfg, act, r.params, ek, cur["eval_episodes"])
                met = (
                    q["floor_ok"] >= 1.0
                    and np.nan_to_num(q["completion"]) >= cur["completion_target"]
                )
                ck["streak"] = ck["streak"] + 1 if met else 0
                row = {
                    "seed": seed,
                    "phase": phases[p]["name"],
                    "iteration": ck["iteration"],
                    "phase_iteration": ck["phase_iter"],
                    "reward": float(st.reward),
                    "entropy": float(st.entropy),
                    **q,
                    "streak": ck["streak"],
                    "seconds": round(time.perf_counter() - t0, 1),
                }
                ck["history"].append(row)
                log(row)
                ck["params"], ck["opt_state"], ck["key"] = (
                    _to_np(r.params),
                    _to_np(r.opt_state),
                    np.asarray(r.key),
                )
                _save_ckpt(ckpt_path, ck)
                if not last and ck["streak"] >= cur["advance_after"]:
                    break
        if cfg.paired_offset:
            _save_ckpt(os.path.join(seed_dir, f"exit_{p}"), ck)
        if not last and ck["streak"] < cur["advance_after"]:
            ck["stalled"] = True
            break
        ck["phase"] += 1
        ck["phase_iter"] = 0
        ck["streak"] = 0
        ck["params"], ck["opt_state"], ck["key"] = (
            _to_np(r.params),
            _to_np(r.opt_state),
            np.asarray(r.key),
        )
        _save_ckpt(ckpt_path, ck)
    result = {
        "seed": seed,
        "stalled": ck["stalled"],
        "iterations": ck["iteration"],
        "phase_reached": phases[min(ck["phase"], len(phases) - 1)]["name"],
        "history": ck["history"],
    }
    if not ck["stalled"]:
        cfg_eval = phase_config(phases[-1], random_order_prob_max=0.0)
        _, _, act = ppo.make(cfg_eval, pcfg)
        ek = jax.random.PRNGKey(1_000_000 + seed)
        result["final"] = final_eval(
            cfg_eval, act, _to_jnp(ck["params"]), ek, plan["final_eval_episodes"]
        )
        cost_c = [h["cost"] for h in ck["history"] if h["phase"] == phases[-1]["name"]]
        result["cost_first_last"] = [cost_c[0], cost_c[-1]] if cost_c else None
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    return result


# --- judging ------------------------------------------------------------------------------

#: Stage 2's criteria (docs/statistics.md section 2); thresholds come from plan.json.
CRITERIA = (
    "target_completion",
    "cost_falling",
    "inventories_bounded",
    "trade_floor",
    "stylized_facts",
    "census",
)


def seed_criteria(res: dict, plan: dict) -> dict:
    """Each Stage 2 criterion for one seed, as plan.json states it."""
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
