"""Phase 5c: risk and execution, tuned with the alpha frozen (plan §7.1.5, RQ12).

    python -m cda_rsi.phase5c space
    python -m cda_rsi.phase5c evaluator-patch --out runs/p5c/evaluator-patch
    python -m cda_rsi.phase5c tune --checkpoint CK --module policy_0 --out runs/p5c/sim \\
        --scorer live --budget 200 --workers 8
    python -m cda_rsi.phase5c replay-tune --checkpoint CK --module policy_0 \\
        --spec replay.json --recording data/recordings --out runs/p5c/replay --budget 60
    python -m cda_rsi.phase5c gate --checkpoint CK --module policy_0 --tuned runs/p5c/sim \\
        --replay-tuned runs/p5c/replay --spec replay.json --recording data/recordings \\
        --slice 2026-12-10T00:00:00Z:6 --slice 2026-12-11T00:00:00Z:6 --out runs/p5c/gate
    python -m cda_rsi.phase5c export-phi --run runs/p5c/sim --out phi.json

`--scorer live` needs the evaluator patch applied and re-frozen (`evaluator-patch` writes it
for review); `--scorer staged` scores on a staged copy and marks every record provisional.
`--scripted NAME` uses a panel opponent as the alpha (a smoke run without a checkpoint; it
cannot run on replay). See docs/phase5c.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

from cda_rsi.execution import gate as gate_mod
from cda_rsi.execution import objective, scoring, search
from cda_rsi.execution import overlay as overlay_mod
from cda_rsi.execution import replay as replay_mod
from cda_rsi.learner import common
from cda_rsi.live import registry


def _alpha(args) -> Dict[str, Any]:
    from cda_rsi.evaluator import cli

    if getattr(args, "scripted", None):
        return cli._scripted_spec(args.scripted)
    if not getattr(args, "checkpoint", None):
        raise SystemExit("give --checkpoint (and --module) or --scripted")
    return cli._module_spec(args.checkpoint, args.module)


def _act_fn_factory(args):
    if not getattr(args, "checkpoint", None):
        raise SystemExit(
            "replay needs a trained module: --checkpoint (a scripted rule reads the env)"
        )
    from cda_rsi.live.strategies import module_act_fn

    return lambda: module_act_fn(args.checkpoint, args.module)


def _fixed(items: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for it in items:
        k, _, v = it.partition("=")
        out[k] = json.loads(v)
    return out


def _request_panel(args) -> Dict[str, Any]:
    p: Dict[str, Any] = {"protocol": json.loads(args.protocol)}
    if args.opponents:
        p["opponents"] = args.opponents.split(",")
    if args.regimes:
        p["regimes"] = args.regimes.split(",")
    return p


def _common_sim(p) -> None:
    p.add_argument("--checkpoint")
    p.add_argument("--module", default="policy_0")
    p.add_argument("--scripted", help="a panel opponent as the alpha (smoke runs)")
    p.add_argument("--scorer", choices=("live", "staged"), default="live")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--protocol", default="{}", help="panel protocol overrides as JSON (smoke)")
    p.add_argument("--opponents", help="comma-separated validation opponents (smoke)")
    p.add_argument("--regimes", help="comma-separated validation regimes (smoke)")
    p.add_argument("--risk-episodes", type=int, help="risk-pass episodes per cell")


def _search_args(p) -> None:
    p.add_argument("--out", required=True)
    p.add_argument("--budget", type=int, default=search.DEFAULTS["budget"])
    p.add_argument("--popsize", type=int, default=search.DEFAULTS["popsize"])
    p.add_argument("--method", choices=("cma", "random"), default="cma")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--keys", help="comma-separated overlay keys to search (default: all but vol_window)"
    )
    p.add_argument("--fix", action="append", default=[], help="KEY=JSON, a fixed overlay value")


def _search_cfg(args) -> Dict[str, Any]:
    return {
        "budget": args.budget,
        "popsize": args.popsize,
        "method": args.method,
        "seed": args.seed,
    }


def _replay_result(entry: Dict[str, Any]) -> Dict[str, Any]:
    """A replay lane's margins in the shape the search keeps."""
    obj = entry["objective"]
    cons = entry.get("conservative") or {}
    why = [] if obj is not None else ["conduct flags or no conservative lane"]
    return {
        "objective": obj,
        "feasible": obj is not None,
        "infeasible_because": why,
        "score": cons.get("margin"),
        "replay": entry,
        "provisional": False,
    }


