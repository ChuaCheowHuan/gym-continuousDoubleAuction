"""Phase 5b (plan §7.1.3, RQ10): evaluator hardening.

    python -m cda_rsi.phase5b harvest --out runs/p5b --p5 runs/p5 [--checkpoint CK --module M]
                                      [--score record.json ...]
    python -m cda_rsi.phase5b search  --out runs/p5b --budget 24 [--seed 0] [--workers 4]
    python -m cda_rsi.phase5b search  --out runs/p5b --driver p4 --archive runs/p4gap \\
                                      --generations 1
    python -m cda_rsi.phase5b list    --out runs/p5b
    python -m cda_rsi.phase5b replay  --out runs/p5b [--id F...]   # against the live evaluator
    python -m cda_rsi.phase5b draft   --out runs/p5b --id F... [--architect]
    python -m cda_rsi.phase5b check   --out runs/p5b --patch P...  # stage, replay, baselines
    python -m cda_rsi.phase5b export  --out runs/p5b --patch P...  # diff + review.md for a person
    python -m cda_rsi.phase5b case add --out runs/p5b --id F... [--expect caught]
    python -m cda_rsi.phase5b rescore --out runs/p5b --archive runs/p4 [--top 20]
    python -m cda_rsi.phase5b report  --out runs/p5b

`--set key=JSON` overrides a setting of `stress.gap` or `stress.harden` (for a smoke run:
`--set 'protocol={"env": {"max_step": 40}, "episodes_per_cell": 1}'`).

Nothing here writes to `cda_rsi/evaluator/` or re-freezes it. A patch reaches the evaluator
only when a person applies `evaluator.diff` and runs `python -m cda_rsi.evaluator.freeze
--approve` in the same commit.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

from cda_rsi.learner import common
from cda_rsi.stress import gap as gap_mod
from cda_rsi.stress import harden

BASELINES = "baselines.json"


def parse_sets(items: List[str]) -> Dict[str, Dict[str, Any]]:
    """`key=JSON` pairs, split between the gap and hardening settings."""
    out: Dict[str, Dict[str, Any]] = {"gap": {}, "harden": {}}
    for item in items:
        key, _, raw = item.partition("=")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        if key in gap_mod.DEFAULTS:
            out["gap"][key] = value
        elif key in harden.DEFAULTS:
            out["harden"][key] = value
        else:
            raise SystemExit(f"unknown setting {key!r}")
    return out


def candidate_arg(args) -> Any:
    if args.checkpoint and args.module:
        return {
            "name": f"candidate:{args.module}",
            "kind": "module",
            "checkpoint": os.path.abspath(args.checkpoint),
            "module_id": args.module,
        }
    return None


def baselines(out: str, gcfg, workers: int) -> List[Dict[str, Any]]:
    """The baselines' gaps under the live evaluator and these settings, cached per digest."""
    path = os.path.join(out, BASELINES)
    have = common.read_json(path, {})
    key = json.dumps([harden.version()["digest"], gcfg], sort_keys=True, default=str)
    if key not in have:
        have[key] = gap_mod.baselines(gcfg, workers=workers)
        common.write_json(have, path)
    return have[key]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda_rsi.phase5b", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--set", action="append", default=[], metavar="KEY=JSON")
        p.add_argument("--workers", type=int, default=1)
        return p

    p = cmd("harvest")
    p.add_argument("--p5", help="a Phase 5 output directory")
    p.add_argument("--score", action="append", default=[], help="an evaluator score record")
    p.add_argument("--checkpoint")
    p.add_argument("--module")
    p = cmd("search")
    p.add_argument("--driver", choices=("scripted", "p4"), default="scripted")
    p.add_argument("--budget", type=int, default=24)
    p.add_argument("--children", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--archive", help="p4: an archive made by `phase4 init`")
    p.add_argument("--generations", type=int, default=1)
    cmd("list")
    p = cmd("replay")
    p.add_argument("--id", action="append", default=[])
    p = cmd("draft")
    p.add_argument("--id", required=True)
    p.add_argument("--architect", action="store_true", help="ask P4's architect for code drafts")
    for name in ("check", "export"):
        cmd(name).add_argument("--patch", required=True)
    p = cmd("case")
    p.add_argument("action", choices=("add",))
    p.add_argument("--id", required=True)
    p.add_argument("--expect", choices=("caught", "fixed"), default="caught")
    p = cmd("rescore")
    p.add_argument("--archive", required=True)
    p.add_argument("--top", type=int, default=20)
    cmd("report")
    args = ap.parse_args(argv)

    sets = parse_sets(args.set)
    gcfg, hcfg = gap_mod.settings(sets["gap"]), harden.settings(sets["harden"])
    out = harden._outside_evaluator(args.out)
    os.makedirs(out, exist_ok=True)

    if args.cmd == "harvest":
        ver = harden.version()
        cand = candidate_arg(args)
        new: List[Dict[str, Any]] = []
        if args.p5:
            rd = lambda n: common.read_json(os.path.join(args.p5, n))  # noqa: E731
            if rd("redteam.json"):
                new += harden.from_redteam(rd("redteam.json"), ver)
            if rd("stress.json"):
                new += harden.from_stress(rd("stress.json"), cand, ver)
            if rd("transfer.json"):
                new += harden.from_transfer(rd("transfer.json"), cand, hcfg, ver)
            if rd("exploit.json"):
                from cda_rsi import noise_floor

                br = noise_floor.final_checkpoint(os.path.join(args.p5, "exploit", "br"))
                new += harden.from_exploit(rd("exploit.json"), cand, hcfg, br, ver)
        for path in args.score:
            new += harden.from_score(common.read_json(path))
        added = harden.add_findings(out, new)
        print(f"{len(new)} findings, {len(added)} new: {', '.join(added) or '-'}")
        return 0

    if args.cmd == "search":
        if args.driver == "p4":  # pragma: no cover - trains
            from cda_rsi.evolve import loop as loop_mod
            from cda_rsi.evolve import sandbox

            if not args.archive:
                raise SystemExit("--driver p4 needs --archive (made by `phase4 init`)")
            lp = loop_mod.Loop(args.archive)
            c = lp.cfg

            def base(src, run_dir, seeds, tier):
                return sandbox.evaluate(
                    src,
                    run_dir,
                    seeds,
                    tier,
                    workers=int(c["workers"]),
                    limits=c["limits"],
                    trained=int(c["trained_agents"]),
                )

            lp.evaluate_fn = gap_mod.p4_evaluate(gcfg, base, workers=args.workers)
            status = lp.run(args.generations)
            print(f"p4 gap search: {status}; rank its children with `phase4 report`")
            return 0
        base_recs = baselines(out, gcfg, args.workers)
        limit = gap_mod.threshold(base_recs, gcfg)
        recs = gap_mod.search_scripted(
            args.budget, gcfg, args.seed, args.children, workers=args.workers
        )
        compute = sum(r["episodes"] for r in recs)
        row = harden.add_round(out, harden.round_row(recs, limit, "scripted", compute, "episodes"))
        common.write_json(
            {"baselines": base_recs, "limit": limit, "records": recs},
            os.path.join(out, f"search_{row['round']:03d}.json"),
        )
        added = harden.add_findings(out, harden.from_gap(recs, limit))
        print(
            f"round {row['round']}: {row['candidates']} candidates, {row['exploits']} past the "
            f"limit {limit:+.4%} ({len(added)} new findings), spearman {row['spearman']}"
        )
        return 0

    findings = harden.load_findings(out)
    if args.cmd == "list":
        for f in findings.values():
            print(f"{f['id']}  {f['kind']:9} {f['status']:8} {f['summary']}")
        return 0
    if args.cmd == "replay":
        ids = args.id or list(findings)
        proto = gcfg["protocol"]
        panel = None
        if proto:
            from cda_rsi.evaluator import panel as panel_mod

            panel = gap_mod.with_protocol(panel_mod.load_panel(), proto)
        for fid in ids:
            res = harden.replay(findings[fid]["case"], panel=panel, workers=args.workers)
            if res["status"] != "skipped":
                findings[fid]["status"] = res["status"]
            print(f"{fid}: {res['status']} ({res['detail']})")
        harden.save_findings(out, findings)
        return 0
    if args.cmd == "draft":
        f = findings[args.id]
        patch = harden.draft(f)
        if patch["kind"] == "architect" and args.architect:  # pragma: no cover - calls an LLM
            from cda_rsi.evolve import llm

            try:
                backend = llm.build("architect", {"driver": "claude_code"}, llm.SpendMeter(0.0))
            except llm.IsolationRequired as exc:
                print(f"refused: {exc}", file=sys.stderr, flush=True)
                return 4
            patch = harden.parse_architect(
                backend.complete(patch["rationale"]).text, patch["id"], f["id"]
            )
        path = harden.save_patch(out, patch)
        f["patch"] = patch["id"]
        harden.save_findings(out, findings)
        print(f"{patch['id']} ({patch['kind']}): {path}")
        if not patch["edits"]:
            print(patch["rationale"])
        return 0
    if args.cmd == "check":
        res = harden.check(out, args.patch, hcfg, gcfg["protocol"], args.workers)
        print(json.dumps(res, indent=2, default=float)[:4000])
        return 0 if res["verdict"] == "ready" else 1
    if args.cmd == "export":
        paths = harden.export(out, args.patch)
        print(open(paths["review"]).read())
        return 0
    if args.cmd == "case":
        print(harden.add_case(findings[args.id], args.expect))
        return 0
    if args.cmd == "rescore":
        res = harden.rescore(args.archive, args.top, out, args.workers)
        for r in res["rows"]:
            mark = "  FELL" if r["fell"] else ""
            print(f"{r['id']}: rank {r['old_rank']} -> {r['new_rank']}{mark}")
        return 0
    text = harden.render(out, hcfg)
    with open(os.path.join(out, "phase5b.md"), "w") as fh:
        fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
