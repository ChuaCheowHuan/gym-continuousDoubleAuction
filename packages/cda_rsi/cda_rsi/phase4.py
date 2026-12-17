"""Phase 4 (plan §7 P4): L3, LLM code evolution, with and without self-editing (RQ4).

    python -m cda_rsi.phase4 init   --out runs/p4/fixed --arm fixed
    python -m cda_rsi.phase4 init   --out runs/p4/self_edit --arm self_edit --set islands=4
    python -m cda_rsi.phase4 run    --out runs/p4/self_edit --generations 10
    python -m cda_rsi.phase4 status --out runs/p4/self_edit
    python -m cda_rsi.phase4 report --runs runs/p4/fixed runs/p4/self_edit --out runs/p4

`init` creates an archive with the seed candidate and the default proposer. `run` resumes from
the archive. Both arms use the same settings, LLMs and evaluation: the only difference is
whether the proposer may be rewritten (`self_edit`), so RQ4's question, "does self-editing
raise the level or the rate of improvement?", is answered by comparing them.

The LLMs: DeepSeek's API is the mutator (`DEEPSEEK_API_KEY`), Claude Code on the Claude Pro
subscription is the architect (`claude` logged in; the paid API is never used). When the Pro
limit is hit, `run` either goes on with the mutator alone (`mutator_during_pause`, the default)
or stops with exit code 75; run it again later to resume.

Nothing is accepted on training return: a candidate's fitness is the frozen evaluator's score
of its trained modules, and `report` tests the best against the seed with `stats.accept`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.evaluator import stats
from cda_rsi.evolve import llm
from cda_rsi.evolve import loop as loop_mod
from cda_rsi.learner import common

REPORT_JSON, REPORT_MD = "phase4.json", "phase4.md"
EXIT_PAUSED = 75
#: `run` refused because real LLM backends are locked until isolation exists (#23, #26).
EXIT_LOCKED = 4

#: The Phase 0 noise floor, quoted when `report --noise-floor` is not given (#32).
PLACEHOLDER_SIGMA = noise_floor.PLACEHOLDER_SIGMA


def slope(values: Sequence[Optional[float]]) -> Optional[float]:
    """Least-squares slope of the defined points against their index (per generation)."""
    pts = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(pts) < 2:
        return None
    x = np.array([p[0] for p in pts], float)
    y = np.array([p[1] for p in pts], float)
    return float(np.polyfit(x, y, 1)[0])


def arm_report(state: Mapping[str, Any]) -> Dict[str, Any]:
    s = loop_mod.summary(state)
    seed = state["candidates"].get("c0000", {})
    best = s["best"]
    test = None
    if best and best.get("per_seed") and seed.get("standard_per_seed"):
        tried = sum(
            1 for c in state["candidates"].values() if c.get("fitness_standard") is not None
        )
        test = stats.accept(best["per_seed"], seed["standard_per_seed"], max(1, tried - 1))
    level = (
        None
        if best is None or s["seed_standard"] is None
        else best["fitness_standard"] - s["seed_standard"]
    )
    curve = s["best_so_far"]
    calls = sum(1 for c in state["candidates"].values() if c.get("operator"))
    return dict(
        s,
        improvement=level,
        accept=test,
        rate_per_generation=slope(curve),
        improvement_per_call=None if level is None or not calls else level / calls,
        improvement_per_usd=None if level is None or not s["spend_usd"] else level / s["spend_usd"],
        area_over_seed=None
        if s["seed_standard"] is None
        else float(sum((v - s["seed_standard"]) for v in curve if v is not None)),
    )


def report(
    states: Sequence[Mapping[str, Any]], floor: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    arms = {st["arm"]: arm_report(st) for st in states}
    compare = None
    if "fixed" in arms and "self_edit" in arms:
        a, b = arms["self_edit"], arms["fixed"]

        def diff(k):
            return None if a.get(k) is None or b.get(k) is None else a[k] - b[k]

        compare = {
            "improvement": diff("improvement"),
            "rate_per_generation": diff("rate_per_generation"),
            "area_over_seed": diff("area_over_seed"),
            "note": "one run per arm: a difference here is a single observation, not a test",
        }
    return {
        "arms": arms,
        "self_edit_vs_fixed": compare,
        "noise_floor": floor or noise_floor.floor_from(None),
    }


def render(rep: Mapping[str, Any]) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    lines = ["# Phase 4 report: L3 code evolution", ""]
    lines += [
        "| Arm | Generations | Candidates | Scored | Rejected | Failed | Proposers | Spend (USD) "
        "| Seed | Best | Improvement | Accepted | Rate per generation |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for arm, r in rep["arms"].items():
        bs = r["by_status"]
        acc = r.get("accept") or {}
        lines.append(
            f"| {arm} | {r['generation']} | {r['candidates']} | {bs.get('scored', 0)} "
            f"| {bs.get('rejected', 0)} | {bs.get('failed', 0)} | {r['proposers']} "
            f"| {r['spend_usd']:.2f} | {pct(r['seed_standard'])} "
            f"| {pct((r['best'] or {}).get('fitness_standard'))} | {pct(r['improvement'])} "
            f"| {acc.get('accepted', 'n/a')} | {pct(r['rate_per_generation'])} |"
        )
    cmp_ = rep.get("self_edit_vs_fixed")
    if cmp_:
        lines += [
            "",
            "## Self-editing against the fixed proposer (RQ4)",
            "",
            f"- Improvement, self_edit minus fixed: {pct(cmp_['improvement'])}",
            f"- Rate per generation, difference: {pct(cmp_['rate_per_generation'])}",
            f"- {cmp_['note']}.",
        ]
    nf = rep["noise_floor"]
    lines += [
        "",
        f"Noise floor: sigma {nf['sigma']:.3f} ({nf['source']})."
        + (
            " Provisional until it is re-measured in the exogenous market."
            if nf.get("provisional", True)
            else ""
        ),
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda_rsi.phase4", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--out", required=True)
    p.add_argument("--arm", choices=loop_mod.ARMS, required=True)
    p.add_argument("--set", action="append", default=[], metavar="KEY=JSON")
    p.add_argument("--seed-file", help="a seed candidate other than seeds/baseline.py")
    p = sub.add_parser("run")
    p.add_argument("--out", required=True)
    p.add_argument("--generations", type=int, default=1)
    p = sub.add_parser("status")
    p.add_argument("--out", required=True)
    p = sub.add_parser("report")
    p.add_argument("--runs", nargs="+", required=True)
    p.add_argument("--out", required=True)
    p.add_argument(
        "--noise-floor",
        default=None,
        metavar="REPORT_JSON",
        help="a noise_floor.json whose sigma_seed the report uses (default: Phase 0's placeholder)",
    )
    args = ap.parse_args(argv)
    if args.cmd in ("run",):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase4 {args.cmd}"):
            return 3
        # Checked after the gate, and not lifted by its override: real LLM backends stay
        # refused until candidate runs are isolated (#23, #26).
        try:
            lp = loop_mod.Loop(args.out)
        except llm.IsolationRequired as exc:
            print(f"refused: {exc}", file=sys.stderr, flush=True)
            return EXIT_LOCKED

    if args.cmd == "init":
        seed = None
        if args.seed_file:
            with open(args.seed_file) as fh:
                seed = fh.read()
        loop_mod.Loop.init(args.out, args.arm, noise_floor.parse_sets(args.set), seed)
        print(f"initialised {args.arm} archive in {args.out}")
        return 0
    if args.cmd == "run":
        status = lp.run(args.generations)
        print(f"status: {status}")
        return EXIT_PAUSED if status == "paused" else 0
    if args.cmd == "status":
        state = common.read_json(os.path.join(args.out, "state.json"))
        print(json.dumps(loop_mod.summary(state), indent=2, default=float))
        return 0
    states: List[Dict[str, Any]] = []
    for run in args.runs:
        st = common.read_json(os.path.join(run, "state.json"))
        if st is None:
            print(f"{run}: no state.json", file=sys.stderr)
            return 2
        states.append(st)
    rep = report(states, floor=noise_floor.floor_from(args.noise_floor))
    os.makedirs(args.out, exist_ok=True)
    common.write_json(rep, os.path.join(args.out, REPORT_JSON))
    with open(os.path.join(args.out, REPORT_MD), "w") as fh:
        fh.write(render(rep))
    print(render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
