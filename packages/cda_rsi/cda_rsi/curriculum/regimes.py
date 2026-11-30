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

BASE_NAME = "base"


def defaults() -> Dict[str, Any]:
    """gym-CDA's value for every key of `SPACE` (its `config/env_defaults.json`)."""
    from gym_continuousDoubleAuction import config_loader

    exo = config_loader.env_default("exogenous")
    out = {}
    for key in SPACE:
        group, name = key.split(".")
        out[key] = exo[group][name]
    return out


def regime_name(params: Mapping[str, Any]) -> str:
    if not params:
        return BASE_NAME
    blob = json.dumps(dict(sorted(params.items())), sort_keys=True).encode()
    return "r" + hashlib.sha256(blob).hexdigest()[:8]


def make(params: Optional[Mapping[str, Any]] = None, parent: Optional[str] = None) -> dict:
    params = {k: _cast(k, v) for k, v in dict(params or {}).items()}
    for key in params:
        if key not in SPACE:
            raise KeyError(f"{key!r} is not in the regime space; known: {sorted(SPACE)}")
    return {"name": regime_name(params), "params": params, "parent": parent}


def base() -> dict:
    return make({})


def env_overrides(regime: Mapping[str, Any]) -> Dict[str, Any]:
    """The env-config keys that build this regime's market."""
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
) -> dict:
    """A child of `regime`: `changes` keys moved by a normal step of `step` x their range.

    A key that lands on gym-CDA's default is dropped, so equal markets share one name.
    """
    default = dict(base_values if base_values is not None else defaults())
    params = dict(regime.get("params", {}))
    keys = list(SPACE)
    for i in rng.choice(len(keys), size=min(changes, len(keys)), replace=False):
        key = keys[int(i)]
        lo, hi, _ = SPACE[key]
        current = float(params.get(key, default[key]))
        params[key] = _cast(key, current + rng.normal(0.0, step * (hi - lo)))
    params = {k: v for k, v in params.items() if v != _cast(k, default[k])}
    return make(params, parent=regime.get("name"))


def distance(a: Mapping[str, Any], b: Mapping[str, Any], base_values=None) -> float:
    """Largest per-key gap between two regimes, as a fraction of each key's range."""
    va = dict(base_values if base_values is not None else defaults())
    vb = dict(va)
    va.update(a.get("params", {}))
    vb.update(b.get("params", {}))
    return max(abs(float(va[k]) - float(vb[k])) / (SPACE[k][1] - SPACE[k][0]) for k in SPACE)


def _cast(key: str, value: Any):
    lo, hi, integer = SPACE[key]
    v = float(np.clip(float(value), lo, hi))
    return int(round(v)) if integer else round(v, 6)


__all__: List[str] = [
    "SPACE",
    "BASE_NAME",
    "base",
    "defaults",
    "distance",
    "env_overrides",
    "make",
    "merge",
    "mutate",
]
