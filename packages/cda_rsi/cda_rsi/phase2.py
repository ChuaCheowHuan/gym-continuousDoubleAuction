"""Phase 2 (plan §7 P2): does an open-ended curriculum beat a fixed league on held-out markets?

Three arms train the same PPO league for the same number of iterations in gym-CDA's exogenous
market, in generations of `iters_per_gen` iterations, each generation restoring the last:

- `fixed`: gym-CDA's league as it is (random baselines plus champions), in the base market. RQ1's
  baseline: scoring every generation shows whether it improves, plateaus or cycles.
- `psro`: after each generation the trainable modules join a population; the opponent seats of
  the next generation are drawn from the Nash mixture of the population's payoff matrix
  (`curriculum.meta`), with `league` (gym-CDA's own pool) one of its members.
- `curriculum`: `psro`, plus a market-regime generator: each generation mutates the regimes in
  its buffer and keeps those that are neither solved nor impossible for the current agent
  (`curriculum.learnability`), and the next generation's episodes are drawn from them.
- `feedback` (Phase 6b, plan §7.1.4): `curriculum`, plus the regimes live feedback made from
  closed shadow windows (`--set feedback=PATH`, `curriculum.feedback`), capped together at
  `feedback_cap` of the episodes and kept only while learnable. Its control arm is
  `curriculum`, at the same compute. Not in the default `--arms`: it needs a feedback file.

All three run with the `rsi_curriculum` extension enabled (`curriculum.extension`), so the code
path is the same; in `fixed` its state never changes. Every arm's market is settled at the
fundamental, the score the evaluator gives the exogenous regimes.

    python -m cda_rsi.phase2 run --arms fixed psro curriculum --seeds 0 1 2 3 --out runs/p2
    python -m cda_rsi.phase2 score --out runs/p2 --workers 4
    python -m cda_rsi.phase2 report --out runs/p2

`run` is resumable: a generation already in a run's state is skipped. `score` puts each run's
generation snapshots through the frozen evaluator (validation split; the sealed test split only
with `--unseal-test`, once, at the gate). `report` compares the arms seed for seed. Training
return is never used to compare them (CLAUDE.md rule 2).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.curriculum import extension, learnability, meta
from cda_rsi.curriculum import feedback as feedback_mod
from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.curriculum import state as state_mod
from cda_rsi.evaluator import stats

ARMS = {
    "fixed": {"psro": False, "regimes": False},
    "psro": {"psro": True, "regimes": False},
    "curriculum": {"psro": True, "regimes": True},
    "feedback": {"psro": True, "regimes": True, "feedback": True},
}
#: The arms `run` trains when `--arms` is not given (the feedback arm needs a feedback file).
DEFAULT_ARMS = ("fixed", "psro", "curriculum")

#: Every knob of the loop, with its default. `--set KEY=VALUE` overrides one.
DEFAULTS: Dict[str, Any] = {
    "generations": 6,
    "iters_per_gen": 5,  # 6 x 5 = the standard tier's 30 iterations
    "trained_agents": 2,
    # PSRO meta-game: episodes per pair, episode length, population cap.
    "meta_episodes": 2,
    "meta_steps": 256,
    "population_cap": 12,
    # Share of the opponent mix spread uniformly over the population and `league`, so a pure
    # Nash does not shut every other member out (as PSRO variants with exploration do).
    "mix_uniform": 0.1,
    # Regime generator.
    "proposals": 4,  # mutants per generation
    "mutation_changes": 2,
    "mutation_step": 0.25,
    "buffer_size": 4,  # regimes kept besides base
    "base_weight": 0.25,  # share of episodes always in the base market (against forgetting)
    "learn_episodes": 4,
    "learn_steps": 256,
    "min_edge": 0.0,  # the oracle must make more than this (fraction of cash per episode)
    "min_regret": 0.0,  # and the agent must make less than the oracle by more than this
    "base_seed": 20261201,
    # A calibration result (`cda_rsi.calibrate fit`'s fit.json): the generator's root market,
    # and its mutation steps, become the calibrated market and its spread (plan §7.1.2). Empty:
    # gym-CDA's defaults, as before.
    "centre": "",
    # Live feedback (plan §7.1.4): a `curriculum.feedback` file, read by the `feedback` arm
    # only, and the share of episodes its regimes may take together.
    "feedback": "",
    "feedback_cap": 0.25,
}

STATE_FILE = "curriculum_state.json"
SCORES_FILE = "scores.json"
REPORT_JSON = "phase2.json"
REPORT_MD = "phase2.md"

#: The Phase 0 noise floor, quoted when `report --noise-floor` is not given (#32).
PLACEHOLDER_SIGMA = noise_floor.PLACEHOLDER_SIGMA
PLACEHOLDER_SEEDS = noise_floor.PLACEHOLDER_SEEDS


def settings(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for key, value in (overrides or {}).items():
        if key not in DEFAULTS:
            raise KeyError(f"unknown phase2 setting {key!r}; known: {sorted(DEFAULTS)}")
        out[key] = value
    return out


def train_overrides(state_file: str, trained: int) -> Dict[str, Any]:
    """The gym-CDA config every arm trains with: the exogenous market, settled, curriculum on."""
    return {
        "exogenous": {"enabled": True},
        "terminal_valuation": "settlement",
        "extensions_enabled": [extension.NAME],
        "extension_settings": {
            extension.NAME: {"state_file": os.path.abspath(state_file), "trained_seats": trained}
        },
    }


def generation_command(
    seed: int, train_dir: str, tier: Dict[str, int], cfg: Dict[str, Any], config: str, gen: int
) -> List[str]:
    gen_tier = dict(tier, iters=int(cfg["iters_per_gen"]))
    cmd = noise_floor.train_command(seed, train_dir, gen_tier, int(cfg["trained_agents"]), config)
    if gen > 0:
        cmd += ["--restore", "--iters-is-delta"]
    return cmd


def _protocol() -> Dict[str, Any]:
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.load_panel()["protocol"]


# --------------------------------------------------------------------------- one generation


def add_generation(state: Dict[str, Any], snapshot: str, gen: int, trained: int) -> List[str]:
    names = []
    for i in range(trained):
        name = f"gen{gen}:policy_{i}"
        state["population"].append(
            {
                "name": name,
                "checkpoint": os.path.abspath(snapshot),
                "module_id": f"policy_{i}",
                "generation": gen,
            }
        )
        names.append(name)
    return names


def root(cfg: Dict[str, Any]):
    """The market every arm starts in and keeps a share of: (regime, mutation steps or None)."""
    if cfg.get("centre"):
        return regimes_mod.load_centre(str(cfg["centre"]))
    return regimes_mod.base(), None


def feedback_regimes(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The live-feedback regimes of `cfg["feedback"]`; the feedback arm refuses to run without."""
    if not cfg.get("feedback"):
        raise ValueError("the feedback arm needs --set feedback=PATH (a curriculum.feedback file)")
    return [dict(r) for r in feedback_mod.load(str(cfg["feedback"]))["regimes"]]


