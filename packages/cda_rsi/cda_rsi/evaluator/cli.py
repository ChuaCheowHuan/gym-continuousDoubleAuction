"""Command line for the frozen evaluator.

    python -m cda_rsi.evaluator score --checkpoint RUN/chkpt/iter_00030 --module policy_0
    python -m cda_rsi.evaluator score --scripted momentum_fast       # score a panel member
    python -m cda_rsi.evaluator score --baseline large_print --params '{"window": 4}'
    python -m cda_rsi.evaluator score --baseline predictor --params '{"model": "model.json"}'
    python -m cda_rsi.evaluator crossplay --checkpoint A --checkpoint B --with-panel
    python -m cda_rsi.evaluator snapshot --checkpoint C --module policy_0 --name league_g0

Every command checks the freeze first and refuses on a changed evaluator. `snapshot` prints
the panel entry for a frozen league snapshot; adding it to panel.json is an evaluator change,
so a person adds it and re-freezes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from cda_rsi.evaluator import baselines, crossplay, panel as panel_mod, score as score_mod


def _module_spec(checkpoint: str, module_id: str, name=None) -> dict:
    path = os.path.abspath(checkpoint)
    return {
        "name": name
        or f"{os.path.basename(os.path.dirname(os.path.dirname(path)))}:"
        f"{os.path.basename(path)}:{module_id}",
        "kind": "module",
        "checkpoint": path,
        "module_id": module_id,
    }


def _scripted_spec(name: str) -> dict:
    panel = panel_mod.load_panel()
    for o in panel["opponents"]:
        if o["name"] == name:
            return dict(o)
    if name in ("idle", "random"):
        return {"name": name, "kind": name}
    raise SystemExit(f"no panel opponent named {name!r}")


def _baseline_spec(kind: str, params_json) -> dict:
    """A baseline seat's spec; a predictor's model file is read in, so the record holds it."""
    params = json.loads(params_json) if params_json else {}
    if not isinstance(params, dict):
        raise SystemExit("--params must be a JSON object")
    if isinstance(params.get("model"), str):
        with open(params["model"]) as fh:
            params["model"] = json.load(fh)
    baselines.build(kind, params)  # refuse bad params here, not in a worker
    inner = ",".join(f"{k}={'<fitted>' if k == 'model' else v}" for k, v in sorted(params.items()))
    return {"name": f"{kind}({inner})", "kind": kind, "params": params}


def _write(out, record):
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w") as fh:
            json.dump(record, fh, indent=2, default=str)
        print(f"wrote {out}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="cda_rsi.evaluator", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("score", help="Score one candidate against the panel.")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--checkpoint", help="A gym-CDA iter_<n> checkpoint directory.")
    g.add_argument("--scripted", help="A panel opponent by name, or idle / random.")
    g.add_argument(
        "--baseline", choices=sorted(baselines.RULES), help="A baseline seat (baselines.py)."
    )
    s.add_argument(
        "--params",
        help="--baseline's settings as a JSON object; a predictor's model as a path or inline.",
    )
    s.add_argument("--module", default="policy_0")
    s.add_argument("--split", choices=panel_mod.SPLITS, default="validation")
    s.add_argument(
        "--unseal-test",
        metavar="REASON",
        help="Required for --split test. Logged with the time and candidate.",
    )
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--out")

    c = sub.add_parser("crossplay", help="Cross-play matrix and ratings.")
    c.add_argument(
        "--checkpoint",
        action="append",
        default=[],
        help="Repeat for each checkpoint; --module picks the module of each.",
    )
    c.add_argument("--module", action="append", default=None)
    c.add_argument("--scripted", action="append", default=[])
    c.add_argument(
        "--with-panel",
        action="store_true",
        help="Add the split's scripted opponents and snapshots.",
    )
    c.add_argument("--split", choices=["validation"], default="validation")
    c.add_argument("--workers", type=int, default=1)
    c.add_argument("--out")

    n = sub.add_parser("snapshot", help="Print a panel entry for a frozen league snapshot.")
    n.add_argument("--checkpoint", required=True)
    n.add_argument("--module", default="policy_0")
    n.add_argument("--name", required=True)
    n.add_argument("--split", choices=panel_mod.SPLITS, default="validation")

    args = p.parse_args(argv)

    if args.cmd == "score":
        if args.params and not args.baseline:
            raise SystemExit("--params goes with --baseline")
        if args.checkpoint:
            spec = _module_spec(args.checkpoint, args.module)
        elif args.baseline:
            spec = _baseline_spec(args.baseline, args.params)
        else:
            spec = _scripted_spec(args.scripted)
        record = score_mod.score(spec, args.split, args.workers, args.unseal_test)
        print(score_mod.render(record))
        _write(args.out, record)
        return 0 if record["status"] == "ok" else 2

    if args.cmd == "crossplay":
        modules = args.module or ["policy_0"]
        if len(modules) == 1:
            modules = modules * len(args.checkpoint)
        if len(modules) != len(args.checkpoint):
            raise SystemExit("give one --module, or one per --checkpoint")
        specs = [_module_spec(ck, m) for ck, m in zip(args.checkpoint, modules)]
        specs += [_scripted_spec(name) for name in args.scripted]
        if args.with_panel:
            specs += panel_mod.opponent_specs(panel_mod.load_panel(), args.split)
        if len(specs) < 2:
            raise SystemExit("cross-play needs at least two policies")
        result = crossplay.matrix(specs, args.split, args.workers)
        print(crossplay.render(result))
        _write(args.out, result)
        return 0

    if args.cmd == "snapshot":
        entry = _module_spec(args.checkpoint, args.module, args.name)
        entry.pop("kind")
        entry["sha256"] = panel_mod.module_hash(entry["checkpoint"], args.module)
        entry["split"] = args.split
        print(json.dumps(entry, indent=2))
        print(
            "Add this to panel.json 'snapshots', review, then "
            "`python -m cda_rsi.evaluator.freeze --approve`.",
            file=sys.stderr,
        )
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