def _load_spec(path: str) -> Dict[str, Any]:
    with open(path) as fh:
        return json.load(fh)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda_rsi.phase5c", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("space", help="φ's keys, ranges and the default")
    e = sub.add_parser("evaluator-patch", help="stage the evaluator change, write diff + review")
    e.add_argument("--out", required=True)
    t = sub.add_parser("tune", help="search φ in simulation against the evaluator")
    _common_sim(t)
    _search_args(t)
    t.add_argument("--cvar-weight", type=float, default=objective.DEFAULTS["cvar_weight"])
    t.add_argument("--drawdown-weight", type=float, default=objective.DEFAULTS["drawdown_weight"])
    r = sub.add_parser("replay-tune", help="search φ on an unregistered V0 replay slice")
    r.add_argument("--checkpoint", required=True)
    r.add_argument("--module", default="policy_0")
    r.add_argument("--spec", required=True)
    r.add_argument("--recording", required=True)
    r.add_argument("--registry", default=registry.DEFAULT_DIR)
    r.add_argument("--max-events", type=int)
    _search_args(r)
    g = sub.add_parser("gate", help="RQ12: tuned φ vs the default, sim and V0")
    _common_sim(g)
    g.add_argument("--tuned", required=True, help="a tune run directory")
    g.add_argument("--replay-tuned", help="a replay-tune run directory (the transfer check)")
    g.add_argument("--replicates", type=int, default=gate_mod.DEFAULTS["replicates"])
    g.add_argument("--spec")
    g.add_argument("--recording")
    g.add_argument("--slice", action="append", default=[], help="START_UTC:HOURS, held out")
    g.add_argument("--registry", default=registry.DEFAULT_DIR)
    g.add_argument("--max-events", type=int)
    g.add_argument("--allow-provisional", action="store_true")
    g.add_argument("--out", required=True)
    x = sub.add_parser("export-phi", help="the best φ of a run, as JSON")
    x.add_argument("--run", required=True)
    x.add_argument("--out")
    args = ap.parse_args(argv)
    if args.cmd in ("tune", "replay-tune"):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase5c {args.cmd}"):
            return 3

    if args.cmd == "space":
        print("| key | type | range | default |\n|---|---|---|---|")
        for k, (kind, lo, hi, d) in overlay_mod.SPACE.items():
            rng = list(lo) if kind == "choice" else f"[{lo}, {hi}]"
            print(f"| {k} | {kind} | {rng} | {d} |")
        return 0

    if args.cmd == "evaluator-patch":
        try:
            paths = scoring.export(args.out)
        except scoring.AlreadyPinned as e:
            print(e)
            return 0
        print(f"wrote {paths['diff']} and {paths['review']}")
        print(
            "A person reviews it, applies it with `git apply`, then runs "
            "`python -m cda_rsi.evaluator.freeze --approve`."
        )
        return 0

    if args.cmd == "export-phi":
        top = search.best(search.load_evals(args.run))
        if top is None:
            print("no feasible φ in that run", file=sys.stderr)
            return 3
        text = json.dumps(top["phi"], indent=2)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text + "\n")
        print(text)
        return 0

    if args.cmd == "tune":
        alpha = _alpha(args)
        scorer = scoring.make_scorer(args.scorer, os.path.join(args.out, "scorer"))
        req = _request_panel(args)
        ocfg = {
            "cvar_weight": args.cvar_weight,
            "drawdown_weight": args.drawdown_weight,
            "risk_episodes_per_cell": args.risk_episodes,
        }

        def evaluate_fn(phi):
            return objective.evaluate(alpha, phi, scorer, req, args.workers, ocfg)

        keys = args.keys.split(",") if args.keys else search.SEARCH_KEYS
        summary = search.run(
            args.out,
            evaluate_fn,
            keys,
            _fixed(args.fix),
            _search_cfg(args),
            {"alpha": alpha, "panel": req, "scorer": args.scorer, "objective": ocfg},
        )
        _print_summary(summary)
        return 0

    if args.cmd == "replay-tune":
        spec = _load_spec(args.spec)
        replay_mod.check_unregistered(spec, args.registry)
        factory = _act_fn_factory(args)

        def evaluate_fn(phi):
            res = replay_mod.run(
                spec, args.recording, factory, {"phi": phi}, args.registry, args.max_events
            )
            return _replay_result(res["overlays"]["phi"])

        keys = args.keys.split(",") if args.keys else search.SEARCH_KEYS
        summary = search.run(
            args.out,
            evaluate_fn,
            keys,
            _fixed(args.fix),
            _search_cfg(args),
            {"alpha": {"checkpoint": args.checkpoint, "module_id": args.module}, "replay": spec},
        )
        _print_summary(summary)
        return 0

    if args.cmd == "gate":
        return _gate(args)
    return 1


