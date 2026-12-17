"""Architecture search (plan §7.1.1, P3b, RQ8): which (method, encoder) pair, inside PBT's budget.

Two stages share one budget, the env steps Phase 3's PBT would spend on its own
(`population x generations x steps_per_gen`):

1. **Search.** ASHA (asynchronous successive halving; Li et al. 2020) over (method,
   architecture) pairs, each trained from scratch at the standard tier. Rungs sit at
   `eta^-(rungs-1)`, ..., `1/eta`, 1 of `max_env_steps` (1/9, 1/3 and all of it at the
   defaults). A trial that has reached a rung is promoted to the next when it ranks in the top
   `1/eta` of every trial scored at that rung; promotions go first, otherwise a new trial
   starts. The first `evolve_after` trials are random draws from the menu and the space; after
   that, new trials come from regularised evolution (Real et al. 2019): a tournament among the
   `aging_window` newest trials, scored at the bottom rung, picks a parent, and the child is
   its mutation (the architecture, the method's settings, or now and then the method). The
   search stops when the next action would take it past `search_share` of the total.
   Trial 0 is the default: the first arm at its defaults with gym-CDA's MLP.
2. **PBT.** The best pairs (`survivors`) replace that many of PBT's random lineages, keeping
   each arm's default lineage, and PBT runs with `steps_per_gen` cut so that search plus PBT
   spend the total (`pbt_settings`). The seeded lineages start from scratch like every other,
   so no lineage starts ahead. A lineage's architecture is structural: exploit copies it with
   the weights; explore never changes it (`pbt.exploit_explore`).

Fitness is the frozen evaluator's validation score (mean over the run's trainable modules), never
training return (CLAUDE.md rule 2); a run that broke an invariant, or trained on nothing, is
unfit. Each trial also records its parameter count and seconds per iteration, so a win that came
only from more compute per step shows in the report.

**The gate** (`gate_run`, `gate_score`, `gate_report`): the best searched architecture against
gym-CDA's MLP under one method, on fresh seeds, at equal env steps and at equal wall-clock,
accepted only by `stats.accept` corrected for every pair the search tried.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.evaluator import stats
from cda_rsi.learner import arch as arch_mod
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import common, menu, pbt

STATE = "arch_state.json"
GATE_META, GATE_SCORES = "gate_meta.json", "gate_scores.json"
BASELINE = "mlp"

DEFAULTS: Dict[str, Any] = {
    "eta": 3,
    "rungs": 3,
    "max_env_steps": 30 * 4 * 512,  # a standard-tier Phase 3 run
    "search_share": 1 / 3,
    "evolve_after": 6,
    "tournament": 3,
    "aging_window": 12,
    "p_method": 0.3,  # mutate the method's settings instead of the architecture
    "p_arm": 0.1,  # switch the method
    "p_type": 0.15,  # switch the encoder type (inside an architecture mutation)
    "survivors": 4,
    "max_trials": None,
    "chunk_iters": 2,
    "base_seed": 20261206,
}


def settings(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown arch-search setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    if int(out["eta"]) < 2 or int(out["rungs"]) < 1:
        raise ValueError("eta must be >= 2 and rungs >= 1")
    if not 0.0 < float(out["search_share"]) < 1.0:
        raise ValueError("search_share must be in (0, 1)")
    return out


def pbt_total(pbt_cfg: Dict[str, Any]) -> int:
    """The env steps Phase 3's PBT spends: the budget both stages share."""
    return int(pbt_cfg["population"]) * int(pbt_cfg["generations"]) * int(pbt_cfg["steps_per_gen"])


def rung_steps(cfg: Dict[str, Any]) -> List[int]:
    eta, n, top = int(cfg["eta"]), int(cfg["rungs"]), int(cfg["max_env_steps"])
    return [int(round(top / eta ** (n - 1 - i))) for i in range(n)]


# --------------------------------------------------------------------------- state