def initial_state(arm: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """A run's first state; the feedback arm starts with its regimes in (capped) and records
    which windows fed it, so `live/registry` can keep its candidates out of those windows."""
    state = state_mod.initial(arm, root(cfg)[0])
    if ARMS[arm].get("feedback"):
        state["regimes"] = feedback_mod.capped(
            state["regimes"], feedback_regimes(cfg), float(cfg["feedback_cap"])
        )
        state["feedback_windows"] = feedback_mod.windows(feedback_mod.load(str(cfg["feedback"])))
    return state


def regime_step(
    state: Dict[str, Any],
    agent_spec: Dict[str, Any],
    cfg: Dict[str, Any],
    protocol: Dict[str, Any],
    rng: np.random.Generator,
    workers: int,
    fed: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Propose mutants of the buffer, measure buffer and mutants, keep the admissible best.

    With `fed` (the feedback arm), the live-feedback regimes are measured too; the admissible
    ones are kept beside the buffer, sharing `feedback_cap` of the episodes by gap.
    """
    anchor, scales = root(cfg)
    buffer = [r for r in state["regimes"] if not feedback_mod.is_feedback(r)]
    if not buffer:
        buffer = [dict(anchor, weight=1.0)]
    p = state_mod.weights(buffer)
    known = {r["name"] for r in buffer}
    proposals = []
    for _ in range(int(cfg["proposals"])):
        parent = buffer[int(rng.choice(len(buffer), p=p))]
        child = regimes_mod.mutate(
            parent,
            rng,
            int(cfg["mutation_changes"]),
            float(cfg["mutation_step"]),
            scales=scales,
        )
        if child["name"] not in known:
            known.add(child["name"])
            proposals.append(child)
    fed = [dict(r) for r in (fed or []) if r["name"] not in known]
    candidates = [dict(r) for r in buffer] + proposals + fed
    measured = measure_regimes(candidates, agent_spec, cfg, protocol, workers)
    by_name = {m["regime"]: m for m in measured}

    def ok(r):
        return learnability.admissible(by_name[r["name"]], cfg["min_edge"], cfg["min_regret"])

    keep = [
        r
        for r in candidates[: len(candidates) - len(fed)]
        if r["name"] not in (regimes_mod.BASE_NAME, anchor["name"]) and ok(r)
    ]
    keep.sort(key=lambda r: -by_name[r["name"]]["regret"])
    keep = keep[: int(cfg["buffer_size"])]
    fed_kept = [r for r in fed if ok(r)]
    state["regimes"] = feedback_mod.capped(
        assign_weights(keep, float(cfg["base_weight"]), anchor),
        fed_kept,
        float(cfg["feedback_cap"]),
    )
    return {
        "proposed": [r["name"] for r in proposals],
        "feedback": [r["name"] for r in fed],
        "feedback_kept": [r["name"] for r in fed_kept],
        "measured": {
            m["regime"]: {k: m[k] for k in ("agent", "oracle", "regret", "invariant_hits")}
            for m in measured
        },
        "kept": [r["name"] for r in keep],
        "params": {r["name"]: r["params"] for r in candidates},
    }


def assign_weights(
    kept: Sequence[Dict[str, Any]], base_weight: float, anchor: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """The root market (`anchor`, default base) at `base_weight`, the kept regimes sharing the
    rest by rank (1/rank, as PLR does)."""
    base = dict(anchor or regimes_mod.base(), weight=1.0 if not kept else base_weight)
    if not kept:
        return [base]
    ranks = np.array([1.0 / (i + 1) for i in range(len(kept))])
    ranks = ranks / ranks.sum() * (1.0 - base_weight)
    out = [base]
    for r, w in zip(kept, ranks):
        entry = {k: v for k, v in r.items() if k != "weight"}
        out.append(dict(entry, weight=float(w)))
    return out


def _measure_one(task: Dict[str, Any]) -> Dict[str, Any]:
    from cda_rsi.evaluator import panel as panel_mod

    agent = panel_mod.build_policy(task["agent"], deterministic=False)
    return learnability.measure(
        task["regime"],
        agent,
        task["protocol_env"],
        task["seeds"],
        task["steps"],
        task["num_agents"],
    )


def measure_regimes(
    candidates: Sequence[Dict[str, Any]],
    agent_spec: Dict[str, Any],
    cfg: Dict[str, Any],
    protocol: Dict[str, Any],
    workers: int,
) -> List[Dict[str, Any]]:
    from cda_rsi.evaluator import panel as panel_mod

    seeds = [
        panel_mod.cell_seed(cfg["base_seed"], "learnability", episode=e)
        for e in range(int(cfg["learn_episodes"]))
    ]
    tasks = [
        {
            "regime": dict(r),
            "agent": agent_spec,
            "protocol_env": protocol["env"],
            "seeds": seeds,
            "steps": int(cfg["learn_steps"]),
            "num_agents": int(protocol["num_agents"]),
        }
        for r in candidates
    ]
    if workers <= 1:
        import torch

        torch.set_num_threads(1)
        return [_measure_one(t) for t in tasks]
    import multiprocessing as mp

    with mp.get_context("spawn").Pool(workers, initializer=panel_mod._init_worker) as pool:
        return pool.map(_measure_one, tasks, chunksize=1)


def after_generation(
    state: Dict[str, Any],
    arm: str,
    snapshot: str,
    gen: int,
    cfg: Dict[str, Any],
    protocol: Dict[str, Any],
    workers: int,
    rng: np.random.Generator,
) -> Dict[str, Any]:
    """Update the state for generation `gen + 1`; return what happened, for the history."""
    record: Dict[str, Any] = {"generation": gen, "snapshot": os.path.abspath(snapshot)}
    started = time.time()
    trained = int(cfg["trained_agents"])
    if ARMS[arm]["psro"]:
        new = add_generation(state, snapshot, gen, trained)
        state["payoffs"] = meta.extend_payoffs(
            state,
            new,
            protocol,
            int(cfg["meta_steps"]),
            int(cfg["meta_episodes"]),
            workers,
            int(cfg["base_seed"]),
        )
        nash = meta.solve(state["payoffs"])
        state["opponent_mix"] = meta.blend(nash, float(cfg["mix_uniform"]))
        record["meta_invariant_hits"] = state["payoffs"].get("invariant_hits", 0)
        record["dropped"] = meta.prune(state, int(cfg["population_cap"]), nash)
        record["nash"] = nash
        record["opponent_mix"] = state["opponent_mix"]
    if ARMS[arm]["regimes"]:
        agent = {
            "name": f"gen{gen}:policy_0",
            "kind": "module",
            "checkpoint": os.path.abspath(snapshot),
            "module_id": "policy_0",
        }
        fed = None
        if ARMS[arm].get("feedback"):
            # Re-read each generation: a window fed back mid-run joins from the next one.
            fed = feedback_regimes(cfg)
            used = feedback_mod.windows(feedback_mod.load(str(cfg["feedback"])))
            state["feedback_windows"] = sorted(set(state.get("feedback_windows", [])) | set(used))
        record["regimes"] = regime_step(state, agent, cfg, protocol, rng, workers, fed)
    record["regime_weights"] = {r["name"]: r["weight"] for r in state["regimes"]}
    record["overhead_s"] = time.time() - started
    return record


def snapshot_checkpoint(train_dir: str, run_dir: str, gen: int) -> str:
    """Copy the generation's final checkpoint out of gym-CDA's retention window."""
    ckpt = noise_floor.final_checkpoint(train_dir)
    if ckpt is None:
        raise RuntimeError(f"{train_dir}: no checkpoint after generation {gen}")
    dest = os.path.join(run_dir, "population", f"gen{gen}")
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(ckpt, dest)
    return dest


def run_one(
    arm: str, seed: int, out: str, tier: str, cfg: Dict[str, Any], workers: int
) -> Dict[str, Any]:
    run_dir = os.path.join(out, arm, f"seed{seed}")
    train_dir = os.path.join(run_dir, "train")
    os.makedirs(train_dir, exist_ok=True)
    state_file = os.path.join(run_dir, STATE_FILE)
    if not os.path.exists(state_file):
        state_mod.write(initial_state(arm, cfg), state_file)
    config = noise_floor.write_config(
        train_overrides(state_file, int(cfg["trained_agents"])),
        os.path.join(run_dir, "train_overrides.json"),
    )
    protocol = _protocol()
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env.setdefault("CDA_LOG_LEVEL", "WARNING")
    for gen in range(int(cfg["generations"])):
        state = state_mod.read(state_file)
        if state["generation"] > gen:
            continue
        snapshot = os.path.join(run_dir, "population", f"gen{gen}")
        if state.get("trained_gen") == gen and os.path.isdir(snapshot):
            # Trained before an interruption: training again would add iterations.
            train_s = float(state.get("trained_s", 0.0))
        else:
            cmd = generation_command(seed, train_dir, noise_floor.TIERS[tier], cfg, config, gen)
            started = time.time()
            with open(os.path.join(run_dir, f"gen{gen}.log"), "w") as log:
                code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode
            train_s = time.time() - started
            if code != 0:
                raise RuntimeError(
                    f"{run_dir} generation {gen}: trainer exit {code} (gen{gen}.log)"
                )
            snapshot = snapshot_checkpoint(train_dir, run_dir, gen)
            state["trained_gen"], state["trained_s"] = gen, train_s
            state_mod.write(state, state_file)
        # One generator per generation, so a resumed run draws what an uninterrupted one would.
        rng = np.random.default_rng([int(cfg["base_seed"]), int(seed), zlib_key(arm), gen])
        record = after_generation(state, arm, snapshot, gen, cfg, protocol, workers, rng)
        record["train_s"] = train_s
        state["history"].append(record)
        state["generation"] = gen + 1
        state_mod.write(state, state_file)
        print(
            f"{arm} seed {seed} gen {gen}: train {train_s:.0f}s, "
            f"curriculum {record['overhead_s']:.0f}s",
            flush=True,
        )
    return state_mod.read(state_file)


def zlib_key(text: str) -> int:
    import zlib

    return zlib.crc32(text.encode())


def run(
    arms: Sequence[str],
    seeds: Sequence[int],
    out: str,
    tier: str,
    cfg: Dict[str, Any],
    parallel: int,
    workers: int,
) -> None:
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "phase2_meta.json"), "w") as fh:
        json.dump(
            {"arms": list(arms), "seeds": list(seeds), "tier": tier, "settings": cfg}, fh, indent=2
        )
    jobs = [(a, s) for s in seeds for a in arms]

    def one(job):
        arm, seed = job
        try:
            run_one(arm, seed, out, tier, cfg, workers)
            return None
        except Exception as exc:  # noqa: BLE001 - one run failing must not stop the others
            print(f"{arm} seed {seed}: FAILED: {exc}", flush=True)
            return f"{arm}/seed{seed}: {exc}"

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        failures = [f for f in pool.map(one, jobs) if f]
    if failures:
        raise SystemExit("failed runs:\n" + "\n".join(failures))


# --------------------------------------------------------------------------- scoring


def snapshots(run_dir: str) -> List[tuple]:
    found = []
    for path in glob.glob(os.path.join(run_dir, "population", "gen*")):
        try:
            found.append((int(os.path.basename(path)[3:]), path))
        except ValueError:
            continue
    return sorted(found)


def score_runs(
    out: str,
    workers: int,
    generations: str = "final",
    split: str = "validation",
    unseal_test: Optional[str] = None,
) -> List[Dict[str, Any]]:
    from cda_rsi.evaluator.score import score

    path = os.path.join(out, SCORES_FILE if split == "validation" else f"scores_{split}.json")
    rows: List[Dict[str, Any]] = []
    done = set()
    if os.path.exists(path):
        with open(path) as fh:
            rows = json.load(fh)
        done = {(r["arm"], r["seed"], r["generation"], r["module"]) for r in rows}
    for arm in sorted(ARMS):
        for run_dir in sorted(glob.glob(os.path.join(out, arm, "seed*"))):
            seed = int(os.path.basename(run_dir)[4:])
            snaps = snapshots(run_dir)
            if not snaps:
                continue
            if generations == "final":
                snaps = snaps[-1:]
            elif generations != "all":
                every = int(generations)
                snaps = [s for s in snaps if s[0] % every == 0 or s is snaps[-1]]
            for gen, ckpt in snaps:
                for module in noise_floor.trainable_modules(ckpt):
                    if (arm, seed, gen, module) in done:
                        continue
                    spec = {
                        "name": f"{arm}/seed{seed}/gen{gen}:{module}",
                        "kind": "module",
                        "checkpoint": os.path.abspath(ckpt),
                        "module_id": module,
                    }
                    rec = score(spec, split, workers, unseal_test=unseal_test)
                    rows.append(
                        {
                            "arm": arm,
                            "seed": seed,
                            "generation": gen,
                            "module": module,
                            "score": rec["score"],
                            "score_sem": rec["score_sem"],
                            "status": rec["status"],
                            "marked_score": rec["marked_score"],
                            "activity": rec["activity"],
                            "cells": rec["cells"],
                            "evaluator": rec["evaluator"],
                        }
                    )
                    print(f"{spec['name']}: {rec['score']:+.4%} [{rec['status']}]", flush=True)
                    with open(path, "w") as fh:
                        json.dump(rows, fh, indent=2, default=str)
    return rows


# --------------------------------------------------------------------------- report


def run_scores(
    rows: Sequence[Dict[str, Any]], generation: Optional[int] = None
) -> Dict[str, Dict[int, float]]:
    """{arm: {seed: mean score over the run's trainable modules}} at `generation` (default: last)."""
    by: Dict[tuple, List[float]] = {}
    last: Dict[tuple, int] = {}
    for r in rows:
        if r["status"] != "ok" or r["score"] is None:
            continue
        key = (r["arm"], r["seed"])
        last[key] = max(last.get(key, -1), r["generation"])
    for r in rows:
        if r["status"] != "ok" or r["score"] is None:
            continue
        key = (r["arm"], r["seed"])
        want = last[key] if generation is None else generation
        if r["generation"] == want:
            by.setdefault(key, []).append(r["score"])
    out: Dict[str, Dict[int, float]] = {}
    for (arm, seed), v in by.items():
        out.setdefault(arm, {})[seed] = float(np.mean(v))
    return out


def paired(a: Dict[int, float], b: Dict[int, float]) -> Dict[str, Any]:
    seeds = sorted(set(a) & set(b))
    diffs = [a[s] - b[s] for s in seeds]
    summ = stats.summary(diffs)
    t = (
        summ["mean"] / summ["sem"]
        if summ["sem"] not in (None, 0) and summ["mean"] is not None
        else None
    )
    return {"seeds": seeds, "diff": summ, "t": t, "wins": int(sum(d > 0 for d in diffs))}


def report(
    rows: Sequence[Dict[str, Any]],
    comparisons: int = 2,
    floor: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    final = run_scores(rows)
    arms = {arm: stats.summary(list(v.values())) for arm, v in final.items()}
    tests = {}
    for arm in ("psro", "curriculum"):
        if arm in final and "fixed" in final:
            acc = stats.accept(
                list(final[arm].values()), list(final["fixed"].values()), comparisons
            )
            tests[f"{arm}-fixed"] = dict(paired(final[arm], final["fixed"]), accept=acc)
    if "feedback" in final and "curriculum" in final:
        # Phase 6b's control: the same curriculum without the live-feedback regimes.
        acc = stats.accept(
            list(final["feedback"].values()), list(final["curriculum"].values()), comparisons + 1
        )
        tests["feedback-curriculum"] = dict(
            paired(final["feedback"], final["curriculum"]), accept=acc
        )
    gens = sorted({r["generation"] for r in rows})
    curve = {
        arm: {g: stats.summary(list(run_scores(rows, g).get(arm, {}).values())) for g in gens}
        for arm in final
    }
    seeds_per_arm = min((len(v) for v in final.values()), default=0)
    floor = floor or noise_floor.floor_from(None)
    return {
        "arms": arms,
        "tests": tests,
        "curve": curve,
        "by_regime": by_regime(rows),
        "noise_floor": {
            **floor,
            "seeds_per_arm": seeds_per_arm,
            "min_detectable": stats.min_detectable(
                floor["sigma"], seeds_per_arm, comparisons=comparisons
            )
            if seeds_per_arm >= 2
            else None,
        },
    }


def by_regime(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{regime: {arm: summary over seeds}} of the final generation, from the score cells.

    The arms all train in the base exogenous market (the panel's `exo_settlement`), so the
    other regimes are markets none of them trained in; only `curriculum` may have trained near
    them, which is what RQ2 asks about.
    """
    regimes = sorted({c["regime"] for r in rows for c in r.get("cells", [])})
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for reg in regimes:
        sub = noise_floor.restrict([r for r in rows if r.get("cells")], [reg])
        out[reg] = {arm: stats.summary(list(v.values())) for arm, v in run_scores(sub).items()}
    return out


def render(rep: Dict[str, Any]) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    lines = ["# Phase 2: fixed league vs PSRO vs open-ended curriculum", ""]
    nf = rep["noise_floor"]
    if nf.get("provisional", True):
        floor_line = (
            "**Provisional.** The noise floor used here is Phase 0's "
            f"(σ = {nf['sigma']:.1%}, closed market), not re-measured in the exogenous market; "
            f"{nf['seeds_per_arm']} seeds per arm (Phase 0 recommends {nf['seeds_recommended']}). "
            "No arm is accepted on this report alone."
        )
    else:
        floor_line = (
            f"Noise floor σ = {nf['sigma']:.2%} ({nf['source']}); {nf['seeds_per_arm']} seeds "
            f"per arm (the measurement recommends {nf['seeds_recommended']})."
        )
    lines += [
        floor_line,
        "",
        "| Arm | Seeds | Final score (mean) | SD across seeds | SEM |",
        "|---|---|---|---|---|",
    ]
    for arm, s in sorted(rep["arms"].items()):
        lines.append(f"| {arm} | {s['n']} | {pct(s['mean'])} | {pct(s['std'])} | {pct(s['sem'])} |")
    lines += [
        "",
        "| Comparison | Paired diff | t | Wins | Welch p | Accepted (Holm-corrected) |",
        "|---|---|---|---|---|---|",
    ]
    for name, t in rep["tests"].items():
        tt = "n/a" if t["t"] is None else f"{t['t']:.2f}"
        p = "n/a" if t["accept"]["p"] is None else f"{t['accept']['p']:.3f}"
        lines.append(
            f"| {name} | {pct(t['diff']['mean'])} | {tt} | {t['wins']}/{len(t['seeds'])} | {p} | "
            f"{t['accept']['accepted']} |"
        )
    if rep.get("by_regime"):
        arms = sorted({a for v in rep["by_regime"].values() for a in v})
        lines += ["", "Final score by regime (mean over seeds):", ""]
        lines += ["| Regime | " + " | ".join(arms) + " |", "|---" * (1 + len(arms)) + "|"]
        for reg, by_arm in rep["by_regime"].items():
            cells = [pct(by_arm.get(a, {}).get("mean")) for a in arms]
            lines.append(f"| {reg} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Score by generation (RQ1):",
        "",
        "| Arm | " + " | ".join(f"gen {g}" for g in next(iter(rep["curve"].values()), {})) + " |",
    ]
    if rep["curve"]:
        lines.append("|---" * (1 + len(next(iter(rep["curve"].values())))) + "|")
        for arm, by_gen in sorted(rep["curve"].items()):
            lines.append(f"| {arm} | " + " | ".join(pct(s["mean"]) for s in by_gen.values()) + " |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- CLI


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m cda_rsi.phase2", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="train every arm and seed, generation by generation")
    r.add_argument("--arms", nargs="+", default=list(DEFAULT_ARMS), choices=list(ARMS))
    r.add_argument("--seeds", nargs="+", type=int, default=[0, 1])
    r.add_argument("--out", required=True)
    r.add_argument("--tier", default="standard", choices=list(noise_floor.TIERS))
    r.add_argument("--parallel", type=int, default=1, help="runs trained at once")
    r.add_argument("--workers", type=int, default=1, help="processes for the curriculum's episodes")
    r.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a DEFAULTS key")
    s = sub.add_parser("score", help="score generation snapshots with the frozen evaluator")
    s.add_argument("--out", required=True)
    s.add_argument("--workers", type=int, default=1)
    s.add_argument(
        "--generations", default="final", help="final, all, or N (every Nth and the last)"
    )
    s.add_argument("--unseal-test", default=None, metavar="REASON")
    rep = sub.add_parser("report", help="compare the arms")
    rep.add_argument("--out", required=True)
    rep.add_argument("--regimes", nargs="+", default=None, help="restrict to these panel regimes")
    rep.add_argument(
        "--noise-floor",
        default=None,
        metavar="REPORT_JSON",
        help="a noise_floor.json whose sigma_seed the report uses (default: Phase 0's placeholder)",
    )
    args = p.parse_args(argv)
    if args.cmd in ("run",):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase2 {args.cmd}"):
            return 3

    if args.cmd == "run":
        cfg = settings(noise_floor.parse_sets(args.set))
        run(args.arms, args.seeds, args.out, args.tier, cfg, args.parallel, args.workers)
    elif args.cmd == "score":
        split = "test" if args.unseal_test else "validation"
        score_runs(args.out, args.workers, args.generations, split, args.unseal_test)
    else:
        with open(os.path.join(args.out, SCORES_FILE)) as fh:
            rows = json.load(fh)
        suffix = ""
        if args.regimes:
            rows = noise_floor.restrict(rows, args.regimes)
            suffix = "_" + "+".join(args.regimes)
        result = report(rows, floor=noise_floor.floor_from(args.noise_floor))
        if args.regimes:
            result["regimes"] = list(args.regimes)
        with open(os.path.join(args.out, f"phase2{suffix}.json"), "w") as fh:
            json.dump(result, fh, indent=2, default=str)
        text = render(result)
        with open(os.path.join(args.out, f"phase2{suffix}.md"), "w") as fh:
            fh.write(text)
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
