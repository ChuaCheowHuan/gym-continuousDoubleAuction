"""The seed noise floor: how far apart two PPO runs land when only the seed differs (plan §7 P0).

    python -m cda_rsi.noise_floor train --seeds 0 1 2 3 4 5 6 7 --out runs/noise --parallel 3
    python -m cda_rsi.noise_floor score --out runs/noise --workers 4
    python -m cda_rsi.noise_floor report --out runs/noise
    python -m cda_rsi.noise_floor from-curve <arm>/curve --out runs/noise_<arm>

`train` runs gym-CDA's own trainer once per seed at one tier (default: the plan's "standard"
tier, 4 agents, 512-step episodes, 30 iterations), each in its own directory. `score` puts each
run's final trainable modules through the frozen evaluator on the validation split. `report`
turns the scores into the numbers Phase 0 has to deliver:

- the across-seed spread of the evaluator score (`sigma_seed`), next to the evaluation noise of
  one checkpoint (`sigma_eval`, from its episodes), so it is clear which one dominates;
- how many seeds per arm separate two arms by a given gap, with and without a correction for
  trying several candidates at once;
- the smallest gap 3, 5, 8 and 10 seeds can detect.

A run's score is the mean over its trainable modules (gym-CDA trains `num_trained_agents` of
them in one league); each module's own score is kept too.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.evaluator import stats

TIERS = {
    # The plan's §10.3 tiers. `screen` is for checking the pipeline, not for measuring.
    "screen": {"agents": 4, "max_step": 512, "iters": 4},
    "standard": {"agents": 4, "max_step": 512, "iters": 30},
    "full": {"agents": 8, "max_step": 4096, "iters": 16},
}
SCORES_FILE = "scores.json"
REPORT_JSON = "noise_floor.json"
REPORT_MD = "noise_floor.md"


#: Phase 0's closed-market sigma, which a report quotes when it is given no noise-floor report:
#: a placeholder, and labelled one (#32).
PLACEHOLDER_SIGMA = 0.021
PLACEHOLDER_SEEDS = 16
PLACEHOLDER_SOURCE = "Phase 0, closed market, liquidation training (placeholder)"


def floor_from(path: Optional[str] = None) -> Dict[str, Any]:
    """The noise floor a phase report divides by: `sigma`, `seeds_recommended`, `source` and
    whether it is `provisional`.

    From a noise-floor report (`noise_floor.json`, this module's `report` command): `sigma` is
    its `sigma_seed`, the SD across seeds of the run score (Huan's choice on #31), and
    `seeds_recommended` the seeds it needs for a one-sigma gap in one comparison. With no path,
    the Phase 0 placeholder, marked provisional (#32).
    """
    if path is None:
        return {
            "sigma": PLACEHOLDER_SIGMA,
            "seeds_recommended": PLACEHOLDER_SEEDS,
            "source": PLACEHOLDER_SOURCE,
            "provisional": True,
        }
    with open(path) as fh:
        rep = json.load(fh)
    sigma = float(rep["sigma_seed"])
    seeds = next(
        (
            int(e["seeds"])
            for e in rep.get("seeds_needed", [])
            if e.get("comparisons") == 1 and abs(float(e.get("delta_in_sigma", 0)) - 1.0) < 1e-9
        ),
        None,
    )
    regimes = ", ".join(rep.get("regimes") or []) or "every validation regime"
    return {
        "sigma": sigma,
        "seeds_recommended": seeds,
        "source": f"{os.path.basename(path)}: {rep.get('runs')} seeds, {regimes}",
        "provisional": False,
    }


def parse_sets(items: Sequence[str]) -> Dict[str, Any]:
    """`["KEY=JSON", ...]` to `{KEY: value}`; a value that is not JSON is kept as a string."""
    out: Dict[str, Any] = {}
    for item in items:
        key, sep, raw = item.partition("=")
        if not sep or not key or not raw:
            raise ValueError(f"--set wants KEY=VALUE, got {item!r}")
        try:
            out[key] = json.loads(raw)
        except json.JSONDecodeError:
            out[key] = raw
    return out


def write_config(overrides: Dict[str, Any], path: str) -> str:
    """A gym-CDA `--config` file holding only `overrides`.

    gym-CDA's `TrainConfig.from_json` takes every key a file omits from its checked-in
    `train_config.json` and flattens groups one level, so one group is enough. An unknown key
    is refused there, before any training starts.
    """
    with open(path, "w") as fh:
        json.dump({"_note": "noise_floor --set overrides", "overrides": overrides}, fh, indent=2)
    return path


def train_command(
    seed: int, run_dir: str, tier: Dict[str, int], trained: int, config: Optional[str] = None
) -> List[str]:
    extra = ["--config", config] if config else []
    return [
        sys.executable,
        "-m",
        "gym_continuousDoubleAuction.train.train",
        "--agents",
        str(tier["agents"]),
        "--trained-agents",
        str(trained),
        "--max-step",
        str(tier["max_step"]),
        "--iters",
        str(tier["iters"]),
        "--seed",
        str(seed),
        "--log-base-dir",
        run_dir,
        "--run-id",
        f"seed{seed}",
        "--no-episode-data",
        *extra,
    ]


def train(
    seeds: Sequence[int],
    out: str,
    tier: str,
    parallel: int,
    trained: int,
    overrides: Optional[Dict[str, Any]] = None,
) -> None:
    os.makedirs(out, exist_ok=True)
    config = (
        write_config(overrides, os.path.join(out, "train_overrides.json")) if overrides else None
    )
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env.setdefault("CDA_LOG_LEVEL", "WARNING")

    def one(seed):
        run_dir = os.path.join(out, f"seed{seed}")
        cmd = train_command(seed, run_dir, TIERS[tier], trained, config)
        started = time.time()
        with open(os.path.join(out, f"seed{seed}.log"), "w") as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode
        print(f"seed {seed}: exit {code} in {time.time() - started:.0f}s", flush=True)
        return code

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        codes = list(pool.map(one, seeds))
    with open(os.path.join(out, "train_meta.json"), "w") as fh:
        json.dump(
            {
                "tier": tier,
                **TIERS[tier],
                "trained_agents": trained,
                "overrides": overrides or {},
                "seeds": list(seeds),
                "exit_codes": codes,
            },
            fh,
            indent=2,
        )


def final_checkpoint(run_dir: str) -> Optional[str]:
    found = sorted(glob.glob(os.path.join(run_dir, "chkpt", "iter_*")))
    return found[-1] if found else None


def trainable_modules(checkpoint: str) -> List[str]:
    with open(os.path.join(checkpoint, "league_state.json")) as fh:
        league = json.load(fh)
    return [f"policy_{i}" for i in range(int(league["num_trainable"]))]


def score_runs(out: str, workers: int) -> List[Dict[str, Any]]:
    from cda_rsi.evaluator.score import score

    rows = []
    for run_dir in sorted(glob.glob(os.path.join(out, "seed*")), key=_seed_of):
        if not os.path.isdir(run_dir):
            continue
        ckpt = final_checkpoint(run_dir)
        if ckpt is None:
            print(f"{run_dir}: no checkpoint, skipped")
            continue
        for module in trainable_modules(ckpt):
            spec = {
                "name": f"{os.path.basename(run_dir)}:{module}",
                "kind": "module",
                "checkpoint": os.path.abspath(ckpt),
                "module_id": module,
            }
            rec = score(spec, "validation", workers)
            rows.append(
                {
                    "seed": _seed_of(run_dir),
                    "module": module,
                    "checkpoint": ckpt,
                    "score": rec["score"],
                    "score_sem": rec["score_sem"],
                    "status": rec["status"],
                    "marked_score": rec["marked_score"],
                    "activity": rec["activity"],
                    "invariants": rec["invariants"]["hits"],
                    "cells": rec["cells"],
                    "evaluator": rec["evaluator"],
                }
            )
            print(
                f"{spec['name']}: {rec['score']:+.4%} ± {rec['score_sem']:.4%} [{rec['status']}]",
                flush=True,
            )
    with open(os.path.join(out, SCORES_FILE), "w") as fh:
        json.dump(rows, fh, indent=2, default=str)
    return rows


def from_curve(curve_dir: str) -> List[Dict[str, Any]]:
    """Score rows from an L0 arm's learning curve (`l0 curve`: `seed*/curve.jsonl`), taking each
    seed's last scored checkpoint, so the noise floor describes the arm actually carried forward
    rather than a separate run of other agents (#30, option C1). The curve was scored by the same
    frozen evaluator, so no re-scoring is needed. Curve rows carry no activity block."""
    rows: List[Dict[str, Any]] = []
    for path in sorted(glob.glob(os.path.join(curve_dir, "seed*", "curve.jsonl"))):
        seed = _seed_of(os.path.dirname(path))
        with open(path) as fh:
            recs = [json.loads(line) for line in fh if line.strip()]
        recs = [r for r in recs if r.get("module")]
        if not recs:
            continue
        last = max(int(r["iteration"]) for r in recs)
        for r in recs:
            if int(r["iteration"]) != last:
                continue
            rows.append(
                {
                    "seed": seed,
                    "module": r["module"],
                    "checkpoint": r.get("checkpoint"),
                    "iteration": last,
                    "score": r.get("score"),
                    "score_sem": r.get("score_sem"),
                    "status": r.get("status", "ok"),
                    "marked_score": r.get("marked_score"),
                    "activity": {},
                }
            )
    if not rows:
        raise ValueError(f"{curve_dir}: no seed*/curve.jsonl with scored checkpoints")
    return rows


def _seed_of(path: str) -> int:
    name = os.path.basename(path)
    try:
        return int(name.replace("seed", ""))
    except ValueError:
        return 10**9


def restrict(rows: Sequence[Dict[str, Any]], regimes: Sequence[str]) -> List[Dict[str, Any]]:
    """The rows re-scored on `regimes` only: each module's score, sem and marked score from
    its cells in those regimes, the way `score.score` forms them over all cells (the mean of
    cell means; the sem from the cells' sems, which is exact for equal cell sizes)."""
    out = []
    for r in rows:
        cells = [c for c in r.get("cells", []) if c["regime"] in regimes]
        if not cells:
            raise ValueError(f"{r.get('seed')}:{r.get('module')}: no cell in {list(regimes)}")
        k = len(cells)
        sems = [c.get("return_sem") or 0.0 for c in cells]
        out.append(
            dict(
                r,
                score=float(np.mean([c["return_mean"] for c in cells])),
                score_sem=float(np.sqrt(np.sum(np.square(sems)))) / k,
                marked_score=float(np.mean([c["marked_return_mean"] for c in cells])),
                cells=cells,
            )
        )
    return out


def report(
    rows: Sequence[Dict[str, Any]],
    deltas: Sequence[float] = (0.01, 0.02, 0.05),
    comparisons: Sequence[int] = (1, 10),
) -> Dict[str, Any]:
    """The noise-floor numbers from the per-module score rows."""
    ok = [r for r in rows if r["status"] == "ok" and r["score"] is not None]
    by_seed: Dict[int, List[float]] = {}
    for r in ok:
        by_seed.setdefault(r["seed"], []).append(r["score"])
    run_scores = [float(np.mean(v)) for _s, v in sorted(by_seed.items())]
    module_scores = [r["score"] for r in ok]
    seed_summary = stats.summary(run_scores)
    sigma = seed_summary["std"]
    # One checkpoint's evaluation noise: the sem of its score, averaged over checkpoints.
    sigma_eval = (
        float(np.mean([r["score_sem"] for r in ok if r["score_sem"] is not None])) if ok else None
    )
    out: Dict[str, Any] = {
        "runs": len(run_scores),
        "rejected": len(rows) - len(ok),
        "run_score": seed_summary,
        "module_score": stats.summary(module_scores),
        "marked_run_score": stats.summary(
            [
                float(np.mean([r["marked_score"] for r in ok if r["seed"] == seed]))
                for seed in sorted(by_seed)
                if all(r.get("marked_score") is not None for r in ok)
            ]
        ),
        "sigma_seed": sigma,
        "sigma_eval": sigma_eval,
        "seeds_needed": [],
        "min_detectable": [],
        "activity": {
            k: float(np.mean(vals))
            for k in ("pass_fraction", "rejection_fraction", "unmatched_fraction")
            for vals in [
                [r["activity"][k] for r in ok if (r.get("activity") or {}).get(k) is not None]
            ]
            if vals
        },
    }
    if sigma:
        for m in comparisons:
            for d in list(deltas) + [0.5 * sigma, sigma]:
                out["seeds_needed"].append(
                    {
                        "delta": d,
                        "delta_in_sigma": d / sigma,
                        "comparisons": m,
                        "seeds": stats.seeds_needed(sigma, d, comparisons=m),
                    }
                )
            for n in (3, 5, 8, 10):
                out["min_detectable"].append(
                    {
                        "seeds": n,
                        "comparisons": m,
                        "delta": stats.min_detectable(sigma, n, comparisons=m),
                    }
                )
    return out


def render(rep: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> str:
    def pct(v):
        return "-" if v is None else f"{v:+.4%}"

    lines = [
        "| seed | module | score | sem | at the mark | pass | status |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['seed']} | {r['module']} | {pct(r['score'])} | "
            f"{r['score_sem']:.4%} | {pct(r.get('marked_score'))} | "
            f"{(r.get('activity') or {}).get('pass_fraction', 0):.2f} | {r['status']} |"
        )
    rs = rep["run_score"]
    lines += [
        "",
        f"runs: {rep['runs']}  (rejected modules: {rep['rejected']})",
        f"run score (mean of trainable modules): mean {pct(rs['mean'])}, "
        f"sd across seeds {pct(rep['sigma_seed'])}",
        f"evaluation noise of one checkpoint (mean sem): {pct(rep['sigma_eval'])}",
        f"at the mark instead (gym-CDA's NAV): mean {pct(rep['marked_run_score']['mean'])}, "
        f"sd {pct(rep['marked_run_score']['std'])}",
        "",
        "| gap to detect | gap / sd | candidates tried | seeds per arm |",
        "|---|---|---|---|",
    ]
    for s in rep["seeds_needed"]:
        lines.append(
            f"| {pct(s['delta'])} | {s['delta_in_sigma']:.2f} | {s['comparisons']} | {s['seeds']} |"
        )
    lines += ["", "| seeds per arm | candidates tried | smallest detectable gap |", "|---|---|---|"]
    for s in rep["min_detectable"]:
        lines.append(f"| {s['seeds']} | {s['comparisons']} | {pct(s['delta'])} |")
    lines.append("")
    lines.append(
        "Two-sided test at alpha 0.05, power 0.8, normal approximation; 'candidates "
        "tried' divides alpha (Bonferroni, Holm's worst case)."
    )
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("train")
    t.add_argument("--seeds", type=int, nargs="+", default=list(range(8)))
    t.add_argument("--out", default="runs/noise")
    t.add_argument("--tier", choices=sorted(TIERS), default="standard")
    t.add_argument("--parallel", type=int, default=2)
    t.add_argument("--trained-agents", type=int, default=2)
    t.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=JSON",
        help="Override a gym-CDA train_config key for every seed, e.g. "
        "--set 'exogenous={\"enabled\": true}' --set terminal_valuation=settlement.",
    )
    s = sub.add_parser("score")
    s.add_argument("--out", default="runs/noise")
    s.add_argument("--workers", type=int, default=1)
    r = sub.add_parser("report")
    r.add_argument("--out", default="runs/noise")
    r.add_argument(
        "--regimes",
        nargs="+",
        default=None,
        help="Score each module on these panel regimes only (e.g. the exogenous ones).",
    )
    c = sub.add_parser(
        "from-curve", help="the noise floor from an L0 arm's curve (each seed's last checkpoint)"
    )
    c.add_argument("curve", help="the arm's curve folder, holding seed*/curve.jsonl")
    c.add_argument("--out", required=True)
    args = p.parse_args(argv)

    if args.cmd == "train":
        train(
            args.seeds,
            args.out,
            args.tier,
            args.parallel,
            args.trained_agents,
            parse_sets(args.set),
        )
        return 0
    if args.cmd == "score":
        score_runs(args.out, args.workers)
    if args.cmd == "from-curve":
        os.makedirs(args.out, exist_ok=True)
        rows = from_curve(args.curve)
        with open(os.path.join(args.out, SCORES_FILE), "w") as fh:
            json.dump(rows, fh, indent=2, default=str)
    with open(os.path.join(args.out, SCORES_FILE)) as fh:
        rows = json.load(fh)
    regimes = getattr(args, "regimes", None)
    suffix = ""
    if regimes:
        rows = restrict(rows, regimes)
        suffix = "_" + "+".join(regimes)
    rep = report(rows)
    if regimes:
        rep["regimes"] = list(regimes)
    text = render(rep, rows)
    print(text)
    stem_json, stem_md = (os.path.splitext(n) for n in (REPORT_JSON, REPORT_MD))
    with open(os.path.join(args.out, stem_json[0] + suffix + stem_json[1]), "w") as fh:
        json.dump(rep, fh, indent=2)
    with open(os.path.join(args.out, stem_md[0] + suffix + stem_md[1]), "w") as fh:
        fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
