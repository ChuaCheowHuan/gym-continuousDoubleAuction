"""The statistics the evaluator accepts a change by (plan §8).

A change is accepted only if it separates from its parent beyond the measured seed spread,
corrected for the number of candidates tried. These are the pieces: a summary of a set of
per-seed scores, Welch's t-test between two such sets, Holm's step-down correction, and the
power calculation that turns a measured seed spread into "how many seeds separate two arms".
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence

import numpy as np
from scipy import stats as _st


def summary(values: Sequence[float]) -> Dict[str, Optional[float]]:
    x = np.asarray([v for v in values if v is not None], dtype=float)
    n = int(x.size)
    if n == 0:
        return {"n": 0, "mean": None, "std": None, "sem": None}
    std = float(x.std(ddof=1)) if n > 1 else None
    return {
        "n": n,
        "mean": float(x.mean()),
        "std": std,
        "sem": None if std is None else std / math.sqrt(n),
    }


def welch(a: Sequence[float], b: Sequence[float]) -> Dict[str, Optional[float]]:
    """Two-sided Welch t-test of mean(a) != mean(b); NaN-free, None when undefined."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 2 or b.size < 2:
        return {
            "t": None,
            "p": None,
            "diff": float(a.mean() - b.mean()) if a.size and b.size else None,
        }
    res = _st.ttest_ind(a, b, equal_var=False)
    t = float(res.statistic)
    p = float(res.pvalue)
    return {
        "t": None if math.isnan(t) else t,
        "p": None if math.isnan(p) else p,
        "diff": float(a.mean() - b.mean()),
    }


def holm(pvalues: Sequence[Optional[float]], alpha: float = 0.05) -> List[bool]:
    """Holm-Bonferroni: which hypotheses are rejected at family-wise level `alpha`."""
    order = sorted(range(len(pvalues)), key=lambda i: (pvalues[i] is None, pvalues[i] or 0.0))
    reject = [False] * len(pvalues)
    m = len(pvalues)
    for rank, i in enumerate(order):
        p = pvalues[i]
        if p is None or p > alpha / (m - rank):
            break
        reject[i] = True
    return reject


def seeds_needed(
    sigma: float, delta: float, alpha: float = 0.05, power: float = 0.8, comparisons: int = 1
) -> Optional[int]:
    """Seeds per arm for a two-sided test to detect a mean gap `delta` (normal approximation).

    `sigma` is the across-seed standard deviation of one arm's score; `comparisons` divides
    alpha (Bonferroni, the worst case of Holm) for a generation that tries that many candidates.
    """
    if not sigma or not delta or sigma <= 0 or delta <= 0:
        return None
    z_a = _st.norm.ppf(1 - alpha / (2 * comparisons))
    z_b = _st.norm.ppf(power)
    return max(2, math.ceil(2 * ((z_a + z_b) * sigma / delta) ** 2))


def min_detectable(
    sigma: float, seeds: int, alpha: float = 0.05, power: float = 0.8, comparisons: int = 1
) -> Optional[float]:
    """The smallest mean gap `seeds` seeds per arm detect with the given power."""
    if not sigma or seeds < 2:
        return None
    z_a = _st.norm.ppf(1 - alpha / (2 * comparisons))
    z_b = _st.norm.ppf(power)
    return float((z_a + z_b) * sigma * math.sqrt(2.0 / seeds))


def accept(
    child: Sequence[float], parent: Sequence[float], candidates_tried: int = 1, alpha: float = 0.05
) -> Dict[str, object]:
    """Accept `child` over `parent` only if it is better and separates after correction."""
    test = welch(child, parent)
    threshold = alpha / max(1, candidates_tried)
    better = test["diff"] is not None and test["diff"] > 0
    separated = test["p"] is not None and test["p"] < threshold
    return {
        "accepted": bool(better and separated),
        "diff": test["diff"],
        "p": test["p"],
        "alpha_corrected": threshold,
    }
