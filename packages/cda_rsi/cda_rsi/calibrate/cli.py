"""Phase 1b (plan §7.1.2): calibrate the simulator's background traders to recorded books.

    # 1. the statistics of each recorded day (validation data only: unscored live windows are cut)
    python -m cda_rsi.calibrate stats --recording data/raw --feed binance.BTCUSDT \\
        --real-tick 0.01 --size-per-contract 0.001 --interval 1 --out runs/cal/stats.json
    #    or replay CSVs, one per day (no trades: the trade statistics are left out)
    python -m cda_rsi.calibrate stats --replay day1.csv --replay day2.csv --real-tick 1 \\
        --size-per-contract 0.001 --out runs/cal/stats.json

    # 2. fit on all but the last two days, check on those two (gate a), write the report
    python -m cda_rsi.calibrate fit --stats runs/cal/stats.json --holdout-last 2 \\
        --workers 4 --out runs/cal

    # 3. gate (b): train in both markets, score each on replayed books, compare
    python -m cda_rsi.calibrate train-args --out runs/cal       # the --set lines for training
    python -m cda_rsi.calibrate gate-b --calibrated runs/a/*/transfer.json \\
        --default runs/b/*/transfer.json --out runs/cal

Outputs in `--out`: `stats.json` (per-day statistics), `fit.json` (the calibrated regime, its
residuals, the default's, and the spread Phase 2 mutates with: `phase2 --set centre=.../fit.json`),
`check.json` (gate a), `panel_regime.json` (a proposed validation regime; adding it to the frozen
evaluator is a person's step), `gate_b.json` and `calibration.md`.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from cda_rsi.calibrate import fit as fit_mod
from cda_rsi.calibrate import series as series_mod
from cda_rsi.calibrate import stats as stats_mod
from cda_rsi.calibrate.distance import Target, largest

FILES = {
    "stats": "stats.json",
    "fit": "fit.json",
    "check": "check.json",
    "panel": "panel_regime.json",
    "gate_b": "gate_b.json",
    "report": "calibration.md",
}


def _write(obj: Any, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=2, default=float)
    os.replace(tmp, path)


def _read(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path) as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- stats


def day_stats(
    recording: Optional[str],
    feed: Optional[str],
    replays: Sequence[str],
    instrument: Any,
    interval_s: float,
    registry: Optional[str] = None,
) -> Dict[str, Any]:
    """Per-day statistics of a recording (split by UTC day) or of replay CSVs (one day each)."""
    days: Dict[str, Dict[str, Any]] = {}
    samples: Dict[str, int] = {}
    excluded = fit_mod.registry_exclusions(registry)
    if recording:
        if not feed:
            raise ValueError("--recording needs --feed")
        for day, s in series_mod.from_recording(
            recording, feed, instrument, interval_s, excluded
        ).items():
            if len(s) < 2:
                continue
            days[day] = stats_mod.compute(s)
            samples[day] = len(s)
    for path in replays:
        s = series_mod.from_replay_csv(path, instrument)
        days[s.label] = stats_mod.compute(s)
        samples[s.label] = len(s)
    if not days:
        raise ValueError("no day with at least two samples")
    return {
        "days": days,
        "samples": samples,
        "source": {"recording": recording, "feed": feed, "replay": list(replays)},
        "instrument": {
            "real_tick": instrument.real_tick,
            "size_per_contract": instrument.size_per_contract,
            "ticks_per_sim_tick": instrument.ticks_per_sim_tick,
            "levels": instrument.levels,
        },
        "interval_s": interval_s,
        "excluded_windows": excluded,
    }


def target_from(stats_doc: Dict[str, Any], days: Sequence[str], exclude=()) -> Target:
    return Target({d: stats_doc["days"][d] for d in days}, exclude=exclude)


# --------------------------------------------------------------------------- gate (b)


def replay_score(transfer: Dict[str, Any]) -> Optional[float]:
    """A transfer result's mean over its replayed-book regimes (`replay_*`)."""
    vals = [
        r["mean"]
        for name, r in (transfer.get("regimes") or {}).items()
        if name.startswith("replay_") and r.get("mean") is not None
    ]
    return sum(vals) / len(vals) if vals else None


def gate_b(calibrated: Sequence[str], default: Sequence[str]) -> Dict[str, Any]:
    """Agents trained in the calibrated market vs the default one, on replayed books.

    Each file is one seed's `phase5 transfer --replay` result; the arms are compared with the
    evaluator's acceptance test (`stats.accept`): better, and separated at alpha 0.05.
    """
    from cda_rsi.evaluator import stats

    def scores(paths):
        out = {}
        for p in paths:
            v = replay_score(_read(p, {}))
            if v is not None:
                out[p] = v
        return out

    a, b = scores(calibrated), scores(default)
    res = stats.accept(list(a.values()), list(b.values()))
    return {
        "calibrated": a,
        "default": b,
        "summary_calibrated": stats.summary(list(a.values())),
        "summary_default": stats.summary(list(b.values())),
        "test": res,
        "passed": bool(res["accepted"]),
    }


