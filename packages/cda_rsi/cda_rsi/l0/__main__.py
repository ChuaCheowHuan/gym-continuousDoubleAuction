"""Command line for the L0 arms (docs/l0.md). `train`, `warmstart` and `bench` are runs.

    python -m cda_rsi.l0 arms
    python -m cda_rsi.l0 prepare   --arm A1 --out runs/l0 [--speed --cores 16 --parallel 3]
    python -m cda_rsi.l0 warmstart --arm W1 --out runs/l0 --rule large_print --params '{...}'
    python -m cda_rsi.l0 train     --arm A1 --out runs/l0 --seeds 0 1 2 --parallel 3
    python -m cda_rsi.l0 profile   --steps 512
    python -m cda_rsi.l0 bench     --arm A1 --out runs/bench --iters 20 [--speed]
    python -m cda_rsi.l0 report    --arm D0=CURVE_DIR --arm D1=CURVE_DIR --out OUT [--control D0]

`train` prepares the arm (unless `--no-prepare`), then trains one gym-CDA run per seed to
`--steps` env steps (default 1M), with a checkpoint every 100k steps for `sanity_gate curve`.
`W1` and `A4` need `warmstart` first; the module path is read from `<out>/<arm>/clone/clone.json`.
`A4` clones the panel's market maker: `warmstart --arm A4 --rule market_maker`.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Optional, Sequence

from cda_rsi.l0 import arms, speed


def _speed(args):
    if not getattr(args, "speed", False):
        return None
    return speed.preset(args.cores, args.parallel)


def _warm(args) -> Optional[str]:
    if args.warm_module:
        return args.warm_module
    rec = os.path.join(args.out, args.arm, "clone", "clone.json")
    if os.path.exists(rec):
        with open(rec) as fh:
            return json.load(fh)["module"]
    return None


def _prepare(args):
    from cda_rsi.l0 import config

    return config.prepare(
        args.arm,
        args.out,
        steps=args.steps,
        warm_module=_warm(args),
        speed=_speed(args),
        extra_parts=args.add,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.l0",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("arms", help="list the arms and their parts")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--arm", choices=sorted(arms.ARMS), required=True)
    common.add_argument("--out", required=True)
    common.add_argument("--steps", type=int, default=arms.STEPS)
    common.add_argument(
        "--add",
        nargs="*",
        default=[],
        choices=sorted(arms.PARTS),
        help="extra parts on top of the arm's (e.g. cbp_metrics)",
    )
    common.add_argument("--warm-module", default=None)
    common.add_argument("--speed", action="store_true", help="the Priority 3 sampling preset")
    common.add_argument("--cores", type=int, default=None, help="cores for --speed (default: all)")
    common.add_argument("--parallel", type=int, default=3, help="runs at once")

    sub.add_parser("prepare", parents=[common])
    t = sub.add_parser("train", parents=[common])
    t.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    t.add_argument("--no-prepare", action="store_true")

    w = sub.add_parser("warmstart", parents=[common])
    w.add_argument(
        "--rule", choices=["large_print", "predictor", "market_maker"], default="large_print"
    )
    w.add_argument(
        "--params",
        default="{}",
        help="the rule's settings, JSON (P1's tuned ones; market_maker: the panel's mm_tight "
        "settings, with these laid over them)",
    )
    w.add_argument("--model", default=None, help="predictor: the P1 model.json")
    w.add_argument("--episodes", type=int, default=32)
    w.add_argument("--episode-steps", type=int, default=None)
    w.add_argument("--epochs", type=int, default=20)

    p = sub.add_parser("profile")
    p.add_argument("--steps", type=int, default=512)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default=None)

    b = sub.add_parser("bench", parents=[common])
    b.add_argument("--iters", type=int, default=20)
    b.add_argument("--repeats", type=int, default=3)

    r = sub.add_parser("report", help="seed plan and sanity gate from `sanity_gate curve` output")
    r.add_argument(
        "--arm", action="append", required=True, metavar="NAME=CURVE_DIR", help="repeat per arm"
    )
    r.add_argument("--out", required=True)
    r.add_argument("--predictor", default=None, help="`sanity_gate calibrate` result of the rule")
    r.add_argument("--oracle", default=None, help="the oracle's scored record")
    r.add_argument("--control", default=None, help="arm the others are paired against by seed")
    r.add_argument("--iteration", type=int, default=None, help="default: each seed's last")
    r.add_argument("--title", default="L0 arms")

    args = ap.parse_args(argv)

    if args.cmd == "report":
        from cda_rsi.l0 import report

        named = dict(a.split("=", 1) for a in args.arm)
        rep = report.build(named, args.predictor, args.oracle, args.control, args.iteration)
        report.write(rep, args.out, args.title)
        for a in rep["arms"]:
            print(f"{a['name']}: {a['seedplan']['decision']}")
        return 0

    if args.cmd == "arms":
        for name, a in arms.ARMS.items():
            print(f"{name:13s} {'+'.join(a['parts']) or '-':40s} {a['note']}")
        return 0

    if args.cmd == "profile":
        res = speed.profile_env(args.steps, args.seed)
        print(f"{res['steps']} steps in {res['wall_s']:.1f}s ({res['steps_per_s']:.0f} steps/s)")
        print(res["cumulative_text"])
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, "profile.json"), "w") as fh:
                json.dump({k: v for k, v in res.items() if k != "cumulative_text"}, fh, indent=1)
        return 0

    if args.cmd == "warmstart":
        from cda_rsi.baseline import rules
        from cda_rsi.l0 import warmstart

        params = json.loads(args.params)
        if args.rule == "predictor":
            if not args.model:
                raise SystemExit("--model is required for the predictor rule")
            params["model"] = args.model
        meta = _prepare_for_clone(args)
        if args.rule == "market_maker":
            spec = _panel_market_maker(params)
        else:
            spec = rules.spec(args.rule, **params)
        rep = warmstart.clone(
            meta,
            spec,
            os.path.join(args.out, args.arm, "clone"),
            n_episodes=args.episodes,
            steps=args.episode_steps,
            epochs=args.epochs,
        )
        f = rep["final"]
        print(
            f"cloned {rep['steps']} steps: category accuracy {f['acc']:.3f} "
            f"(majority {rep['majority_acc']:.3f}); module {rep['module']}"
        )
        return 0

    if args.cmd == "prepare":
        meta = _prepare(args)
        print(json.dumps({k: meta[k] for k in ("arm", "parts", "steps", "iters", "config")}))
        return 0

    if args.cmd == "train":
        from cda_rsi.l0 import config

        if args.no_prepare:
            with open(os.path.join(args.out, args.arm, config.META_FILE)) as fh:
                meta = json.load(fh)
        else:
            meta = _prepare(args)
        codes = config.train(meta, args.seeds, args.out, args.parallel)
        return 0 if all(c == 0 for c in codes) else 1

    if args.cmd == "bench":
        rows = []
        meta = _prepare(args)
        for r in range(args.repeats):
            res = speed.bench(meta, args.iters, os.path.join(args.out, args.arm, f"bench{r}"))
            rows.append(res)
            print(res, flush=True)
        with open(os.path.join(args.out, args.arm, "bench.json"), "w") as fh:
            json.dump({"speed": bool(args.speed), "runs": rows}, fh, indent=1)
        return 0
    return 2


def _panel_market_maker(params):
    """The panel's validation market maker (`mm_tight`) as a warm-start rule."""
    from cda_rsi.evaluator import panel as panel_mod

    for o in panel_mod.opponent_specs(panel_mod.load_panel(), "validation"):
        if o["kind"] == "market_maker":
            return {
                "name": o["name"],
                "kind": "market_maker",
                "params": dict(o.get("params") or {}, **params),
            }
    raise ValueError("the panel has no validation market maker")


def _prepare_for_clone(args):
    """The arm's metadata for building its module: the clone does not need its own weights."""
    from cda_rsi.l0 import config

    parts = [p for p in arms.parts(args.arm) if p != "warm_start"]
    over = config.build_overrides("A0", os.path.join(args.out, args.arm), extra_parts=parts)
    run_dir = os.path.join(args.out, args.arm, "clone")
    os.makedirs(run_dir, exist_ok=True)
    path = os.path.join(run_dir, "build_overrides.json")
    with open(path, "w") as fh:
        json.dump({"_note": "the arm without its warm start", "overrides": over}, fh, indent=2)
    return {
        "arm": args.arm,
        "agents": arms.AGENTS,
        "trained_agents": arms.TRAINED,
        "max_step": arms.MAX_STEP,
        "iters": 1,
        "config": os.path.abspath(path),
    }


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
