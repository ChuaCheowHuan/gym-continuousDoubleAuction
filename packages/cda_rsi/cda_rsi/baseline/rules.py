"""Specs and builders for the baseline seats, which live in the evaluator (`evaluator/baselines.py`).

The rules are official evaluator seats (Approval 1, given 2026-12-04): `python -m
cda_rsi.evaluator score --baseline <kind>` scores one, and this package's `score.panel_score`
calls that same `score`. They are re-exported here for the dataset builder, the tuner and L0.
"""

from __future__ import annotations

from typing import Any, Dict

from cda_rsi.evaluator.baselines import (
    HIDDEN,
    PUBLIC,
    RULES,
    GatedPredictor,
    LargePrint,
    Oracle,
    Predictor,
)
from cda_rsi.evaluator.opponents import Policy

__all__ = [
    "HIDDEN",
    "PUBLIC",
    "RULES",
    "GatedPredictor",
    "LargePrint",
    "Oracle",
    "Predictor",
    "build",
    "describe",
    "spec",
]


def build(spec: Dict[str, Any]) -> Policy:
    """A seat from a spec: `{"kind": <rule>, "params": {...}}`, or any evaluator scripted kind."""
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.build_policy(spec, deterministic=False)


def describe(spec: Dict[str, Any]) -> str:
    params = dict(spec.get("params") or {})
    if isinstance(params.get("model"), dict):
        params["model"] = "<fitted>"
    inner = ",".join(f"{k}={v}" for k, v in sorted(params.items()))
    return f"{spec['kind']}({inner})"


def spec(kind: str, **params) -> Dict[str, Any]:
    if kind not in RULES:
        raise ValueError(f"unknown baseline {kind!r}; known: {sorted(RULES)}")
    return {"name": kind, "kind": kind, "params": params}