# --------------------------------------------------------------------------- report


def render(out: str) -> str:
    st = _read(os.path.join(out, FILES["stats"]))
    fr = _read(os.path.join(out, FILES["fit"]))
    ck = _read(os.path.join(out, FILES["check"]))
    gb = _read(os.path.join(out, FILES["gate_b"]))
    lines = ["# Phase 1b: simulator calibration", ""]
    if st:
        src = st["source"]
        what = src["feed"] or ", ".join(os.path.basename(p) for p in src["replay"])
        lines += [
            f"Source: {what}; {len(st['days'])} days; one step = {st['interval_s']} s; "
            f"instrument {st['instrument']}.",
            "",
        ]
    if fr:
        lines += [
            "## Fit",
            "",
            f"Fit days: {', '.join(fr['target']['days'])}. {fr['evals']} evaluations, "
            f"{fr['settings']['episodes']} episodes of {fr['settings']['steps']} steps each, "
            f"{fr['seconds']:.0f} s.",
            "",
            f"Distance (RMS z): calibrated **{fr['distance']:.3f}**, gym-CDA defaults "
            f"{fr['default']['distance']:.3f}.",
            "",
            "| Key | Calibrated | Default | Spread |",
            "|---|---|---|---|",
        ]
        from cda_rsi.curriculum import regimes as regimes_mod

        dflt = regimes_mod.defaults()
        for k in fr["keys"]:
            lines.append(
                f"| `{k}` | {fr['params'][k]} | {dflt[k]} | {fr['spread'].get(k, 0):.3g} |"
            )
        lines += ["", "Largest residuals after the fit (z):", ""]
        for k, z in largest(fr["residuals"], 6):
            lines.append(f"- `{k}`: {_z(z)} (default {_z(fr['default']['residuals'][k])})")
        lines += [
            "",
            "A large residual is a behaviour the background traders cannot express; the plan's "
            "fix is a new gym-CDA parameter, off by default.",
            "",
        ]
    if ck:
        verdict = "passes" if ck["passed"] else "does not pass"
        lines += [
            "## Gate (a): held-out days",
            "",
            f"Days {', '.join(ck['days'])}, seeds the fit never used. Distance calibrated "
            f"{ck['distance_calibrated']:.3f} vs default {ck['distance_default']:.3f}; closer on "
            f"{ck['closer']} of {ck['statistics']} statistics. Gate (a) **{verdict}**.",
            "",
            "| Statistic | Target | Calibrated | Default | z cal | z default |",
            "|---|---|---|---|---|---|",
        ]
        for k, r in ck["rows"].items():
            lines.append(
                f"| `{k}` | {_fmt(r['target'])} | {_fmt(r['calibrated'])} | "
                f"{_fmt(r['default'])} | {_z(r['z_calibrated'])} | {_z(r['z_default'])} |"
            )
        lines.append("")
    elif fr:
        lines += ["## Gate (a)", "", "No held-out days: gate (a) not measured.", ""]
    if gb:
        t = gb["test"]
        lines += [
            "## Gate (b): replayed real books",
            "",
            f"Calibrated arm {_fmt(gb['summary_calibrated']['mean'])} "
            f"(n={gb['summary_calibrated']['n']}), default arm "
            f"{_fmt(gb['summary_default']['mean'])} (n={gb['summary_default']['n']}); "
            f"diff {_fmt(t['diff'])}, p {_fmt(t['p'])}. Gate (b) "
            f"**{'passes' if gb['passed'] else 'does not pass'}**.",
            "",
        ]
    else:
        lines += [
            "## Gate (b)",
            "",
            "Not measured yet (`calibrate train-args`, then `gate-b`).",
            "",
        ]
    return "\n".join(lines)


def _z(v) -> str:
    return "undefined" if v is None else f"{v:+.2f}"


def _fmt(v) -> str:
    if v is None:
        return "n/a"
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def train_args(out: str) -> List[str]:
    """`--set` overrides that train in the calibrated market (noise_floor / phase3 train)."""
    from cda_rsi.curriculum import regimes as regimes_mod

    fr = _read(os.path.join(out, FILES["fit"]))
    if fr is None:
        raise FileNotFoundError(f"{out}: no {FILES['fit']}; run `fit` first")
    ov = regimes_mod.env_overrides(fr["regime"])
    return [
        f"--set 'exogenous={json.dumps(ov['exogenous'], separators=(',', ':'))}'",
        f"--set terminal_valuation={ov['terminal_valuation']}",
    ]


