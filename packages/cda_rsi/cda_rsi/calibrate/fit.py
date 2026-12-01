"""Fit the exogenous market's parameters to a target with CMA-ES, and check them on held-out days.

The search space is every key a regime may set (`curriculum/regimes.KEYS`: the information
process and liquidity keys Phase 2 mutates, plus the depth and flow keys only calibration
moves), each scaled to [0, 1] by its bounds. A point is scored by simulating the market with
background traders only (`series.simulate`) for `episodes` seeded episodes and taking the
`Target`'s distance from the mean of their statistics. Every point uses the same seeds (common
random numbers), so two points differ by their parameters, not by luck.

The result (`fit.json`) holds the best regime, its statistics and per-statistic residuals, the
default market's statistics and distance on the same seeds, and `spread`: the search's final
standard deviation per key, in the key's units, which Phase 2's generator uses as its mutation
step around the calibrated centre (`regimes.centre`).
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from cda_rsi.calibrate import series as series_mod
from cda_rsi.calibrate import stats as stats_mod
from cda_rsi.calibrate.distance import Target, compare
from cda_rsi.curriculum import regimes as regimes_mod

#: Seeds of the fit's episodes start here; the held-out check's start at CHECK_SEED.
FIT_SEED = 1_000
CHECK_SEED = 2_000

DEFAULTS: Dict[str, Any] = {
    "evals": 300,  # CMA-ES evaluations (plan: 200 to 500)
    "popsize": 12,
    "sigma0": 0.25,  # initial step, as a fraction of each key's range
    "episodes": 2,  # seeded episodes per evaluation
    "steps": 2000,  # steps per episode
    "levels": 10,
    "seed": 0,
}


def keys(selected: Optional[Sequence[str]] = None) -> List[str]:
    out = list(selected or regimes_mod.KEYS)
    for k in out:
        if k not in regimes_mod.KEYS:
            raise KeyError(f"{k!r} is not a regime key; known: {sorted(regimes_mod.KEYS)}")
    return out


def encode(values: Mapping[str, Any], names: Sequence[str]) -> np.ndarray:
    x = []
    for k in names:
        lo, hi, _ = regimes_mod.KEYS[k]
        x.append((float(values[k]) - lo) / (hi - lo))
    return np.clip(np.asarray(x, float), 0.0, 1.0)


def decode(x: Sequence[float], names: Sequence[str]) -> Dict[str, Any]:
    out = {}
    for k, v in zip(names, x):
        lo, hi, _ = regimes_mod.KEYS[k]
        out[k] = regimes_mod._cast(k, lo + float(np.clip(v, 0.0, 1.0)) * (hi - lo))
    return out


def exogenous(params: Mapping[str, Any]) -> Dict[str, Any]:
    """The gym-CDA `exogenous` group for these parameters (gym-CDA defaults elsewhere)."""
    return regimes_mod.env_overrides(regimes_mod.make(params))["exogenous"]


def _episode(task: Tuple[Dict[str, Any], int, int, int]) -> Dict[str, Optional[float]]:
    params, seed, steps, levels = task
    s = series_mod.simulate(exogenous(params), steps, seed, levels)
    return stats_mod.compute(s)


class Simulator:
    """Statistics of a parameter set, averaged over seeded episodes; optionally in parallel."""

    def __init__(self, steps: int, episodes: int, levels: int, seed0: int, workers: int = 1):
        self.steps, self.episodes, self.levels = int(steps), int(episodes), int(levels)
        self.seeds = [int(seed0) + i for i in range(self.episodes)]
        self.workers = int(workers)
        self._pool = ProcessPoolExecutor(self.workers) if self.workers > 1 else None

    def many(self, points: Sequence[Mapping[str, Any]]) -> List[Dict[str, Optional[float]]]:
        tasks = [(dict(p), s, self.steps, self.levels) for p in points for s in self.seeds]
        rows = list(self._pool.map(_episode, tasks)) if self._pool else [_episode(t) for t in tasks]
        e = self.episodes
        return [stats_mod.mean_stats(rows[i * e : (i + 1) * e]) for i in range(len(points))]

    def one(self, params: Mapping[str, Any]) -> Dict[str, Optional[float]]:
        return self.many([params])[0]

    def close(self) -> None:
        if self._pool:
            self._pool.shutdown()


def fit(
    target: Target,
    cfg: Optional[Mapping[str, Any]] = None,
    names: Optional[Sequence[str]] = None,
    workers: int = 1,
    log: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    try:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # cma warns when matplotlib is missing
            import cma
    except ImportError as e:  # pragma: no cover - depends on the install
        raise RuntimeError(
            "calibration needs the `cma` package: pip install 'cda-rsi[calibrate]'"
        ) from e

    cfg = dict(DEFAULTS, **(cfg or {}))
    names = keys(names)
    default_values = regimes_mod.defaults()
    sim = Simulator(cfg["steps"], cfg["episodes"], cfg["levels"], FIT_SEED, workers)
    started = time.time()
    try:
        default_stats = sim.one({})
        default_d = target.distance(default_stats)
        x0 = encode(default_values, names)
        es = cma.CMAEvolutionStrategy(
            list(x0),
            float(cfg["sigma0"]),
            {
                "bounds": [0.0, 1.0],
                "popsize": int(cfg["popsize"]),
                "seed": int(cfg["seed"]) + 1,  # cma reads 0 as "draw a seed"
                "verbose": -9,
            },
        )
        best = {"distance": default_d, "params": {}, "stats": default_stats}
        history = [{"evals": 1, "best": default_d, "generation_best": default_d}]
        n = 1
        while n < int(cfg["evals"]) and not es.stop():
            xs = es.ask()
            points = [_changed(decode(x, names), default_values) for x in xs]
            rows = sim.many(points)
            ds = [target.distance(r) for r in rows]
            es.tell(xs, ds)
            n += len(xs)
            i = int(np.argmin(ds))
            if ds[i] < best["distance"]:
                best = {"distance": ds[i], "params": points[i], "stats": rows[i]}
            history.append({"evals": n, "best": best["distance"], "generation_best": ds[i]})
            if log:
                log(f"evals {n}: generation best {ds[i]:.3f}, best {best['distance']:.3f}")
        sd = np.asarray(es.result.stds, float)
    finally:
        sim.close()
    spread = {}
    for k, s in zip(names, sd):
        lo, hi, _ = regimes_mod.KEYS[k]
        spread[k] = float(s * (hi - lo))
    regime = regimes_mod.make(best["params"])
    return {
        "regime": regime,
        "params": dict(default_values, **best["params"]),
        "distance": best["distance"],
        "stats": best["stats"],
        "residuals": target.residuals(best["stats"]),
        "default": {
            "distance": default_d,
            "stats": default_stats,
            "residuals": target.residuals(default_stats),
        },
        "spread": spread,
        "keys": names,
        "history": history,
        "evals": n,
        "seconds": time.time() - started,
        "settings": cfg,
        "seeds": sim.seeds,
        "target": target.to_json(),
    }


def _changed(params: Mapping[str, Any], default: Mapping[str, Any]) -> Dict[str, Any]:
    """Only the keys that differ from gym-CDA's defaults, as a regime stores them."""
    return {k: v for k, v in params.items() if v != regimes_mod._cast(k, default[k])}


