"""Phase 3 (plan §7 P3): which learning method works best here, at equal compute? (RQ3)

The L2 level chooses the learning method L0 runs. The menu (`learner.menu`) is PPO, APPO,
APPO reusing more old data (the off-policy entry), IMPALA, PPO with cda_disco_rl's components,
Disco103, PPO and APPO with Continual Backprop, and a learned PPO objective meta-trained here.
Every arm trains in Phase 1's exogenous market, settled at the fundamental.

    python -m cda_rsi.phase3 menu
    (without --arms: ppo, ppo_cbp, ppo_discorl and sac, those installed; the rest run when named)
    python -m cda_rsi.phase3 tune   --arms ppo appo impala --trials 8 --out runs/p3
    python -m cda_rsi.phase3 meta   --out runs/p3                     # meta-train the learned rule
    python -m cda_rsi.phase3 run    --arms ppo appo impala learned_rule --seeds 0 1 2 3 --out runs/p3
    python -m cda_rsi.phase3 score  --out runs/p3 --workers 4
    python -m cda_rsi.phase3 pbt    --arms ppo appo appo_replay impala --out runs/p3
    python -m cda_rsi.phase3 league build --out runs/p3 --workers 4   # mixed-method cross-play
    python -m cda_rsi.phase3 league train --out runs/p3
    python -m cda_rsi.phase3 report --out runs/p3

Fair comparison (plan §2.1): every arm gets the same tuning budget (`tune`: the same number of
trials, trial 0 its defaults), and every run trains until it has sampled `--env-steps` and, if
given, trained `--wall-s` seconds; `score` then scores each run at its last checkpoint within
each budget, so arms are compared at equal env steps and at equal wall-clock. Every step
resumes. Nothing is accepted on training return: only the frozen evaluator's score, with
`stats.accept` and the seed count from the noise floor (CLAUDE.md rule 2).
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.evaluator import stats
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import common, league, menu, meta, pbt, tune

#: The arms a run takes when `--arms` is not given (the priorities plan's P7 cut, 2026-12-04):
#: APPO, its replay variant, appo_cbp and IMPALA are retired from the default, because APPO's
#: learner lagged its sampler and barely updated in short runs; disco103 and learned_rule wait
#: until L0 beats passive. Retired arms stay in the menu and run when named.
DEFAULT_ARMS = ("ppo", "ppo_cbp", "ppo_discorl", "sac")


def default_arms() -> list:
    """`DEFAULT_ARMS` that are installed here (cda-cbp, cda-discorl, gym-CDA's SAC)."""
    return [a for a in DEFAULT_ARMS if menu.available(a)]


TUNE_DIR, META_DIR, PBT_DIR, LEAGUE_DIR, COMPARE_DIR = "tune", "meta", "pbt", "league", "compare"
SCORES = "scores.json"
REPORT_JSON, REPORT_MD = "phase3.json", "phase3.md"

#: The standard tier's PPO run: 30 iterations of 4 episodes of 512 steps.
DEFAULT_ENV_STEPS = 30 * 4 * 512

#: The Phase 0 noise floor, quoted when `report --noise-floor` is not given (#32).
PLACEHOLDER_SIGMA = noise_floor.PLACEHOLDER_SIGMA
PLACEHOLDER_SEEDS = noise_floor.PLACEHOLDER_SEEDS


def _extra(learned_weights: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """Per-arm extra overrides: the meta-trained weights for `learned_rule`, if given."""
    if not learned_weights:
        return {}
    from cda_rsi.learner import learned_rule

    w = meta.load_theta(learned_weights)
    return {"learned_rule": {"extension_settings": {learned_rule.NAME: {"weights": w}}}}


def default_weights(out: str) -> Optional[str]:
    path = os.path.join(out, META_DIR, meta.THETA)
    return path if os.path.exists(path) else None


# --------------------------------------------------------------------------- the comparison


def run_compare(
    arms: Sequence[str],
    seeds: Sequence[int],
    out: str,
    budget: budget_mod.Budget,
    tier: str,
    trained: int,
    chunk_iters: int,
    learned_weights: Optional[str],
) -> None:
    menu.check(arms)
    params = tune.best_params(os.path.join(out, TUNE_DIR), arms)
    extra = _extra(learned_weights)
    if "learned_rule" in arms and not learned_weights:
        print("learned_rule: no meta-trained weights given or found; it trains as PPO", flush=True)
    common.write_json(
        {
            "arms": list(arms),
            "seeds": list(seeds),
            "budget": budget.to_dict(),
            "tier": tier,
            "params": params,
            "learned_weights": learned_weights,
        },
        os.path.join(out, COMPARE_DIR, "compare_meta.json"),
    )
    for arm in arms:
        for seed in seeds:
            rdir = os.path.join(out, COMPARE_DIR, arm, f"seed{seed}")
            os.makedirs(rdir, exist_ok=True)
            overrides = menu.merge(
                menu.materialize(arm, params[arm], extra.get(arm)),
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
            print(f"{arm} seed {seed}: trained", flush=True)


def score_compare(
    out: str, workers: int, split: str = "validation", unseal_test=None
) -> List[Dict[str, Any]]:
    meta_info = common.read_json(os.path.join(out, COMPARE_DIR, "compare_meta.json"))
    if meta_info is None:
        raise FileNotFoundError("run `phase3 run` first")
    b = meta_info["budget"]
    path = os.path.join(out, SCORES if split == "validation" else f"scores_{split}.json")
    rows: List[Dict[str, Any]] = common.read_json(path, [])
    done = {(r["arm"], r["seed"], r["budget"], r["module"]) for r in rows}
    kinds = [("env_steps", b["env_steps"])] + ([("wall_s", b["wall_s"])] if b.get("wall_s") else [])
    for arm in meta_info["arms"]:
        for seed in meta_info["seeds"]:
            train_dir = os.path.join(out, COMPARE_DIR, arm, f"seed{seed}", "train")
            prog = budget_mod.progress_rows(train_dir, f"seed{seed}")
            if not prog:
                continue
            for kind, limit in kinds:
                pick = budget_mod.select(prog, **{kind: limit})
                if pick is None:
                    continue
                ckpt = budget_mod.checkpoint_path(train_dir, pick["iteration"])
                todo = [
                    m
                    for m in noise_floor.trainable_modules(ckpt)
                    if (arm, seed, kind, m) not in done
                ]
                if not todo:
                    continue
                for r in common.score_checkpoint(
                    ckpt, f"{arm}/seed{seed}/{kind}", workers, split, unseal_test
                ):
                    rows.append(
                        dict(
                            r,
                            arm=arm,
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


# --------------------------------------------------------------------------- report


def by_seed(rows: Sequence[Dict[str, Any]], kind: str) -> Dict[str, Dict[int, float]]:
    """`{arm: {seed: mean score over the run's modules}}` at one budget; a rejected module drops
    its run."""
    runs: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["budget"] == kind:
            runs.setdefault((r["arm"], int(r["seed"])), []).append(r)
    out: Dict[str, Dict[int, float]] = {}
    for (arm, seed), rs in runs.items():
        f = common.fitness(rs)
        if f is not None:
            out.setdefault(arm, {})[seed] = f
    return out


def compare(final: Dict[str, Dict[int, float]], baseline: str = "ppo") -> Dict[str, Any]:
    """Every arm against `baseline`: paired by seed, and `stats.accept` corrected for the arms."""
    others = [a for a in sorted(final) if a != baseline]
    tests = {}
    for arm in others:
        if baseline not in final:
            break
        seeds = sorted(set(final[arm]) & set(final[baseline]))
        diffs = [final[arm][s] - final[baseline][s] for s in seeds]
        tests[f"{arm}-{baseline}"] = {
            "seeds": seeds,
            "diff": stats.summary(diffs),
            "wins": int(sum(d > 0 for d in diffs)),
            "accept": stats.accept(
                list(final[arm].values()), list(final[baseline].values()), max(1, len(others))
            ),
        }
    return tests


def report(out: str, floor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = common.read_json(os.path.join(out, SCORES), [])
    rep: Dict[str, Any] = {"budgets": {}}
    for kind in sorted({r["budget"] for r in rows}):
        final = by_seed(rows, kind)
        seeds = min((len(v) for v in final.values()), default=0)
        rep["budgets"][kind] = {
            "arms": {a: stats.summary(list(v.values())) for a, v in sorted(final.items())},
            "tests": compare(final),
            "wall_s": {
                a: float(
                    np.mean([r["wall_s"] for r in rows if r["arm"] == a and r["budget"] == kind])
                )
                for a in sorted(final)
            },
            "env_steps": {
                a: float(
                    np.mean([r["env_steps"] for r in rows if r["arm"] == a and r["budget"] == kind])
                )
                for a in sorted(final)
            },
            "seeds_per_arm": seeds,
            # Runs scored on weights their Learner never updated (budget.progress_rows).
            "untrained": sorted(
                {
                    f"{r['arm']}/seed{r['seed']}"
                    for r in rows
                    if r["budget"] == kind and r.get("trained_steps", 1) == 0
                }
            ),
        }
    n_arms = max((len(b["arms"]) for b in rep["budgets"].values()), default=0)
    seeds = min((b["seeds_per_arm"] for b in rep["budgets"].values()), default=0)
    floor = floor or noise_floor.floor_from(None)
    rep["noise_floor"] = {
        **floor,
        "min_detectable": stats.min_detectable(
            floor["sigma"], seeds, comparisons=max(1, n_arms - 1)
        )
        if seeds >= 2
        else None,
    }
    tuned = common.read_json(os.path.join(out, TUNE_DIR, tune.RESULTS))
    if tuned:
        arms = sorted({t["arm"] for t in tuned["trials"].values()})
        rep["tuning"] = {
            a: {
                "trials": sum(1 for t in tuned["trials"].values() if t["arm"] == a),
                "best": tune.best(tuned, a),
            }
            for a in arms
        }
        for a in rep["tuning"].values():
            if a["best"]:
                a["best"] = {k: a["best"][k] for k in ("trial", "params", "fitness")}
    state = common.read_json(os.path.join(out, PBT_DIR, pbt.STATE))
    if state:
        rep["pbt"] = pbt.summary(state)
    m = common.read_json(os.path.join(out, META_DIR, meta.STATE))
    if m:
        rep["meta"] = {
            "generations": m["generation"],
            "theta": m["theta"],
            "features": m["features"],
            "mean_fitness": [
                float(np.mean([c["fitness"] for c in h["candidates"] if c["fitness"] is not None]))
                if any(c["fitness"] is not None for c in h["candidates"])
                else None
                for h in m["history"]
            ],
        }
    lg = common.read_json(os.path.join(out, LEAGUE_DIR, league.RESULT))
    if lg:
        rep["league"] = lg["methods"]
    common.write_json(rep, os.path.join(out, REPORT_JSON))
    with open(os.path.join(out, REPORT_MD), "w") as fh:
        fh.write(render(rep))
    return rep


def render(rep: Dict[str, Any]) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    lines = ["# Phase 3 report", ""]
    nf = rep["noise_floor"]
    lines += [
        f"Noise floor: sigma {nf['sigma']:.1%} ({nf['source']})"
        + (
            "; provisional until re-measured in the exogenous market"
            if nf.get("provisional", True)
            else ""
        )
        + f". Smallest gap these seeds detect: {pct(nf['min_detectable'])}.",
        "",
    ]
    for kind, b in rep["budgets"].items():
        lines += [
            f"## At equal {kind.replace('_', ' ')}",
            "",
            "| Arm | Mean | SEM | Seeds | Env steps | Wall s |",
            "|---|---|---|---|---|---|",
        ]
        for a, s in b["arms"].items():
            lines.append(
                f"| {a} | {pct(s['mean'])} | {pct(s['sem'])} | {s['n']} | "
                f"{b['env_steps'][a]:,.0f} | {b['wall_s'][a]:,.0f} |"
            )
        lines += ["", "| Test | Diff | Wins | p | Accepted |", "|---|---|---|---|---|"]
        for name, t in b["tests"].items():
            acc = t["accept"]
            p = "n/a" if acc["p"] is None else f"{acc['p']:.3f}"
            lines.append(
                f"| {name} | {pct(t['diff']['mean'])} | {t['wins']}/{len(t['seeds'])} | {p} | {acc['accepted']} |"
            )
        if b.get("untrained"):
            lines += [
                "",
                "Untrained at this budget (scored on initial weights): "
                + ", ".join(b["untrained"]),
            ]
        lines.append("")
    if "tuning" in rep:
        lines += ["## Tuning", "", "| Arm | Trials | Best trial | Score |", "|---|---|---|---|"]
        for a, t in rep["tuning"].items():
            best = t["best"] or {}
            lines.append(
                f"| {a} | {t['trials']} | {best.get('trial', 'n/a')} | {pct(best.get('fitness'))} |"
            )
        lines.append("")
    if "pbt" in rep:
        lines += ["## PBT: share of lineages per arm", ""]
        for g, shares in enumerate(rep["pbt"]["arm_shares"]):
            lines.append(f"- gen {g}: " + ", ".join(f"{a} {s:.0%}" for a, s in shares.items()))
        lines += ["", f"Method switches: {len(rep['pbt']['switches'])}", ""]
    if "meta" in rep:
        lines += ["## Learned rule", "", "| Feature | Weight |", "|---|---|"]
        lines += [
            f"| {f} | {w:+.3f} |" for f, w in zip(rep["meta"]["features"], rep["meta"]["theta"])
        ]
        lines.append("")
    if "league" in rep:
        lg = rep["league"]
        lines += [
            "## Mixed-method league",
            "",
            "| Row vs column | " + " | ".join(lg["arms"]) + " | Nash |",
            "|---" * (len(lg["arms"]) + 2) + "|",
        ]
        for i, a in enumerate(lg["arms"]):
            lines.append(
                f"| {a} | "
                + " | ".join(pct(v) for v in lg["matrix"][i])
                + f" | {lg['nash'][a]:.2f} |"
            )
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- command line


def _budget(args) -> budget_mod.Budget:
    return budget_mod.Budget(env_steps=int(args.env_steps), wall_s=args.wall_s)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m cda_rsi.phase3", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def common_args(sp, arms=True):
        sp.add_argument("--out", required=True)
        sp.add_argument("--tier", default="standard", choices=list(noise_floor.TIERS))
        sp.add_argument("--trained-agents", type=int, default=2)
        sp.add_argument("--workers", type=int, default=1, help="processes for the evaluator")
        if arms:
            sp.add_argument(
                "--arms",
                nargs="+",
                default=None,
                choices=list(menu.ARMS),
                help=f"default: those of {', '.join(DEFAULT_ARMS)} that are installed",
            )

    sub.add_parser("menu", help="list the arms")
    t = sub.add_parser("tune", help="the same random-search budget for every arm")
    common_args(t)
    t.add_argument("--trials", type=int, default=8)
    t.add_argument("--env-steps", type=int, default=DEFAULT_ENV_STEPS // 3)
    t.add_argument("--wall-s", type=float, default=None)
    t.add_argument("--chunk-iters", type=int, default=10)
    t.add_argument("--seed", type=int, default=1000, help="the tuning seed (not a comparison seed)")
    t.add_argument("--base-seed", type=int, default=20261202)

    r = sub.add_parser("run", help="train every arm to the budget, with its tuned settings")
    common_args(r)
    r.add_argument("--seeds", nargs="+", type=int, default=[0, 1])
    r.add_argument("--env-steps", type=int, default=DEFAULT_ENV_STEPS)
    r.add_argument("--wall-s", type=float, default=None, help="also train to this many seconds")
    r.add_argument("--chunk-iters", type=int, default=10)
    r.add_argument(
        "--learned-weights", default=None, help="theta.json (default: OUT/meta/theta.json)"
    )

    s = sub.add_parser("score", help="score each run at equal env steps and at equal wall-clock")
    common_args(s, arms=False)
    s.add_argument("--unseal-test", default=None, metavar="REASON")

    pb = sub.add_parser("pbt", help="population-based training over the menu")
    common_args(pb)
    pb.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")

    me = sub.add_parser("meta", help="meta-train the learned rule with evolution strategies")
    common_args(me, arms=False)
    me.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")

    lg = sub.add_parser("league", help="mixed-method league: cross-play, then train in it")
    lg.add_argument("step", choices=["build", "train"])
    common_args(lg)
    lg.add_argument("--steps", type=int, default=256, help="episode length for cross-play")
    lg.add_argument("--episodes", type=int, default=2, help="episodes per pair")
    lg.add_argument("--env-steps", type=int, default=DEFAULT_ENV_STEPS // 3)
    lg.add_argument("--wall-s", type=float, default=None)
    lg.add_argument("--chunk-iters", type=int, default=10)
    lg.add_argument(
        "--learned-weights", default=None, help="theta.json (default: OUT/meta/theta.json)"
    )
    lg.add_argument("--base-seed", type=int, default=20261205)

    rp = sub.add_parser("report")
    rp.add_argument("--out", required=True)
    rp.add_argument(
        "--noise-floor",
        default=None,
        metavar="REPORT_JSON",
        help="a noise_floor.json whose sigma_seed the report uses (default: Phase 0's placeholder)",
    )

    args = p.parse_args(argv)
    if getattr(args, "arms", False) is None:
        args.arms = default_arms()
    if args.cmd in ("tune", "run", "pbt", "meta", "league"):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase3 {args.cmd}"):
            return 3
    if args.cmd == "menu":
        for name, arm in menu.ARMS.items():
            mark = "" if menu.available(name) else f"  [needs {arm['requires']}]"
            print(f"{name:13s} {arm['about']}{mark}")
        return 0
    if args.cmd == "tune":
        tune.run(
            args.arms,
            args.trials,
            _budget(args),
            os.path.join(args.out, TUNE_DIR),
            args.tier,
            args.trained_agents,
            args.chunk_iters,
            args.workers,
            args.seed,
            args.base_seed,
        )
        return 0
    if args.cmd == "run":
        weights = args.learned_weights or default_weights(args.out)
        run_compare(
            args.arms,
            args.seeds,
            args.out,
            _budget(args),
            args.tier,
            args.trained_agents,
            args.chunk_iters,
            weights,
        )
        return 0
    if args.cmd == "score":
        split = "test" if args.unseal_test else "validation"
        score_compare(args.out, args.workers, split, args.unseal_test)
        return 0
    if args.cmd == "pbt":
        cfg = pbt.settings(noise_floor.parse_sets(args.set))
        pbt.run(
            args.arms,
            os.path.join(args.out, PBT_DIR),
            args.tier,
            args.trained_agents,
            args.workers,
            cfg,
        )
        return 0
    if args.cmd == "meta":
        cfg = meta.settings(noise_floor.parse_sets(args.set))
        meta.run(
            os.path.join(args.out, META_DIR), args.tier, args.trained_agents, args.workers, cfg
        )
        return 0
    if args.cmd == "league":
        rows = common.read_json(os.path.join(args.out, SCORES))
        if not rows:
            raise SystemExit("run `phase3 score` first: the league is built from the scored runs")
        ckpts = league.checkpoints_from(rows)
        ckpts = {a: c for a, c in ckpts.items() if a in args.arms}
        out = os.path.join(args.out, LEAGUE_DIR)
        if args.step == "build":
            res = league.build(
                ckpts,
                out,
                league.default_protocol(),
                args.steps,
                args.episodes,
                args.workers,
                args.base_seed,
            )
            print(json.dumps(res["methods"], indent=2))
        else:
            params = tune.best_params(os.path.join(args.out, TUNE_DIR), list(ckpts))
            extra = _extra(args.learned_weights or default_weights(args.out))
            league.train_in(
                list(ckpts),
                params,
                ckpts,
                out,
                _budget(args),
                args.tier,
                args.trained_agents,
                args.chunk_iters,
                args.workers,
                extra,
            )
        return 0
    if args.cmd == "report":
        print(render(report(args.out, floor=noise_floor.floor_from(args.noise_floor))))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
