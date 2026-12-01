"""The target a calibration fits, and the standardised distance to it (plan §7.1.2).

A `Target` is built from the statistics of several recorded days. Each statistic's centre is its
mean over the days, and its scale is its standard deviation across them: a statistic that moves a
lot from day to day counts for less. The scale is floored (`rel_floor` x |centre|, and
`abs_floor`), so a statistic that happens to agree across a few days does not dominate.

The distance is the root mean square of the per-statistic z-scores, over the statistics the
target defines, each softly capped at `cap` (`cap x tanh(|z| / cap)`), so one statistic the
simulator cannot reach does not swamp the rest, and the search still sees which way is better.
A statistic the target defines but the simulation does not (a kurtosis of a mid that never
moved) costs the full `cap`, more than any finite miss: a degenerate market never wins by
leaving statistics undefined. `residuals` gives every raw z, so a statistic the simulator cannot
express shows as a large residual rather than hiding in the total.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import numpy as np

REL_FLOOR = 0.1
ABS_FLOOR = 1e-3
CAP = 10.0


class Target:
    def __init__(
        self,
        days: Mapping[str, Mapping[str, Optional[float]]],
        rel_floor: float = REL_FLOOR,
        abs_floor: float = ABS_FLOOR,
        exclude: Iterable[str] = (),
        weights: Optional[Mapping[str, float]] = None,
    ):
        if not days:
            raise ValueError("a target needs at least one day of statistics")
        self.days = {d: dict(v) for d, v in days.items()}
        self.rel_floor = float(rel_floor)
        self.abs_floor = float(abs_floor)
        self.exclude = set(exclude)
        self.weights = dict(weights or {})
        self.centre: Dict[str, float] = {}
        self.spread: Dict[str, Optional[float]] = {}
        self.scale: Dict[str, float] = {}
        keys = sorted({k for v in self.days.values() for k in v})
        for k in keys:
            if k in self.exclude:
                continue
            vals = [v[k] for v in self.days.values() if v.get(k) is not None]
            if not vals:
                continue
            c = float(np.mean(vals))
            sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else None
            self.centre[k] = c
            self.spread[k] = sd
            self.scale[k] = max(sd or 0.0, self.rel_floor * abs(c), self.abs_floor)

    @property
    def names(self) -> List[str]:
        return sorted(self.centre)

    def residuals(self, sim: Mapping[str, Optional[float]]) -> Dict[str, Optional[float]]:
        """Raw z per statistic; None where the simulation leaves the statistic undefined."""
        out: Dict[str, Optional[float]] = {}
        for k in self.names:
            v = sim.get(k)
            out[k] = None if v is None else (float(v) - self.centre[k]) / self.scale[k]
        return out

    def distance(self, sim: Mapping[str, Optional[float]], cap: float = CAP) -> float:
        z = self.residuals(sim)
        if not z:
            return 0.0
        w = np.array([float(self.weights.get(k, 1.0)) for k in z])
        zz = np.array([cap if v is None else cap * math.tanh(abs(v) / cap) for v in z.values()])
        return float(math.sqrt(np.sum(w * zz**2) / np.sum(w)))

    def to_json(self) -> Dict[str, Any]:
        return {
            "days": sorted(self.days),
            "centre": self.centre,
            "spread": self.spread,
            "scale": self.scale,
            "rel_floor": self.rel_floor,
            "abs_floor": self.abs_floor,
            "exclude": sorted(self.exclude),
            "weights": self.weights,
        }


def compare(
    target: Target,
    calibrated: Mapping[str, Optional[float]],
    default: Mapping[str, Optional[float]],
) -> Dict[str, Any]:
    """Gate (a), statistic by statistic: is the calibrated market closer than the default?

    Passes when the calibrated distance is lower and at least half the statistics are closer
    (|z| smaller or equal). The statistics that got worse are listed, since a closer total
    can hide one that matters.
    """
    zc, zd = target.residuals(calibrated), target.residuals(default)
    rows = {}
    closer = 0
    for k in target.names:
        better = _abs(zc[k]) <= _abs(zd[k])
        closer += int(better)
        rows[k] = {
            "target": target.centre[k],
            "calibrated": calibrated.get(k),
            "default": default.get(k),
            "z_calibrated": zc[k],
            "z_default": zd[k],
            "closer": better,
        }
    dc, dd = target.distance(calibrated), target.distance(default)
    n = len(rows)
    worse = sorted((k for k, r in rows.items() if not r["closer"]), key=lambda k: -_abs(zc[k]))
    return {
        "distance_calibrated": dc,
        "distance_default": dd,
        "closer": closer,
        "statistics": n,
        "worse": worse,
        "passed": bool(dc < dd and closer * 2 >= n),
        "rows": rows,
    }


def _abs(z: Optional[float]) -> float:
    """|z|, an undefined statistic counting as the worst miss."""
    return math.inf if z is None else abs(z)


def largest(residuals: Mapping[str, Optional[float]], n: int = 5) -> Sequence[tuple]:
    return sorted(residuals.items(), key=lambda kv: -_abs(kv[1]))[:n]


__all__ = ["ABS_FLOOR", "CAP", "REL_FLOOR", "Target", "compare", "largest"]