def _print_summary(s: Dict[str, Any]) -> None:
    def obj(r):
        return None if r is None else r["result"]["objective"]

    print(
        f"evaluations {s['evaluations']} (searched {s['searched']}); "
        f"bare alpha score {s['alpha']['score']}; default φ objective {s['default']['objective']}; "
        f"best φ objective {obj(s['best'])}"
        + (" [PROVISIONAL: staged evaluator]" if s["provisional"] else "")
    )


def _gate(args) -> int:
    tuned = search.best(search.load_evals(args.tuned))
    if tuned is None:
        raise SystemExit(f"no feasible φ in {args.tuned}")
    meta = common.read_json(os.path.join(args.tuned, search.META)) or {}
    default_phi = overlay_mod.validate(meta.get("fixed"))
    rt = None
    if args.replay_tuned:
        rt = search.best(search.load_evals(args.replay_tuned))
        if rt is None:
            raise SystemExit(f"no feasible φ in {args.replay_tuned}")
    os.makedirs(args.out, exist_ok=True)
    sim_rows: List[Dict[str, Any]] = common.read_json(os.path.join(args.out, "sim.json"), [])
    have = {r["seed"] for r in sim_rows}
    if args.replicates:
        alpha = _alpha(args)
        scorer = scoring.make_scorer(args.scorer, os.path.join(args.out, "scorer"))
        ocfg = dict((meta.get("objective") or {}), risk_episodes_per_cell=args.risk_episodes)
        for seed in gate_mod.replicate_seeds(args.replicates, gate_mod.DEFAULTS["seed_base"]):
            if seed in have:
                continue
            req = _request_panel(args)
            req["protocol"] = dict(req["protocol"], base_seed=seed)
            row = {"seed": seed}
            for arm, phi in (("alpha", None), ("default", default_phi), ("tuned", tuned["phi"])):
                row[arm] = objective.evaluate(alpha, phi, scorer, req, args.workers, ocfg)
            sim_rows.append(row)
            common.write_json(sim_rows, os.path.join(args.out, "sim.json"))
            print(f"gate replicate seed {seed}: done", flush=True)
    slices: List[Dict[str, Any]] = []
    if args.slice:
        if not (args.spec and args.recording):
            raise SystemExit("--slice needs --spec and --recording")
        spec = _load_spec(args.spec)
        factory = _act_fn_factory(args)
        overlays: Dict[str, Optional[Dict[str, Any]]] = {
            "default": default_phi,
            "tuned": tuned["phi"],
        }
        if rt is not None:
            overlays["replay_tuned"] = rt["phi"]
        for sl in args.slice:
            start, _, hours = sl.rpartition(":")
            s = dict(spec, start_utc=start, hours=float(hours))
            res = replay_mod.run(
                s, args.recording, factory, overlays, args.registry, args.max_events
            )
            slices.append(res["overlays"])
        common.write_json(slices, os.path.join(args.out, "v0.json"))
    dec = gate_mod.decide(sim_rows, slices, allow_provisional=args.allow_provisional)
    common.write_json(dec, os.path.join(args.out, "gate.json"))
    text = gate_mod.render(dec, tuned["phi"])
    with open(os.path.join(args.out, "gate.md"), "w") as fh:
        fh.write(text)
    print(text)
    return 0 if dec["passed"] else 3


if __name__ == "__main__":
    sys.exit(main())
