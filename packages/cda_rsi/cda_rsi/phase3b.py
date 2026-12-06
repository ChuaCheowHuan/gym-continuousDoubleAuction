"""Phase 3b (plan §7.1.1): architecture search inside Phase 3's PBT budget (RQ8).

    python -m cda_rsi.phase3b space                                     # the encoder space
    python -m cda_rsi.phase3b search --arms ppo appo --out runs/p3b     # ASHA + evolution
    python -m cda_rsi.phase3b pbt    --arms ppo appo --out runs/p3b     # PBT seeded by it
    python -m cda_rsi.phase3b gate   --method ppo --seeds 0 1 2 3 --out runs/p3b
    python -m cda_rsi.phase3b score  --out runs/p3b --workers 4         # the gate's runs
    python -m cda_rsi.phase3b report --out runs/p3b

`search` and `pbt` share one budget: the env steps PBT would spend alone (`--pbt-set` changes
PBT's settings, `--set` the search's). `gate` trains gym-CDA's MLP and the best searched
architecture under one method on fresh seeds; `score` scores them at equal env steps and at
equal wall-clock; `report` writes `phase3b.md`. Every step resumes. Nothing is accepted on
training return (CLAUDE.md rule 2).
"""

from __future__ import annotations

import argparse
import os
from typing import Any, Dict, Optional

from cda_rsi import noise_floor, phase3
from cda_rsi.learner import arch as arch_mod
from cda_rsi.learner import archsearch, budget as budget_mod
from cda_rsi.learner import common, menu, pbt, tune

SEARCH_DIR, PBT_DIR, GATE_DIR = "search", "pbt", "gate"
REPORT_JSON, REPORT_MD = "phase3b.json", "phase3b.md"


def _state(out: str) -> Dict[str, Any]:
    state = common.read_json(os.path.join(out, SEARCH_DIR, archsearch.STATE))
    if state is None:
        raise SystemExit("run `phase3b search` first")
    return state