# --------------------------------------------------------------------------- command line


def main(argv: Optional[Sequence[str]] = None) -> int:
    from cda_rsi.live.adapter import InstrumentMap

    ap = argparse.ArgumentParser(prog="python -m cda_rsi.calibrate", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stats", help="per-day statistics of recorded books")
    s.add_argument("--recording", help="a recorder output directory")
    s.add_argument("--feed", help="e.g. binance.BTCUSDT")
    s.add_argument("--replay", action="append", default=[], help="a replay CSV (one day)")
    s.add_argument("--real-tick", type=float, required=True)
    s.add_argument("--size-per-contract", type=float, required=True)
    s.add_argument("--ticks-per-sim-tick", type=int, default=1)
    s.add_argument("--levels", type=int, default=10)
    s.add_argument("--interval", type=float, default=1.0, help="seconds per step")
    s.add_argument("--registry", help="live-window registry (default: the shipped one)")
    s.add_argument("--out", required=True, help="stats.json path")
    f = sub.add_parser("fit", help="CMA-ES fit, then gate (a) on held-out days")
    f.add_argument("--stats", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--holdout", action="append", default=[], help="a held-out day")
    f.add_argument("--holdout-last", type=int, default=0, help="hold out the last N days")
    f.add_argument("--keys", nargs="*", help="regime keys to fit (default: all)")
    f.add_argument("--exclude-stat", action="append", default=[])
    f.add_argument("--workers", type=int, default=1)
    f.add_argument("--name", default="exo_calibrated", help="the proposed panel regime's name")
    for k, v in fit_mod.DEFAULTS.items():
        f.add_argument(f"--{k}", type=type(v), default=v)
    c = sub.add_parser("check", help="re-run gate (a) for an existing fit")
    c.add_argument("--out", required=True)
    c.add_argument("--workers", type=int, default=1)
    t = sub.add_parser("train-args", help="print the --set lines that train in the fit market")
    t.add_argument("--out", required=True)
    g = sub.add_parser("gate-b", help="compare replay scores of the two arms")
    g.add_argument("--calibrated", nargs="+", required=True)
    g.add_argument("--default", nargs="+", required=True)
    g.add_argument("--out", required=True)
    r = sub.add_parser("report")
    r.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "stats":
        inst = InstrumentMap(
            args.real_tick, args.size_per_contract, args.ticks_per_sim_tick, levels=args.levels
        )
        doc = day_stats(args.recording, args.feed, args.replay, inst, args.interval, args.registry)
        _write(doc, args.out)
        print(f"{len(doc['days'])} days -> {args.out}")
        return 0
    if args.cmd == "fit":
        doc = _read(args.stats)
        fit_days, held = fit_mod.split_days(doc["days"], args.holdout, args.holdout_last)
        cfg = {k: getattr(args, k) for k in fit_mod.DEFAULTS}
        os.makedirs(args.out, exist_ok=True)
        _write(doc, os.path.join(args.out, FILES["stats"]))
        target = target_from(doc, fit_days, args.exclude_stat)
        res = fit_mod.fit(target, cfg, args.keys, args.workers, log=print)
        res["holdout_days"] = held
        res["exclude_stat"] = args.exclude_stat
        _write(res, os.path.join(args.out, FILES["fit"]))
        _write(fit_mod.panel_regime(res, args.name), os.path.join(args.out, FILES["panel"]))
        if held:
            ck = fit_mod.check(res, target_from(doc, held, args.exclude_stat), workers=args.workers)
            _write(ck, os.path.join(args.out, FILES["check"]))
    elif args.cmd == "check":
        res = _read(os.path.join(args.out, FILES["fit"]))
        doc = _read(os.path.join(args.out, FILES["stats"]))
        if not res.get("holdout_days"):
            raise SystemExit("this fit has no held-out days")
        target = target_from(doc, res["holdout_days"], res.get("exclude_stat", ()))
        _write(
            fit_mod.check(res, target, workers=args.workers), os.path.join(args.out, FILES["check"])
        )
    elif args.cmd == "train-args":
        print(" ".join(train_args(args.out)))
        return 0
    elif args.cmd == "gate-b":
        cal = [p for pat in args.calibrated for p in sorted(glob.glob(pat)) or [pat]]
        dft = [p for pat in args.default for p in sorted(glob.glob(pat)) or [pat]]
        _write(gate_b(cal, dft), os.path.join(args.out, FILES["gate_b"]))
    text = render(args.out)
    with open(os.path.join(args.out, FILES["report"]), "w") as fh:
        fh.write(text + "\n")
    print(text)
    return 0


__all__ = ["FILES", "day_stats", "gate_b", "main", "render", "replay_score", "train_args"]
