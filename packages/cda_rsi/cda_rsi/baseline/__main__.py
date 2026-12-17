"""Command line for the baselines (docs/baseline.md). Every score here is an official evaluator record.

    python -m cda_rsi.baseline oracle  --out runs/p1 --workers 4
    python -m cda_rsi.baseline dataset --seeds 64 --out runs/p1 --workers 4
    python -m cda_rsi.baseline fit     --out runs/p1
    python -m cda_rsi.baseline tune    --kind large_print --out runs/p1 --workers 4
    python -m cda_rsi.baseline tune    --kind predictor   --out runs/p1 --workers 4
    python -m cda_rsi.baseline score   --kind large_print --out runs/p1 --workers 4

`tune` reads the dataset's validation seeds (`--seeds` as given to `dataset`) and writes the
best settings to `tune_<kind>.json`; `score` plays them (or `--params`) in the panel's
validation cells and tests them against passive and random as the sanity gate would.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from cda_rsi.baseline import dataset, rules, score

#: The plan's oracle sweep: sizes in contracts and thresholds in ticks.
ORACLE_SIZES = (6, 20, 50)
ORACLE_THRESHOLDS = (1.0, 2.0)
#: The plan's tuning grid for the public rules: threshold k and size s.
SPACES: Dict[str, Dict[str, Sequence[Any]]] = {
    "large_print": {"trigger": (1.0, 11.0, 25.0), "window": (1, 4, 16), "contracts": (5, 10, 20)},
    "predictor": {"threshold": (1.0, 2.0, 3.0), "contracts": (5, 10, 20)},
}


def _write(out: str, name: str, obj: Any) -> str:
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name)
    with open(path, "w") as fh:
        json.dump(obj, fh, indent=1, default=float)
    return path


def _pct(v: Optional[float]) -> str:
    return "-" if v is None else f"{100 * v:+.4f}%"


def render_scores(rows: List[Dict[str, Any]]) -> str:
    lines = [
        "Official evaluator records (validation split), digest "
        + ", ".join(sorted({str(r["record"]["evaluator"]["digest"]) for r in rows}))
        + ". The oracle reads the hidden fundamental: a ceiling, never passed.",
        "",
        "| Baseline | Score | Exo score | vs passive (p) | vs random (p) | Passed |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        d = r.get("decision") or {}
        t = d.get("tests", {})

        def cell(n):
            x = t.get(n)
            return (
                "-"
                if not x
                else f"{_pct(x['diff'])} ({x['p'] if x['p'] is None else round(x['p'], 4)})"
            )

        lines.append(
            f"| {r['record']['candidate']['name']} | {_pct(r['record']['score'])} | "
            f"{_pct(d.get('exo_score'))} | {cell('passive')} | {cell('random')} | "
            f"{d.get('passed', '-')} |"
        )
    return "\n".join(lines) + "\n"


def _score_specs(specs, workers, cache, out, name) -> List[Dict[str, Any]]:
    rows = []
    for spec in specs:
        rec = score.panel_score(spec, workers)
        dec = score.versus_baselines(rec, workers, cache)
        rows.append({"record": rec, "decision": dec})
        print(
            f"{rec['candidate']['name']}: {_pct(rec['score'])}  passed={dec['passed']}", flush=True
        )
    _write(out, f"{name}.json", rows)
    with open(os.path.join(out, f"{name}.md"), "w") as fh:
        fh.write(render_scores(rows))
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.baseline",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", required=True)
    common.add_argument("--workers", type=int, default=1)
    common.add_argument(
        "--baselines-cache",
        default=None,
        help="sanity_gate's cached passive/random records (default: <out>/baselines.json)",
    )

    p = sub.add_parser("oracle", parents=[common], help="the oracle sweep in the panel's cells")
    p.add_argument("--sizes", type=int, nargs="+", default=list(ORACLE_SIZES))
    p.add_argument("--thresholds", type=float, nargs="+", default=list(ORACLE_THRESHOLDS))

    p = sub.add_parser("dataset", parents=[common], help="record features and the mispricing")
    p.add_argument("--seeds", type=int, default=64)
    p.add_argument("--steps", type=int, default=None, help="shorter episodes (smoke tests)")

    sub.add_parser("fit", parents=[common], help="ridge on the dataset; R² on held-out seeds")

    for name in ("tune", "score"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--kind", choices=sorted(rules.PUBLIC) + ["oracle"], required=True)
        p.add_argument("--seeds", type=int, default=64, help="the dataset's seed count")
        p.add_argument("--steps", type=int, default=None)
        p.add_argument("--params", default=None, help="JSON settings (score: instead of tune's)")

    args = ap.parse_args(argv)
    cache = args.baselines_cache or os.path.join(args.out, "baselines.json")

    if args.cmd == "oracle":
        specs = [
            rules.spec("oracle", contracts=s, threshold=k)
            for s in args.sizes
            for k in args.thresholds
        ]
        _score_specs(specs, args.workers, cache, args.out, "oracle")
        return 0

    if args.cmd == "dataset":
        data = dataset.collect(args.seeds, args.steps, args.workers)
        os.makedirs(args.out, exist_ok=True)
        dataset.save(data, os.path.join(args.out, "dataset.npz"))
        print({k: len(v["y"]) for k, v in data.items()})
        return 0

    if args.cmd == "fit":
        model = dataset.fit(dataset.load(os.path.join(args.out, "dataset.npz")))
        _write(args.out, "model.json", model)
        rep = model["report"]
        print(
            f"mispricing R²: validation {rep['validation_r2']}, held-out {rep['test_r2']} "
            f"(Phase 1's observation probe: {rep['phase1_obs_r2']})"
        )
        return 0

    model_path = os.path.join(args.out, "model.json")
    fixed: Dict[str, Any] = {}
    if args.kind == "predictor":
        with open(model_path) as fh:
            fixed["model"] = json.load(fh)

    if args.cmd == "tune":
        space = SPACES.get(args.kind) or {"threshold": ORACLE_THRESHOLDS, "contracts": ORACLE_SIZES}
        res = score.tune(
            args.kind,
            space,
            score.dataset_validation_seeds(args.seeds),
            fixed,
            args.steps,
            args.workers,
        )
        _write(args.out, f"tune_{args.kind}.json", res)
        print(f"best {args.kind}: {res['best']['params']} mean {_pct(res['best']['mean'])}")
        return 0

    # score
    if args.params:
        params = json.loads(args.params)
    else:
        with open(os.path.join(args.out, f"tune_{args.kind}.json")) as fh:
            params = json.load(fh)["best"]["params"]
    _score_specs(
        [rules.spec(args.kind, **fixed, **params)],
        args.workers,
        cache,
        args.out,
        f"score_{args.kind}",
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
