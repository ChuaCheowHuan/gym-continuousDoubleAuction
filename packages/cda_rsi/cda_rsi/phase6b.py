"""Phase 6b (plan §7.1.4): live feedback into the curriculum, and its gate (RQ11).

    # 1. after a V1 window is run and scored: where did live fall short of simulation?
    python -m cda_rsi.phase6b gaps --window w03 --reports runs/shadow
    # 2. calibrate a regime to each short-falling state, add them to the feedback file
    python -m cda_rsi.phase6b build --window w03 --reports runs/shadow --recording data/raw \\
        --feedback runs/p2/feedback.json --workers 4
    # 3. train the feedback arm beside its control (Phase 2's curriculum arm)
    python -m cda_rsi.phase2 run --arms curriculum feedback --seeds 0 1 2 3 --out runs/p2 \\
        --set feedback=runs/p2/feedback.json
    # 4. register the next generation's candidates in a NEW window, run it, then the gate
    python -m cda_rsi.phase6b gate --reports runs/shadow --windows w04 w05 w06 --out runs/p6b
    python -m cda_rsi.phase6b power --sd 0.004 --effect 0.002

`build` refuses a window that is open, unscored, not V1, or already fed back
(`curriculum.feedback.closed`). Registration refuses a feedback-arm candidate in a window it was
fed, or one overlapping it (`live/registry.check_fresh`). Nothing here places an order, reaches
an exchange or ranks candidates by live P&L: live results only choose training markets.

The gate reads shadow reports whose candidates belong to an arm: the registry entry's `arm`, or
the first part of its name (`feedback/seed0/gen5:policy_0`, Phase 2's naming). Per window and
arm it takes the mean margin over the best baseline (conservative fills) and the sim-to-live
rank correlation (Spearman, three or more candidates). RQ11 asks whether the feedback arm's
two series rise faster than the control's: the report gives each arm's slope over the windows,
in time order, per instrument (feed), and the paired per-window margin difference.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.curriculum import feedback as fb_mod
from cda_rsi.live import metrics
from cda_rsi.live import registry as registry_mod

FEEDBACK_ARM = "feedback"
CONTROL_ARM = "curriculum"
GATE_JSON = "phase6b.json"
GATE_MD = "phase6b.md"


# --------------------------------------------------------------------------- gate (RQ11)


def arm_of(candidate: Mapping[str, Any]) -> str:
    return str(candidate.get("arm") or candidate["name"].split("/", 1)[0])


def window_rows(
    report: Mapping[str, Any], doc: Mapping[str, Any], model: str = "conservative"
) -> Dict[str, Dict[str, Any]]:
    """{arm: margin mean and the arm's sim-vs-live rank correlation} in one window."""
    judged = report["judgement"]["candidates"]
    by_arm: Dict[str, List[tuple]] = {}
    for c in doc["candidates"]:
        j = judged.get(c["name"]) or {}
        m = j.get(model)
        if m is None:
            continue
        by_arm.setdefault(arm_of(c), []).append((c.get("sim_score"), m["return"], m["margin"]))
    out = {}
    for arm, rows in by_arm.items():
        paired = [(s, r) for s, r, _ in rows if s is not None]
        out[arm] = {
            "candidates": len(rows),
            "margin": float(np.mean([x[2] for x in rows])),
            "rank_correlation": metrics.spearman([p[0] for p in paired], [p[1] for p in paired]),
        }
    return out


def slope(ys: Sequence[Optional[float]]) -> Optional[float]:
    pts = [(i, y) for i, y in enumerate(ys) if y is not None]
    if len(pts) < 2:
        return None
    x, y = np.array(pts, float).T
    return float(np.polyfit(x, y, 1)[0])


def gate(
    windows: Sequence[tuple], feedback_arm: str = FEEDBACK_ARM, control_arm: str = CONTROL_ARM
) -> Dict[str, Any]:
    """`windows`: (registration, report) pairs. RQ11 per feed, windows in time order."""
    by_feed: Dict[str, List[tuple]] = {}
    for doc, rep in windows:
        by_feed.setdefault(doc["feed"], []).append((fb_mod.span(doc)[0], doc, rep))
    out: Dict[str, Any] = {}
    for feed, items in sorted(by_feed.items()):
        items.sort(key=lambda x: x[0])
        series = []
        for _, doc, rep in items:
            series.append({"window": doc["window"], "arms": window_rows(rep, doc)})
        res: Dict[str, Any] = {"windows": series, "arms": {}}
        for arm in (feedback_arm, control_arm):
            margins = [w["arms"].get(arm, {}).get("margin") for w in series]
            rhos = [w["arms"].get(arm, {}).get("rank_correlation") for w in series]
            res["arms"][arm] = {
                "margin": margins,
                "rank_correlation": rhos,
                "margin_slope": slope(margins),
                "rank_correlation_slope": slope(rhos),
            }
        diffs = [
            w["arms"][feedback_arm]["margin"] - w["arms"][control_arm]["margin"]
            for w in series
            if feedback_arm in w["arms"] and control_arm in w["arms"]
        ]
        sd = float(np.std(diffs, ddof=1)) if len(diffs) > 1 else None
        fa, ca = res["arms"][feedback_arm], res["arms"][control_arm]
        res["paired_margin"] = {
            "windows": len(diffs),
            "mean": float(np.mean(diffs)) if diffs else None,
            "sd": sd,
            "t": float(np.mean(diffs)) / (sd / math.sqrt(len(diffs))) if sd else None,
        }
        res["faster"] = {
            "margin": _greater(fa["margin_slope"], ca["margin_slope"]),
            "rank_correlation": _greater(
                fa["rank_correlation_slope"], ca["rank_correlation_slope"]
            ),
        }
        out[feed] = res
    return out


def _greater(a: Optional[float], b: Optional[float]) -> Optional[bool]:
    """`a > b`, with slopes equal to rounding (flat series fit by least squares) not greater."""
    return None if a is None or b is None else a > b + 1e-12


def windows_needed(sd: float, effect: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Windows for a one-sided paired test of the per-window margin difference to detect
    `effect` with `power` (normal approximation), for the pre-registration (plan §11.5)."""
    from scipy.stats import norm

    if sd <= 0 or effect <= 0:
        raise ValueError("sd and effect must be positive")
    z = norm.ppf(1 - alpha) + norm.ppf(power)
    return max(2, int(math.ceil((z * sd / effect) ** 2)))


def render_gaps(window: str, gaps: Mapping[str, Mapping[str, Any]]) -> str:
    lines = [
        f"# Live feedback: window {window}",
        "",
        "Gap = simulated return per step minus live return per decision (conservative fills).",
        "",
        "| State | Share | Decisions | Candidates short | Mean gap | Short |",
        "|---|---|---|---|---|---|",
    ]
    for s, g in sorted(gaps.items()):
        mg = "n/a" if g["mean_gap"] is None else f"{g['mean_gap']:+.2e}"
        lines.append(
            f"| {s} | {g['share']:.0%} | {g['decisions']} | {g['share_short']:.0%} | {mg} "
            f"| {'yes' if g['short'] else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def render_gate(rep: Mapping[str, Any]) -> str:
    def f(v, spec="+.3%"):
        return "n/a" if v is None else format(v, spec)

    lines = ["# Phase 6b gate (RQ11): does live feedback close the sim-to-live gap faster?", ""]
    for feed, r in rep.items():
        lines += [f"## {feed}", "", "| Window | Arm | Candidates | Margin | Rank corr |"]
        lines += ["|---|---|---|---|---|"]
        for w in r["windows"]:
            for arm, a in sorted(w["arms"].items()):
                lines.append(
                    f"| {w['window']} | {arm} | {a['candidates']} | {f(a['margin'])} "
                    f"| {f(a['rank_correlation'], '+.2f')} |"
                )
        lines += ["", "| Arm | Margin slope / window | Rank-corr slope / window |", "|---|---|---|"]
        for arm, a in r["arms"].items():
            lines.append(
                f"| {arm} | {f(a['margin_slope'])} | {f(a['rank_correlation_slope'], '+.3f')} |"
            )
        pm = r["paired_margin"]
        lines += [
            "",
            f"Paired margin difference (feedback minus control): mean {f(pm['mean'])}, "
            f"t {f(pm['t'], '.2f')}, over {pm['windows']} windows. Feedback faster on margin: "
            f"{r['faster']['margin']}; on rank correlation: {r['faster']['rank_correlation']}.",
            "",
        ]
    lines.append(
        "Windows are few and noisy: read this against the pre-registered power estimate "
        "(`phase6b power`), not on its own."
    )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- CLI


def _sets(items: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for item in items:
        key, _, value = item.partition("=")
        try:
            val: Any = json.loads(value)
        except json.JSONDecodeError:
            val = value
        if key.startswith("fit."):
            out.setdefault("fit", {})[key[4:]] = val
        else:
            out[key] = val
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.phase6b", description=__doc__.split("\n")[0]
    )
    ap.add_argument("--registry", default=registry_mod.DEFAULT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("gaps", "build"):
        p = sub.add_parser(name)
        p.add_argument("--window", required=True)
        p.add_argument("--reports", required=True, help="shadow_run's --out directory")
        p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
        if name == "build":
            p.add_argument("--recording", required=True, help="the recorder directory")
            p.add_argument("--feedback", required=True, help="the feedback file to add to")
            p.add_argument("--workers", type=int, default=1)
    g = sub.add_parser("gate")
    g.add_argument("--reports", required=True)
    g.add_argument("--windows", nargs="+", required=True)
    g.add_argument("--out", required=True)
    g.add_argument("--feedback-arm", default=FEEDBACK_ARM)
    g.add_argument("--control-arm", default=CONTROL_ARM)
    pw = sub.add_parser("power", help="windows needed for the paired margin test")
    pw.add_argument("--sd", type=float, required=True, help="SD of the per-window difference")
    pw.add_argument("--effect", type=float, required=True)
    pw.add_argument("--alpha", type=float, default=0.05)
    pw.add_argument("--power", type=float, default=0.8)
    args = ap.parse_args(argv)
    if args.cmd in ("build",):
        from cda_rsi import sanity_gate

        if sanity_gate.guard(f"phase6b {args.cmd}"):
            return 3

    if args.cmd == "power":
        print(windows_needed(args.sd, args.effect, args.alpha, args.power))
        return 0
    if args.cmd == "gate":
        pairs = []
        for w in args.windows:
            doc = registry_mod.load(w, args.registry)
            if not doc.get("scoring"):
                raise SystemExit(f"window {w!r} is not scored")
            with open(os.path.join(args.reports, w, "report.json")) as fh:
                pairs.append((doc, json.load(fh)))
        rep = gate(pairs, args.feedback_arm, args.control_arm)
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, GATE_JSON), "w") as fh:
            json.dump(rep, fh, indent=2, default=float)
        text = render_gate(rep)
        with open(os.path.join(args.out, GATE_MD), "w") as fh:
            fh.write(text)
        print(text)
        return 0
    cfg = fb_mod.settings(_sets(args.set))
    try:
        doc, rep = fb_mod.closed(args.window, args.registry, args.reports, cfg)
    except fb_mod.FeedbackError as e:
        raise SystemExit(str(e))
    gaps = fb_mod.state_gaps(rep, doc, cfg)
    print(render_gaps(args.window, gaps))
    if args.cmd == "gaps":
        return 0
    fb = fb_mod.load(args.feedback)
    if args.window in fb_mod.windows(fb):
        raise SystemExit(f"window {args.window!r} already fed back into {args.feedback}")
    made, skipped = fb_mod.regimes_for(
        gaps, rep, doc, args.recording, cfg, registry_dir=args.registry, workers=args.workers
    )
    fb_mod.write(fb_mod.add_window(fb, doc, gaps, made, skipped), args.feedback)
    for r in made:
        print(f"{r['name']}: state {r['state']}, gap {r['gap']:+.2e}, fit {r['fit_distance']}")
    for s, why in skipped.items():
        print(f"{s}: skipped ({why})")
    print(f"{len(made)} regimes -> {args.feedback}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