def report(out: str, floor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rep: Dict[str, Any] = {}
    state = common.read_json(os.path.join(out, SEARCH_DIR, archsearch.STATE))
    if state:
        rep["search"] = archsearch.summary(state)
    p = common.read_json(os.path.join(out, PBT_DIR, pbt.STATE))
    if p:
        rep["pbt"] = pbt.summary(p)
    gmeta = common.read_json(os.path.join(out, GATE_DIR, archsearch.GATE_META))
    rows = common.read_json(os.path.join(out, GATE_DIR, archsearch.GATE_SCORES), [])
    if gmeta and rows:
        rep["gate"] = dict(
            archsearch.gate_report(rows, gmeta["pairs_tried"]),
            method=gmeta["method"],
            candidates={n: arch_mod.label(c["arch"]) for n, c in gmeta["candidates"].items()},
        )
    rep["noise_floor"] = dict(floor or noise_floor.floor_from(None))
    common.write_json(rep, os.path.join(out, REPORT_JSON))
    with open(os.path.join(out, REPORT_MD), "w") as fh:
        fh.write(render(rep))
    return rep


def render(rep: Dict[str, Any]) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    lines = ["# Phase 3b report: architecture search", ""]
    nf = rep["noise_floor"]
    lines += [f"Noise floor: sigma {nf['sigma']:.1%} ({nf['source']}).", ""]
    s = rep.get("search")
    if s:
        b = s["budget"]
        lines += [
            "## Budget",
            "",
            f"Total {b['total_env_steps']:,} env steps (PBT's alone); search share "
            f"{b['search_env_steps']:,}, spent {b['spent_env_steps']:,.0f}; rungs at "
            + ", ".join(f"{r:,}" for r in b["rung_steps"])
            + f"; PBT left {b['pbt_steps_per_gen']:,} env steps per lineage-generation.",
            "",
            "## Trials",
            "",
            "| Trial | Method | Architecture | Origin | Rung | Score per rung | Params | s/iter |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for t in s["trials"]:
            params = "n/a" if t["param_count"] is None else f"{t['param_count']:,}"
            spi = "n/a" if t["s_per_iter"] is None else f"{t['s_per_iter']:.1f}"
            lines.append(
                f"| {t['trial']} | {t['arm']} | {t['arch']} | {t['origin']} | {t['rung']} | "
                + " / ".join(pct(f) for f in t["fitness"])
                + f" | {params} | {spi} |"
            )
        lines += ["", "## Bottom rung by encoder type", "", "| Type | Mean | SEM | Trials |"]
        lines.append("|---|---|---|---|")
        for k, v in s["rung0_by_type"].items():
            lines.append(f"| {k} | {pct(v['mean'])} | {pct(v['sem'])} | {v['n']} |")
        lines += ["", "## Survivors (seed PBT)", ""]
        lines += [
            f"- T{x['trial']}: {x['arm']} {x['arch']}, rung {x['rung']}, {pct(x['fitness'])}"
            for x in s["survivors"]
        ]
        lines.append("")
    if "pbt" in rep:
        lines += ["## PBT: share of lineages per encoder type", ""]
        for g, shares in enumerate(rep["pbt"]["arch_shares"]):
            lines.append(f"- gen {g}: " + ", ".join(f"{a} {x:.0%}" for a, x in shares.items()))
        best = rep["pbt"]["best"]
        if best:
            lines += [
                "",
                f"Best lineage: {best['arm']} "
                f"{arch_mod.label(best.get('arch') or arch_mod.DEFAULT)}, {pct(best['fitness'])}",
            ]
        lines.append("")
    g = rep.get("gate")
    if g:
        lines += [
            f"## Gate (RQ8) under {g['method']}: passed {g['passed']}",
            "",
            "Candidates: " + "; ".join(f"{n} = {a}" for n, a in g["candidates"].items()),
            f"Acceptance corrected for {g['pairs_tried']} pairs tried.",
            "",
        ]
        for kind, b in g["budgets"].items():
            lines += [
                f"### At equal {kind.replace('_', ' ')}",
                "",
                "| Candidate | Mean | SEM | Seeds |",
                "|---|---|---|---|",
            ]
            for n, v in b["candidates"].items():
                lines.append(f"| {n} | {pct(v['mean'])} | {pct(v['sem'])} | {v['n']} |")
            lines += ["", "| Test | Diff | Wins | p | Accepted |", "|---|---|---|---|---|"]
            for name, t in b["tests"].items():
                acc = t["accept"]
                p = "n/a" if acc["p"] is None else f"{acc['p']:.3f}"
                lines.append(
                    f"| {name} | {pct(t['diff']['mean'])} | {t['wins']}/{len(t['seeds'])} | "
                    f"{p} | {acc['accepted']} |"
                )
            lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m cda_rsi.phase3b", description=__doc__.split("\n")[0]
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    def common_args(sp):
        sp.add_argument("--out", required=True)
        sp.add_argument("--tier", default="standard", choices=list(noise_floor.TIERS))
        sp.add_argument("--trained-agents", type=int, default=2)
        sp.add_argument("--workers", type=int, default=1, help="processes for the evaluator")
        sp.add_argument(
            "--pretrained", default=None, help="pretrained-encoder dir for jepa architectures"
        )

    sub.add_parser("space", help="list the encoder types and their spaces")
    se = sub.add_parser("search", help="ASHA over (method, architecture) pairs")
    common_args(se)
    se.add_argument("--arms", nargs="+", default=["ppo"], choices=list(menu.ARMS))
    se.add_argument(
        "--types",
        nargs="+",
        default=None,
        choices=arch_mod.types(),
        help="encoder types (default: every installed one)",
    )
    se.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    se.add_argument("--pbt-set", action="append", default=[], metavar="KEY=VALUE")

    pb = sub.add_parser("pbt", help="PBT seeded with the survivors, in the budget left")
    common_args(pb)
    pb.add_argument("--arms", nargs="+", default=None, choices=list(menu.ARMS))

    ga = sub.add_parser("gate", help="train the MLP and the best architecture on fresh seeds")
    common_args(ga)
    ga.add_argument("--method", default="ppo", choices=list(menu.ARMS))
    ga.add_argument("--seeds", nargs="+", type=int, default=[0, 1, 2, 3])
    ga.add_argument("--finalists", type=int, default=1)
    ga.add_argument("--env-steps", type=int, default=phase3.DEFAULT_ENV_STEPS)
    ga.add_argument("--wall-s", type=float, default=None)
    ga.add_argument("--chunk-iters", type=int, default=10)
    ga.add_argument("--tune-dir", default=None, help="Phase 3's tune/ dir, for the MLP's settings")

    sc = sub.add_parser("score", help="score the gate's runs at both budgets")
    sc.add_argument("--out", required=True)
    sc.add_argument("--workers", type=int, default=1)

    rp = sub.add_parser("report")
    rp.add_argument("--out", required=True)
    rp.add_argument(
        "--noise-floor",
        default=None,
        metavar="REPORT_JSON",
        help="a noise_floor.json whose sigma_seed the report uses (default: Phase 0's placeholder)",
    )

    args = p.parse_args(argv)
    if args.cmd in ("search", "pbt", "gate"):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase3b {args.cmd}"):
            return 3
    if args.cmd == "space":
        for kind, space in arch_mod.SPACE.items():
            mark = "" if arch_mod.available(kind) else f"  [needs {arch_mod.REQUIRES[kind]}]"
            print(f"{kind}{mark}")
            for k, dim in space.items():
                print(f"    {k:16s} {dim}")
        return 0
    if args.cmd == "search":
        kinds = args.types or [k for k in arch_mod.types() if arch_mod.available(k)]
        cfg = archsearch.settings(noise_floor.parse_sets(args.set))
        pcfg = pbt.settings(noise_floor.parse_sets(args.pbt_set))
        trainer = archsearch.make_trainer(
            args.tier,
            args.trained_agents,
            args.workers,
            int(cfg["chunk_iters"]),
            int(cfg["base_seed"]),
            phase3._extra(phase3.default_weights(args.out)),
            args.pretrained,
        )
        state = archsearch.search(
            args.arms, kinds, os.path.join(args.out, SEARCH_DIR), cfg, pcfg, trainer
        )
        for s in archsearch.survivors(state):
            print(f"survivor T{s['trial']}: {s['arm']} {arch_mod.label(s['arch'])}", flush=True)
        return 0
    if args.cmd == "pbt":
        state = _state(args.out)
        archsearch.run_pbt(
            state,
            args.arms or state["arms"],
            os.path.join(args.out, PBT_DIR),
            args.tier,
            args.trained_agents,
            args.workers,
            pretrained=args.pretrained,
        )
        return 0
    if args.cmd == "gate":
        state = _state(args.out)
        tuned = tune.best_params(args.tune_dir, [args.method])[args.method] if args.tune_dir else {}
        archsearch.gate_run(
            state,
            args.method,
            args.seeds,
            os.path.join(args.out, GATE_DIR),
            budget_mod.Budget(env_steps=int(args.env_steps), wall_s=args.wall_s),
            args.tier,
            args.trained_agents,
            args.chunk_iters,
            tuned,
            args.finalists,
            pretrained=args.pretrained,
        )
        return 0
    if args.cmd == "score":
        archsearch.gate_score(os.path.join(args.out, GATE_DIR), args.workers)
        return 0
    if args.cmd == "report":
        print(render(report(args.out, floor=noise_floor.floor_from(args.noise_floor))))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