def check(
    result: Mapping[str, Any],
    target: Target,
    cfg: Optional[Mapping[str, Any]] = None,
    workers: int = 1,
) -> Dict[str, Any]:
    """Gate (a) on held-out days: calibrated vs default, on seeds the fit never used."""
    cfg = dict(DEFAULTS, **dict(result.get("settings") or {}), **(cfg or {}))
    sim = Simulator(cfg["steps"], cfg["episodes"], cfg["levels"], CHECK_SEED, workers)
    try:
        cal, default = sim.many([result["regime"]["params"], {}])
    finally:
        sim.close()
    out = compare(target, cal, default)
    out["days"] = sorted(target.days)
    out["seeds"] = sim.seeds
    return out


def split_days(
    days: Mapping[str, Any], holdout: Sequence[str] = (), last: int = 0
) -> Tuple[List[str], List[str]]:
    """(fit days, held-out days): the named days, or else the `last` days in order, held out."""
    names = sorted(days)
    if holdout:
        held = [d for d in names if d in set(holdout)]
    elif last > 0:
        held = names[-last:]
    else:
        held = []
    unknown = sorted(set(holdout) - set(names))
    if unknown:
        raise KeyError(f"held-out days {unknown} are not in the statistics; have {names}")
    fit_days = [d for d in names if d not in held]
    if not fit_days:
        raise ValueError("every day is held out: nothing left to fit")
    return fit_days, held


def panel_regime(result: Mapping[str, Any], name: str) -> Dict[str, Any]:
    """A proposed validation regime for the evaluator's panel (plan §7.1.2, output 3).

    The evaluator is frozen: this is only a proposal. A person adds it to `panel.json` and
    re-freezes (CLAUDE.md rule 1).
    """
    return {
        "name": name,
        "split": "validation",
        "env": regimes_mod.env_overrides(result["regime"]),
        "source": "cda_rsi.calibrate",
        "fit_distance": result["distance"],
        "target_days": (result.get("target") or {}).get("days", []),
    }


def registry_exclusions(registry: Optional[str] = None) -> List[Tuple[int, int]]:
    """(start_ns, end_ns) of every registered live window not yet scored (plan §11.1).

    A window is a test set until it is scored; after that its data may join the validation
    replay set. Calibration only uses validation data, so these windows are cut out of every
    recording, whatever the feed.
    """
    import json
    from datetime import datetime, timezone

    from cda_rsi.live import registry as registry_mod

    folder = registry or registry_mod.DEFAULT_DIR
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(folder, name)) as fh:
            doc = json.load(fh)
        if doc.get("scoring"):
            continue
        start = datetime.strptime(doc["start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        t0 = int(start.timestamp() * 1e9)
        out.append((t0, t0 + int(float(doc["hours"]) * 3600 * 1e9)))
    return out


__all__ = [
    "CHECK_SEED",
    "DEFAULTS",
    "FIT_SEED",
    "Simulator",
    "check",
    "decode",
    "encode",
    "exogenous",
    "fit",
    "keys",
    "panel_regime",
    "registry_exclusions",
    "split_days",
]
