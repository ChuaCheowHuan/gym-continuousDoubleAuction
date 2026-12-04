"""Priority 4: how many training seeds an L0 result needs, and when to stop adding them.

The sanity gate tests one checkpoint over 20 cells, so it measures evaluation noise, not seed
noise. Across seeds the exogenous noise floor is sd 1.41 pt with heavy tails (3 of 32 modules
near -7.5%), which Welch's t-test handles badly. This module fixes, before any run, the rule a
config's seeds are judged by (docs/seed_plan.md):

**The stopping rule** (written down before the first seed, so a lucky first seed cannot end
the test). Seeds are added in looks of 3, then 5, then 8. Each seed contributes its score (the
mean exo score of its final modules, or a paired difference against another arm on the same
seed) and whether one of its checkpoints passed `sanity_gate check`.

- Look 1 (3 seeds): **futility only**. Stop and call it a fail if no seed passed the gate, or
  if the mean score is at or below zero. A win is never declared on 3 seeds.
- Looks 2 and 3 (5, then 8 seeds): **pass** if at least `ceil(0.6 n)` seeds passed the gate and
  the one-sided t-test of mean > 0 gives p < 0.025 (0.05 split over the two looks that can pass,
  Bonferroni, so the family-wise error stays at or below 0.05). At look 2, stop as a fail on the
  same futility conditions as look 1. Otherwise add seeds.
- After look 3 with no pass: fail.

Beside the t-test, every look reports a one-sided Wilcoxon signed-rank p and a bootstrap p of
the mean, so a result that rests on one outlying seed is visible; they do not decide.

`table` turns a measured seed sd into seeds needed per gap, against passive (one sample) and
between two arms (`evaluator.stats.seeds_needed`).

    python -m cda_rsi.seedplan decide --scores seeds.json
    python -m cda_rsi.seedplan table --sd 1.41 --gaps 2 1 0.5
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
from scipy import stats as st

#: Seeds at each look; the rule above is written for these.
LOOKS = (3, 5, 8)
#: Family-wise alpha, split over the looks that can declare a pass.
ALPHA = 0.05
PASS_LOOKS = (5, 8)
#: Share of seeds that must have a checkpoint passing the sanity gate.
GATE_SHARE = 0.6


def alpha_per_look() -> float:
    return ALPHA / len(PASS_LOOKS)


def t_greater(x: Sequence[float]) -> Optional[float]:
    """One-sided one-sample t-test of mean > 0."""
    a = np.asarray(x, float)
    if a.size < 2:
        return None
    if np.ptp(a) <= 1e-15 * max(1.0, abs(float(a.mean()))):
        return 0.0 if a.mean() > 0 else 1.0
    return float(st.ttest_1samp(a, 0.0, alternative="greater").pvalue)


def wilcoxon_greater(x: Sequence[float]) -> Optional[float]:
    """One-sided Wilcoxon signed-rank p of a positive median shift (exact for small n)."""
    a = np.asarray(x, float)
    a = a[a != 0]
    if a.size < 1:
        return None
    return float(st.wilcoxon(a, alternative="greater").pvalue)


def bootstrap_greater(x: Sequence[float], n_boot: int = 10_000, seed: int = 0) -> Optional[float]:
    """One-sided bootstrap p of mean > 0: the share of resampled means at or below zero,
    resampling the centred data (the null) and comparing with the observed mean."""
    a = np.asarray(x, float)
    if a.size < 2:
        return None
    rng = np.random.default_rng(seed)
    centred = a - a.mean()
    means = centred[rng.integers(0, a.size, size=(n_boot, a.size))].mean(1)
    return float((np.sum(means >= a.mean()) + 1) / (n_boot + 1))


def look(scores: Sequence[float], passed: Sequence[bool]) -> Dict[str, Any]:
    """The decision at one look: `pass`, `fail` or `more` (add seeds), and its numbers."""
    n = len(scores)
    if n != len(passed):
        raise ValueError("one gate result per seed")
    if n not in LOOKS:
        raise ValueError(f"looks are at {LOOKS} seeds; got {n}")
    x = np.asarray(scores, float)
    n_pass = int(sum(bool(p) for p in passed))
    need = math.ceil(GATE_SHARE * n)
    p_t = t_greater(x)
    out: Dict[str, Any] = {
        "seeds": n,
        "mean": float(x.mean()),
        "sd": float(x.std(ddof=1)) if n > 1 else None,
        "gate_passes": n_pass,
        "gate_needed": need,
        "p_t": p_t,
        "p_wilcoxon": wilcoxon_greater(x),
        "p_bootstrap": bootstrap_greater(x),
        "alpha": alpha_per_look() if n in PASS_LOOKS else 0.0,
    }
    futile = n_pass == 0 or x.mean() <= 0
    if n in PASS_LOOKS and n_pass >= need and p_t is not None and p_t < out["alpha"]:
        out["decision"] = "pass"
    elif n == LOOKS[-1]:
        out["decision"] = "fail"
    elif futile:
        out["decision"] = "fail"
    else:
        out["decision"] = "more"
    out["next_seeds"] = LOOKS[LOOKS.index(n) + 1] if out["decision"] == "more" else None
    return out


def decide(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Run the rule over seeds in the order given (seed order is fixed before the runs).

    Each record: `{"seed", "score", "gate_passed"}`. Looks are taken at 3, 5 and 8 seeds; the
    first look that ends the test decides. With fewer seeds than the next look, the verdict
    is `incomplete`.
    """
    looks: List[Dict[str, Any]] = []
    for n in LOOKS:
        if len(records) < n:
            return {"decision": "incomplete", "looks": looks, "seeds_needed": n}
        res = look([r["score"] for r in records[:n]], [r["gate_passed"] for r in records[:n]])
        looks.append(res)
        if res["decision"] != "more":
            return {"decision": res["decision"], "looks": looks, "seeds_used": n}
    raise AssertionError("unreachable: the last look always decides")


def table(sd: float, gaps: Sequence[float], alpha: float = ALPHA, power: float = 0.8) -> List[Dict]:
    """Seeds needed per gap (normal approximation): against passive, and per arm for two arms."""
    from cda_rsi.evaluator.stats import seeds_needed

    z = st.norm.ppf(1 - alpha / 2) + st.norm.ppf(power)
    rows = []
    for g in gaps:
        rows.append(
            {
                "gap": float(g),
                "seeds_vs_passive": max(2, math.ceil((z * sd / g) ** 2)),
                "seeds_per_arm": seeds_needed(sd, g, alpha, power),
            }
        )
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.seedplan",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decide", help="apply the stopping rule to per-seed records (JSON list)")
    d.add_argument("--scores", required=True)
    t = sub.add_parser("table", help="seeds needed per gap at a measured seed sd")
    t.add_argument("--sd", type=float, required=True)
    t.add_argument("--gaps", type=float, nargs="+", default=[2.0, 1.0, 0.5])
    args = ap.parse_args(argv)
    if args.cmd == "decide":
        with open(args.scores) as fh:
            res = decide(json.load(fh))
        print(json.dumps(res, indent=1))
        return 0
    for r in table(args.sd, args.gaps):
        print(
            f"gap {r['gap']:g}: {r['seeds_vs_passive']} seeds vs passive, "
            f"{r['seeds_per_arm']} per arm for two arms"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
