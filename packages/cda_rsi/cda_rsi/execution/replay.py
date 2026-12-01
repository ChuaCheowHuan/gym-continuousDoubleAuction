"""φ on V0 replay (plan §7.1.5): the frozen alpha with each overlay, beside the baselines.

A *replay spec* is the part of a Phase 6 window that fixes the market (`live/shadow_run.py`):

    {"feed": "binance:BTCUSDT", "start_utc": "...", "hours": 6,
     "instrument": {"map": {...}, "baseline_qty": ..., "max_position": ..., "env": {...}},
     "capital": 10000, "decide_ms": 1000, "fill": {...}, "risk": {...}}

`run` plays one recording slice with one lane per (overlay, fill model) plus Phase 6's baselines,
all on one feed and one decision clock, and returns per overlay the return, the drawdown and
the **margin over the best baseline** under each fill model. As in Phase 6, the conservative
model is the one that counts, and a φ that profits only under the optimistic one is marked.

Plan §11.1: live data never scores a candidate twice or ranks candidates for selection. A
tuning or validation slice here is unregistered data set aside for it; `check_unregistered`
refuses a slice that overlaps a registered (scoring) window of the same feed.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional

from cda_rsi.execution import overlay as overlay_mod
from cda_rsi.live import registry
from cda_rsi.live.shadow import fill_models
from cda_rsi.live.shadow_run import BASELINE, ShadowRunner, replay_events, strategies_for

DEFAULTS: Dict[str, Any] = {"drawdown_weight": 0.5}


def _ns(text: str) -> int:
    return int(
        datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1e9
    )


def check_unregistered(spec: Mapping[str, Any], registry_dir: str = registry.DEFAULT_DIR) -> None:
    """Refuse a slice that overlaps a registered window of the same feed (plan §11.1)."""
    if not os.path.isdir(registry_dir):
        return
    a0 = _ns(spec["start_utc"])
    a1 = a0 + int(float(spec["hours"]) * 3600e9)
    for name in sorted(os.listdir(registry_dir)):
        if not name.endswith(".json"):
            continue
        try:
            doc = registry.load(name[: -len(".json")], registry_dir)
        except (registry.RegistryError, KeyError, ValueError):
            continue
        if doc.get("feed") != spec["feed"]:
            continue
        b0 = _ns(doc["start_utc"])
        b1 = b0 + int(float(doc["hours"]) * 3600e9)
        if a0 < b1 and b0 < a1:
            raise PermissionError(
                f"the slice overlaps registered window {doc['window']!r}: registered data "
                "scores candidates once and never tunes them (plan section 11.1)"
            )


def run(
    spec: Mapping[str, Any],
    recording: str,
    act_fn_factory: Callable[[], Callable],
    overlays: Mapping[str, Optional[Mapping[str, Any]]],
    registry_dir: str = registry.DEFAULT_DIR,
    max_events: Optional[int] = None,
    cfg: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Replay `recording` with the alpha under each named overlay (`None`: no overlay)."""
    from cda_rsi.live.adapter import InstrumentMap, MirrorAdapter
    from cda_rsi.live.strategies import AgentStrategy

    cfg = dict(DEFAULTS, **(cfg or {}))
    check_unregistered(spec, registry_dir)
    inst = spec["instrument"]
    strategies: Dict[str, Callable] = {}
    for name, phi in overlays.items():
        if name.startswith(BASELINE):
            raise ValueError(f"an overlay may not be named {name!r}")
        phi = None if phi is None else overlay_mod.validate(phi)

        def make(name=name, phi=phi):
            adapter = MirrorAdapter(InstrumentMap(**inst["map"]), inst.get("env"))
            return AgentStrategy(name, adapter, act_fn_factory(), overlay=phi)

        strategies[name] = make
    doc = dict(spec, candidates=[])
    strategies.update(strategies_for(doc))
    fm = spec.get("fill", {})
    runner = ShadowRunner(
        strategies,
        fill_models(
            fm.get("latency_ms", 50.0), fm.get("taker_fee", 0.001), fm.get("maker_fee", 0.0)
        ),
        float(spec["capital"]),
        spec.get("risk"),
        float(spec.get("decide_ms", 1000.0)),
    )
    runner.run(replay_events(doc, recording), max_events)
    lanes = runner.lane_results(trials=max(1, len(overlays)))
    return {"lanes": lanes, "overlays": margins(lanes, overlays, cfg), "events": runner.events}


def margins(
    lanes: List[Mapping[str, Any]], overlays: Mapping[str, Any], cfg: Mapping[str, Any]
) -> Dict[str, Any]:
    by = {(r["name"], r["model"]): r for r in lanes}
    models = sorted({r["model"] for r in lanes})
    out: Dict[str, Any] = {}
    for name in overlays:
        entry: Dict[str, Any] = {}
        for m in models:
            r = by.get((name, m))
            if r is None:
                continue
            base = [v["return"] for (n, mm), v in by.items() if n.startswith(BASELINE) and mm == m]
            best = max(base) if base else 0.0
            entry[m] = {
                "return": r["return"],
                "max_drawdown": r["max_drawdown"],
                "best_baseline": best,
                "margin": r["return"] - best,
                "conduct_flags": r["conduct"]["flags"],
                "final_position": r["final_position"],
            }
        cons, opt = entry.get("conservative"), entry.get("optimistic")
        entry["profitable_only_optimistic"] = bool(
            opt and opt["return"] > 0 and (cons is None or cons["return"] <= 0)
        )
        entry["objective"] = (
            None
            if cons is None or cons["conduct_flags"]
            else cons["margin"] - float(cfg["drawdown_weight"]) * (cons["max_drawdown"] or 0.0)
        )
        out[name] = entry
    return out
