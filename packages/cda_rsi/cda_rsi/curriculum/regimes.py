"""The market-regime space the curriculum searches, and how a regime is mutated.

A regime is a set of overrides of gym-CDA's `exogenous` group (gym-CDA docs/31), by dotted key,
always with the market on and positions settled at the fundamental. The empty regime, `base`, is
gym-CDA's exogenous defaults: the evaluator's `exo_settlement` validation market.

The space covers the information process (how the fundamental moves, how well and how late the
informed traders see it) and the liquidity around it (noise flow, maker spread and skew). It
never touches the matching rule, fees, horizon or the agents' observation, so every regime has
the same spaces and a trained module plays in any of them.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np

#: dotted key in `exogenous` -> (low, high, integer?). Bounds keep every market valid for
#: gym-CDA's `exogenous.validate` and inside the range Phase 1 measured.
SPACE: Dict[str, Tuple[float, float, bool]] = {
    "fundamental.volatility_ticks": (0.1, 2.0, False),
    "fundamental.jump_prob": (0.0, 0.05, False),
    "fundamental.jump_ticks": (1.0, 12.0, False),
    "fundamental.mean_reversion": (0.0, 0.02, False),
    "informed_traders.count": (0, 3, True),
    "informed_traders.lag_steps": (0, 8, True),
    "informed_traders.signal_noise_ticks": (0.0, 3.0, False),
    "noise_traders.arrival_prob": (0.1, 0.9, False),
    "noise_traders.max_size": (2, 30, True),
    "market_makers.half_spread_ticks": (1, 4, True),
    "market_makers.inventory_skew_ticks": (0.0, 0.2, False),
}

#: Keys a regime may carry but `mutate` never moves: the depth and flow shape that the
#: calibration (plan §7.1.2, `cda_rsi.calibrate`) fits to recorded books. Kept out of `SPACE` so
#: the generator's draws, and Phase 2's runs, are what they were before calibration existed.
EXTRA: Dict[str, Tuple[float, float, bool]] = {
    "market_makers.levels": (1, 10, True),
    "market_makers.level_size": (1, 200, True),
    "noise_traders.count": (1, 6, True),
    "informed_traders.threshold_ticks": (0.0, 4.0, False),
    "informed_traders.max_size": (1, 100, True),
}

#: Every key a regime may set.
KEYS: Dict[str, Tuple[float, float, bool]] = {**SPACE, **EXTRA}

BASE_NAME = "base"


def defaults() -> Dict[str, Any]:
    """gym-CDA's value for every key of `KEYS` (its `config/env_defaults.json`)."""
    from gym_continuousDoubleAuction import config_loader

    exo = config_loader.env_default("exogenous")
    out = {}
    for key in KEYS:
        group, name = key.split(".")
        out[key] = exo[group][name]
    return out


def regime_name(params: Mapping[str, Any]) -> str:
    if not params:
        return BASE_NAME
    blob = json.dumps(dict(sorted(params.items())), sort_keys=True).encode()
    return "r" + hashlib.sha256(blob).hexdigest()[:8]


def make(params: Optional[Mapping[str, Any]] = None, parent: Optional[str] = None) -> dict:
    params = dict(params or {})
    for key in params:
        if key not in KEYS:
            raise KeyError(f"{key!r} is not in the regime space; known: {sorted(KEYS)}")
    params = {k: _cast(k, v) for k, v in params.items()}
    return {"name": regime_name(params), "params": params, "parent": parent}


def base() -> dict:
    return make({})


def env_overrides(regime: Mapping[str, Any]) -> Dict[str, Any]:
    """The env-config keys that build this regime's market.

    A regime with an `env` dict (an evaluator panel regime, as the L0 `regime_mix` part
    writes) is those keys as they stand; otherwise it is the exogenous market with the
    regime's `params` laid over gym-CDA's exogenous defaults."""
    if "env" in regime:
        return copy.deepcopy(dict(regime["env"]))
    exo: Dict[str, Any] = {"enabled": True}
    for key, value in regime.get("params", {}).items():
        group, name = key.split(".")
        exo.setdefault(group, {})[name] = value
    return {"exogenous": exo, "terminal_valuation": "settlement"}


def merge(config: Mapping[str, Any], overrides: Mapping[str, Any]) -> Dict[str, Any]:
    """`config` with `overrides` laid over it, nested dicts merged key by key."""
    out = copy.deepcopy(dict(config))
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def mutate(
    regime: Mapping[str, Any],
    rng: np.random.Generator,
    changes: int = 2,
    step: float = 0.25,
    base_values: Optional[Mapping[str, Any]] = None,
    scales: Optional[Mapping[str, float]] = None,
) -> dict:
    """A child of `regime`: `changes` keys moved by a normal step of `step` x their range.

    `scales`, when given, sets a key's step instead (an absolute standard deviation, such as a
    calibration's spread, `centre`). A key that lands on gym-CDA's default is dropped, so
    equal markets share one name. `EXTRA` keys are carried over, never moved.
    """
    default = dict(base_values if base_values is not None else defaults())
    params = dict(regime.get("params", {}))
    keys = list(SPACE)
    for i in rng.choice(len(keys), size=min(changes, len(keys)), replace=False):
        key = keys[int(i)]
        lo, hi, _ = SPACE[key]
        current = float(params.get(key, default[key]))
        sd = float(scales[key]) if scales and key in scales else step * (hi - lo)
        params[key] = _cast(key, current + rng.normal(0.0, sd))
    params = {k: v for k, v in params.items() if v != _cast(k, default[k])}
    return make(params, parent=regime.get("name"))


def distance(a: Mapping[str, Any], b: Mapping[str, Any], base_values=None) -> float:
    """Largest per-key gap between two regimes, as a fraction of each key's range."""
    va = dict(base_values if base_values is not None else defaults())
    vb = dict(va)
    va.update(a.get("params", {}))
    vb.update(b.get("params", {}))
    return max(abs(float(va[k]) - float(vb[k])) / (SPACE[k][1] - SPACE[k][0]) for k in SPACE)


def centre(calibration: Mapping[str, Any]) -> Tuple[dict, Dict[str, float]]:
    """The calibrated market as a regime, and the per-key steps to mutate around it.

    `calibration` is the result `cda_rsi.calibrate` writes (`fit.json`): its `regime` and, per
    `SPACE` key, its `spread` (the CMA-ES search's final standard deviation, in the key's own
    units). Phase 2's generator starts from this regime instead of gym-CDA's defaults
    (`phase2 --set centre=PATH`).
    """
    reg = make(calibration["regime"]["params"])
    reg["name"] = "cal_" + reg["name"].lstrip("r")
    reg["calibrated"] = True
    spread = {k: float(v) for k, v in (calibration.get("spread") or {}).items() if k in SPACE}
    return reg, spread


def load_centre(path: str) -> Tuple[dict, Dict[str, float]]:
    with open(path) as fh:
        return centre(json.load(fh))


def _cast(key: str, value: Any):
    lo, hi, integer = KEYS[key]
    v = float(np.clip(float(value), lo, hi))
    return int(round(v)) if integer else round(v, 6)


__all__: List[str] = [
    "SPACE",
    "EXTRA",
    "KEYS",
    "BASE_NAME",
    "base",
    "centre",
    "load_centre",
    "defaults",
    "distance",
    "env_overrides",
    "make",
    "merge",
    "mutate",
]