def initial(
    arms: Sequence[str], kinds: Sequence[str], cfg: Dict[str, Any], pbt_cfg: Dict[str, Any]
) -> Dict[str, Any]:
    total = pbt_total(pbt_cfg)
    return {
        "arms": list(arms),
        "types": list(kinds),
        "settings": cfg,
        "pbt_settings": pbt_cfg,
        "total_env_steps": total,
        "search_env_steps": int(total * float(cfg["search_share"])),
        "rung_steps": rung_steps(cfg),
        "trials": [],
        "pending": None,
        "done": False,
    }


def spent(state: Dict[str, Any]) -> float:
    """Env steps the search has sampled: each trial's furthest point."""
    return float(sum(t["results"][-1]["env_steps"] for t in state["trials"] if t["results"]))


def _fit(t: Dict[str, Any], rung: int) -> Optional[float]:
    for r in t["results"]:
        if r["rung"] == rung:
            return r["fitness"]
    return None


def _reached(t: Dict[str, Any]) -> int:
    return max((r["rung"] for r in t["results"]), default=-1)


def _rank_key(t: Dict[str, Any], rung: int):
    f = _fit(t, rung)
    return (f is not None, f if f is not None else 0.0, -t["id"])


def promotable(state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """ASHA's rule: from the highest rung down, a trial stopped at rung r that ranks in the top
    `floor(n_r / eta)` of the trials scored at r. Unfit trials are never promoted."""
    eta = int(state["settings"]["eta"])
    top = len(state["rung_steps"]) - 1
    for r in range(top - 1, -1, -1):
        at = [t for t in state["trials"] if _reached(t) >= r]
        k = len(at) // eta
        if k == 0:
            continue
        best = sorted(at, key=lambda t: _rank_key(t, r), reverse=True)[:k]
        for t in best:
            if _reached(t) == r and _fit(t, r) is not None:
                return t
    return None


def _draw_pair(state: Dict[str, Any], rng: np.random.Generator) -> Dict[str, Any]:
    arms, kinds = state["arms"], state["types"]
    for _ in range(100):
        arm = arms[int(rng.integers(len(arms)))]
        kind = kinds[int(rng.integers(len(kinds)))]
        arch = arch_mod.sample(kind, rng)
        if arch_mod.incompatibility(arm, arch) is None:
            return {"arm": arm, "params": menu.sample(arm, rng), "arch": arch, "origin": "random"}
    raise RuntimeError(f"no compatible (method, architecture) pair among {arms} x {kinds}")


def _mutate_pair(
    parent: Dict[str, Any], state: Dict[str, Any], rng: np.random.Generator
) -> Dict[str, Any]:
    cfg = state["settings"]
    for _ in range(100):
        arm, params, arch = parent["arm"], dict(parent["params"]), parent["arch"]
        u = rng.random()
        if u < float(cfg["p_arm"]) and len(state["arms"]) > 1:
            others = [a for a in state["arms"] if a != arm]
            arm = others[int(rng.integers(len(others)))]
            params = menu.sample(arm, rng)
        elif u < float(cfg["p_arm"]) + float(cfg["p_method"]):
            params = menu.perturb(arm, params, rng)
        else:
            arch = arch_mod.mutate(arch, rng, state["types"], float(cfg["p_type"]))
        if arch_mod.incompatibility(arm, arch) is None:
            return {
                "arm": arm,
                "params": params,
                "arch": arch,
                "origin": f"mutation of {parent['id']}",
            }
    return _draw_pair(state, rng)


def propose(state: Dict[str, Any]) -> Dict[str, Any]:
    """The next new trial: the default first, random draws, then regularised evolution."""
    i = len(state["trials"])
    rng = common.rng(int(state["settings"]["base_seed"]), "arch", i)
    if i == 0:
        return {
            "arm": state["arms"][0],
            "params": {},
            "arch": dict(arch_mod.DEFAULT),
            "origin": "default",
        }
    cfg = state["settings"]
    scored = [t for t in state["trials"] if _reached(t) >= 0]
    if len(scored) < int(cfg["evolve_after"]):
        return _draw_pair(state, rng)
    window = sorted(scored, key=lambda t: t["id"])[-int(cfg["aging_window"]) :]
    picks = rng.choice(len(window), size=min(int(cfg["tournament"]), len(window)), replace=False)
    parent = max((window[int(j)] for j in picks), key=lambda t: _rank_key(t, 0))
    return _mutate_pair(parent, state, rng)


def next_action(state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`{"trial": id or None, "rung": r, "cost": steps}`, or None when the budget is spent."""
    budget = float(state["search_env_steps"]) - spent(state)
    steps = state["rung_steps"]
    t = promotable(state)
    if t is not None:
        r = _reached(t) + 1
        cost = steps[r] - t["results"][-1]["env_steps"]
        if cost <= budget:
            return {"trial": t["id"], "rung": r, "cost": cost}
    cap = state["settings"].get("max_trials")
    if (cap is None or len(state["trials"]) < int(cap)) and steps[0] <= budget:
        return {"trial": None, "rung": 0, "cost": steps[0]}
    return None


# --------------------------------------------------------------------------- training

#: `(trial, rung_steps, trial_dir) -> result row`; replaced in tests.
Trainer = Callable[[Dict[str, Any], int, str], Dict[str, Any]]


def make_trainer(
    tier: str,
    trained: int,
    workers: int,
    chunk_iters: int,
    base_seed: int,
    extra: Optional[Dict[str, Dict[str, Any]]] = None,
    pretrained: Optional[str] = None,
) -> Trainer:
    """The real trainer: gym-CDA to the rung's env steps (resuming the trial's run), then the
    evaluator on the last checkpoint."""

    def train(trial: Dict[str, Any], steps: int, tdir: str) -> Dict[str, Any]:
        os.makedirs(tdir, exist_ok=True)
        overrides = menu.merge(
            arch_mod.materialize(
                trial["arm"],
                trial["params"],
                trial["arch"],
                (extra or {}).get(trial["arm"]),
                pretrained,
            ),
            budget_mod.CHECKPOINT_EVERY_ITERATION,
        )
        config = noise_floor.write_config(overrides, os.path.join(tdir, "train_overrides.json"))
        if trial.get("param_count") is None:
            trial["param_count"] = arch_mod.param_count(config)
        seed = int(common.key(f"{base_seed}/arch/{trial['id']}") % 100000)
        train_dir = os.path.join(tdir, "train")
        rows = budget_mod.train_to_budget(
            train_dir,
            seed,
            config,
            budget_mod.Budget(env_steps=steps),
            noise_floor.TIERS[tier],
            trained,
            chunk_iters,
            os.path.join(tdir, "train.log"),
        )
        last = rows[-1]
        ckpt = budget_mod.checkpoint_path(train_dir, last["iteration"])
        scored = common.score_checkpoint(ckpt, f"arch/T{trial['id']}/r", workers)
        fit = common.fitness(scored)
        if last.get("trained_steps", 1) == 0:
            fit = None
        return {
            "checkpoint": ckpt,
            "env_steps": last["env_steps"],
            "wall_s": last["wall_s"],
            "iterations": last["iteration"],
            "trained_steps": last.get("trained_steps", 0),
            "fitness": fit,
            "modules": [{k: r[k] for k in ("module", "score", "status")} for r in scored],
        }

    return train


def search(
    arms: Sequence[str],
    kinds: Sequence[str],
    out: str,
    cfg: Dict[str, Any],
    pbt_cfg: Dict[str, Any],
    trainer: Trainer,
) -> Dict[str, Any]:
    """Run the search until its share of the budget is spent; resumable from `arch_state.json`."""
    menu.check(arms)
    arch_mod.check_types(kinds)
    path = os.path.join(out, STATE)
    state = common.read_json(path) or initial(arms, kinds, cfg, pbt_cfg)
    while not state["done"]:
        action = state["pending"] or next_action(state)
        if action is None:
            state["done"] = True
            break
        if action["trial"] is None:
            trial = dict(propose(state), id=len(state["trials"]), results=[], param_count=None)
            state["trials"].append(trial)
            action = dict(action, trial=trial["id"])
        state["pending"] = action
        common.write_json(state, path)
        trial = state["trials"][action["trial"]]
        row = trainer(
            trial, state["rung_steps"][action["rung"]], os.path.join(out, f"T{trial['id']}")
        )
        row = dict(row, rung=action["rung"])
        iters = max(1, int(row.get("iterations") or 1))
        row["s_per_iter"] = float(row["wall_s"]) / iters
        trial["results"].append(row)
        state["pending"] = None
        common.write_json(state, path)
        fit = row["fitness"]
        print(
            f"arch T{trial['id']} rung {action['rung']}: {trial['arm']} "
            f"{arch_mod.label(trial['arch'])} -> {'unfit' if fit is None else f'{fit:+.4%}'}; "
            f"spent {spent(state):,.0f}/{state['search_env_steps']:,} env steps",
            flush=True,
        )
    common.write_json(state, path)
    return state


def survivors(state: Dict[str, Any], n: Optional[int] = None) -> List[Dict[str, Any]]:
    """The best `n` pairs: ranked by the highest rung reached, then by fitness there. Unfit
    trials and duplicate pairs are left out."""
    n = int(state["settings"]["survivors"] if n is None else n)
    ranked = sorted(
        (t for t in state["trials"] if t["results"] and _fit(t, _reached(t)) is not None),
        key=lambda t: (_reached(t), _fit(t, _reached(t)), -t["id"]),
        reverse=True,
    )
    out, seen = [], set()
    for t in ranked:
        k = (t["arm"], arch_mod.key(t["arch"]), str(sorted(t["params"].items())))
        if k in seen:
            continue
        seen.add(k)
        out.append(
            {
                "trial": t["id"],
                "arm": t["arm"],
                "params": dict(t["params"]),
                "arch": t["arch"],
                "rung": _reached(t),
                "fitness": _fit(t, _reached(t)),
            }
        )
        if len(out) == n:
            break
    return out


def pbt_settings(state: Dict[str, Any]) -> Dict[str, Any]:
    """PBT's settings with `steps_per_gen` cut so that search plus PBT spend the total."""
    cfg = dict(state["pbt_settings"])
    lineage_gens = int(cfg["population"]) * int(cfg["generations"])
    left = max(0.0, float(state["total_env_steps"]) - spent(state))
    cfg["steps_per_gen"] = int(left // lineage_gens)
    return cfg


def run_pbt(
    state: Dict[str, Any],
    arms: Sequence[str],
    out: str,
    tier: str,
    trained: int,
    workers: int,
    extra: Optional[Dict[str, Any]] = None,
    pretrained: Optional[str] = None,
) -> Dict[str, Any]:
    """Phase 3's PBT, seeded with the survivors, inside what the search left of the budget."""
    cfg = pbt_settings(state)
    if cfg["steps_per_gen"] <= 0:
        raise RuntimeError("the search spent the whole budget; nothing is left for PBT")
    seeds = survivors(
        state, min(int(state["settings"]["survivors"]), int(cfg["population"]) - len(arms))
    )
    all_arms = list(dict.fromkeys(list(arms) + [s["arm"] for s in seeds]))
    return pbt.run(
        all_arms, out, tier, trained, workers, cfg, extra, seeds=seeds, pretrained=pretrained
    )


# --------------------------------------------------------------------------- the gate (RQ8)


def gate_candidates(
    state: Dict[str, Any], method: str, finalists: int = 1
) -> Dict[str, Dict[str, Any]]:
    """`{name: {"arch", "params"}}`: gym-CDA's MLP and the best `finalists` searched
    architectures that run under `method` (an MLP survivor is the baseline, so it is skipped)."""
    cands: Dict[str, Dict[str, Any]] = {BASELINE: {"arch": dict(arch_mod.DEFAULT), "params": None}}
    for s in survivors(state, len(state["trials"])):
        if len(cands) > finalists:
            break
        if s["arch"]["type"] == "mlp" and not s["arch"]["params"]:
            continue
        if arch_mod.incompatibility(method, s["arch"]) is not None:
            continue
        name = f"T{s['trial']}"
        cands[name] = {
            "arch": s["arch"],
            # The pair's own settings when the search found it under this method.
            "params": dict(s["params"]) if s["arm"] == method else None,
            "trial": s["trial"],
        }
    return cands


def gate_run(
    state: Dict[str, Any],
    method: str,
    seeds: Sequence[int],
    out: str,
    budget: budget_mod.Budget,
    tier: str,
    trained: int,
    chunk_iters: int,
    tuned: Dict[str, Any],
    finalists: int = 1,
    extra: Optional[Dict[str, Any]] = None,
    pretrained: Optional[str] = None,
) -> Dict[str, Any]:
    """Train each candidate under `method` on fresh seeds until it has both `budget`'s env steps
    and wall-clock. A candidate without its own settings takes `tuned` (Phase 3's tuning)."""
    menu.check([method])
    cands = gate_candidates(state, method, finalists)
    meta_info = {
        "method": method,
        "seeds": list(seeds),
        "budget": budget.to_dict(),
        "tier": tier,
        "candidates": cands,
        "pairs_tried": len(state["trials"]),
    }
    common.write_json(meta_info, os.path.join(out, GATE_META))
    for name, c in cands.items():
        params = c["params"] if c["params"] is not None else dict(tuned)
        for seed in seeds:
            rdir = os.path.join(out, name, f"seed{seed}")
            os.makedirs(rdir, exist_ok=True)
            overrides = menu.merge(
                arch_mod.materialize(method, params, c["arch"], extra, pretrained),
                budget_mod.CHECKPOINT_EVERY_ITERATION,
            )
            config = noise_floor.write_config(overrides, os.path.join(rdir, "train_overrides.json"))
            budget_mod.train_to_budget(
                os.path.join(rdir, "train"),
                seed,
                config,
                budget,
                noise_floor.TIERS[tier],
                trained,
                chunk_iters,
                os.path.join(rdir, "train.log"),
            )
            print(f"gate {name} seed {seed}: trained", flush=True)
    return meta_info


def gate_score(out: str, workers: int) -> List[Dict[str, Any]]:
    """Each gate run at its last checkpoint within the env steps and within the wall-clock."""
    meta_info = common.read_json(os.path.join(out, GATE_META))
    if meta_info is None:
        raise FileNotFoundError("run the gate's training first")
    b = meta_info["budget"]
    path = os.path.join(out, GATE_SCORES)
    rows: List[Dict[str, Any]] = common.read_json(path, [])
    done = {(r["arm"], r["seed"], r["budget"], r["module"]) for r in rows}
    kinds = [("env_steps", b["env_steps"])] + ([("wall_s", b["wall_s"])] if b.get("wall_s") else [])
    for name in meta_info["candidates"]:
        for seed in meta_info["seeds"]:
            train_dir = os.path.join(out, name, f"seed{seed}", "train")
            prog = budget_mod.progress_rows(train_dir, f"seed{seed}")
            for kind, limit in kinds:
                pick = budget_mod.select(prog, **{kind: limit}) if prog else None
                if pick is None:
                    continue
                ckpt = budget_mod.checkpoint_path(train_dir, pick["iteration"])
                if all((name, seed, kind, m) in done for m in noise_floor.trainable_modules(ckpt)):
                    continue
                for r in common.score_checkpoint(ckpt, f"gate/{name}/seed{seed}/{kind}", workers):
                    rows.append(
                        dict(
                            r,
                            arm=name,
                            seed=seed,
                            budget=kind,
                            iteration=pick["iteration"],
                            env_steps=pick["env_steps"],
                            wall_s=pick["wall_s"],
                            trained_steps=pick.get("trained_steps", 0),
                        )
                    )
                common.write_json(rows, path)
    return rows


def _by_seed(rows: Sequence[Dict[str, Any]], kind: str) -> Dict[str, Dict[int, float]]:
    runs: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["budget"] == kind:
            runs.setdefault((r["arm"], int(r["seed"])), []).append(r)
    out: Dict[str, Dict[int, float]] = {}
    for (name, seed), rs in runs.items():
        f = common.fitness(rs)
        if f is not None and all(r.get("trained_steps", 1) != 0 for r in rs):
            out.setdefault(name, {})[seed] = f
    return out


def gate_report(rows: Sequence[Dict[str, Any]], pairs_tried: int) -> Dict[str, Any]:
    """RQ8 at each budget: every finalist against the MLP, paired by seed for the summary and
    accepted by `stats.accept` with the correction for every pair the search tried."""
    rep: Dict[str, Any] = {"pairs_tried": int(pairs_tried), "budgets": {}}
    for kind in sorted({r["budget"] for r in rows}):
        final = _by_seed(rows, kind)
        tests = {}
        for name in sorted(n for n in final if n != BASELINE):
            if BASELINE not in final:
                break
            common_seeds = sorted(set(final[name]) & set(final[BASELINE]))
            diffs = [final[name][s] - final[BASELINE][s] for s in common_seeds]
            tests[f"{name}-{BASELINE}"] = {
                "seeds": common_seeds,
                "diff": stats.summary(diffs),
                "wins": int(sum(d > 0 for d in diffs)),
                "accept": stats.accept(
                    list(final[name].values()), list(final[BASELINE].values()), max(1, pairs_tried)
                ),
            }
        rep["budgets"][kind] = {
            "candidates": {n: stats.summary(list(v.values())) for n, v in sorted(final.items())},
            "tests": tests,
            "passed": any(t["accept"]["accepted"] for t in tests.values()),
        }
    rep["passed"] = bool(rep["budgets"]) and all(b["passed"] for b in rep["budgets"].values())
    return rep


# --------------------------------------------------------------------------- report


def summary(state: Dict[str, Any]) -> Dict[str, Any]:
    trials = []
    for t in state["trials"]:
        last = t["results"][-1] if t["results"] else {}
        trials.append(
            {
                "trial": t["id"],
                "arm": t["arm"],
                "arch": arch_mod.label(t["arch"]),
                "type": t["arch"]["type"],
                "origin": t.get("origin"),
                "rung": _reached(t),
                "fitness": [_fit(t, r) for r in range(_reached(t) + 1)],
                "env_steps": last.get("env_steps"),
                "s_per_iter": last.get("s_per_iter"),
                "param_count": t.get("param_count"),
            }
        )
    by_type: Dict[str, List[float]] = {}
    for t in state["trials"]:
        f = _fit(t, 0) if t["results"] else None
        if f is not None:
            by_type.setdefault(t["arch"]["type"], []).append(f)
    return {
        "budget": {
            "total_env_steps": state["total_env_steps"],
            "search_env_steps": state["search_env_steps"],
            "spent_env_steps": spent(state),
            "rung_steps": state["rung_steps"],
            "pbt_steps_per_gen": pbt_settings(state)["steps_per_gen"],
        },
        "trials": trials,
        "rung0_by_type": {k: stats.summary(v) for k, v in sorted(by_type.items())},
        "survivors": [dict(s, arch=arch_mod.label(s["arch"])) for s in survivors(state)],
        "done": state["done"],
    }
