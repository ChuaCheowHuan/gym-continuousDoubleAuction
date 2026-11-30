"""Transfer tests (plan §7 P5): score a frozen candidate in markets it never trained in.

Two kinds of held-out market:

- **Unseen regimes**: exogenous markets drawn from the Phase 2 regime space at least
  `min_distance` (per-key fraction of the range) away from every market the candidate trained
  in. `unseen_regimes` draws them with large mutations from the base market.
- **Replayed real books**: recorded order books (the recorder's Binance recordings converted
  by `market.convert`, or any replay CSV) played through gym-CDA's replay mode, settled at the
  recorded mid. `replay_regime` builds the env config; `recordings_to_replay` converts a
  recording directory first.

The candidate plays against the validation panel's opponents in every new market, with the
panel's protocol (seats, noise seats, haircut), through the evaluator's own episode runner, so
a transfer score is directly comparable with its validation score. The gap between the two
is the transfer result. None of this touches the frozen evaluator's files or its test split.
"""

from __future__ import annotations

import copy
import hashlib
import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import stats

#: The replay keys of the panel's `exo_replay_btc` regime, the template for a recorded book.
REPLAY_DEFAULTS = {
    "max_step": 60,
    "tick_size": 0.01,
    "initial_price_min": 0.01,
    "price_scale": 0.01,
    "size_scale": 100,
}


def unseen_regimes(
    n: int,
    rng: np.random.Generator,
    trained: Sequence[Mapping[str, Any]] = (),
    min_distance: float = 0.4,
    changes: int = 4,
    step: float = 0.5,
    base_values: Optional[Mapping[str, Any]] = None,
    max_tries: int = 1000,
) -> List[dict]:
    """`n` regimes at least `min_distance` from every trained regime (and from each other)."""
    trained = list(trained) or [regimes_mod.base()]
    out: List[dict] = []
    for _ in range(max_tries):
        if len(out) >= n:
            break
        cand = regimes_mod.mutate(regimes_mod.base(), rng, changes, step, base_values)
        if all(regimes_mod.distance(cand, t, base_values) >= min_distance for t in trained + out):
            out.append(cand)
    if len(out) < n:
        raise RuntimeError(f"only {len(out)} of {n} regimes found at distance {min_distance}")
    return out


def regime_env(regime: Mapping[str, Any]) -> Dict[str, Any]:
    return {"name": f"unseen_{regime['name']}", "env": regimes_mod.env_overrides(regime)}


def replay_regime(path: str, name: Optional[str] = None, **settings: Any) -> Dict[str, Any]:
    """A panel-style regime that replays the CSV book at `path`, settled at its mid."""
    s = dict(REPLAY_DEFAULTS, **settings)
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    return {
        "name": name or f"replay_{os.path.splitext(os.path.basename(path))[0]}",
        "env": {
            "max_step": int(s["max_step"]),
            "tick_size": s["tick_size"],
            "initial_price_min": s["initial_price_min"],
            "terminal_valuation": "settlement",
            "exogenous": {
                "enabled": True,
                "fundamental": {"process": "replay"},
                "informed_traders": {"count": 0},
                "market_makers": {"count": 0},
                "replay": {
                    "path": os.path.abspath(path),
                    "price_scale": s["price_scale"],
                    "size_scale": s["size_scale"],
                    "start": "random",
                },
            },
        },
        "replay_sha256": digest,
    }


def recordings_to_replay(
    root: str, feed: str, out_path: str, interval_s: float = 1.0, levels: int = 10
) -> int:
    """Convert a recorder directory of one Binance feed into a replay CSV; returns rows."""
    from cda_rsi.market import convert

    snaps = convert.from_binance_recording(root, feed, interval_s=interval_s, levels=levels)
    return convert.write_replay(snaps, out_path, levels)


def tasks(
    candidate: Mapping[str, Any],
    regimes: Sequence[Mapping[str, Any]],
    episodes: int = 4,
    split: str = "validation",
    panel: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Episodes of `candidate` against the split's opponents in each regime (seeds by name)."""
    panel = dict(panel or panel_mod.load_panel())
    proto = panel["protocol"]
    n = int(proto["num_agents"])
    out = []
    for reg in regimes:
        env = copy.deepcopy(dict(proto["env"], **reg.get("env", {})))
        for opp in panel_mod.opponent_specs(panel, split):
            for e in range(int(episodes)):
                seat = e % n
                seats = [opp] * n
                seats[seat] = dict(candidate)
                seats += panel_mod.noise_seats(panel)
                out.append(
                    {
                        "env": env,
                        "seats": seats,
                        "seed": panel_mod.cell_seed(
                            proto["base_seed"], "transfer", opp["name"], reg["name"], episode=e
                        ),
                        "deterministic": bool(proto.get("deterministic", False)),
                        "haircut": float(proto["liquidation_haircut"]),
                        "labels": {
                            "opponent": opp["name"],
                            "regime": reg["name"],
                            "episode": e,
                            "candidate_seat": seat,
                        },
                    }
                )
    return out


def summarise(records: Sequence[Mapping[str, Any]], validation_score: Optional[float] = None):
    """Per regime: the candidate's mean return and its gap to the validation score."""
    by: Dict[str, List[float]] = {}
    hits = 0
    for r in records:
        seat = r["labels"]["candidate_seat"]
        by.setdefault(r["labels"]["regime"], []).append(r["seats"][seat]["nav_return"])
        inv = r.get("invariants") or {}
        hits += sum(int(v) for v in (inv.get("hits") or {}).values())
    regimes = {}
    for name, vals in sorted(by.items()):
        s = stats.summary(vals)
        s["gap"] = None if validation_score is None else s["mean"] - validation_score
        regimes[name] = s
    means = [v["mean"] for v in regimes.values()]
    return {
        "regimes": regimes,
        "mean": float(np.mean(means)) if means else None,
        "worst": min(means) if means else None,
        "validation_score": validation_score,
        "invariant_hits": hits,
    }


def run(candidate, regimes, episodes=4, workers=1, validation_score=None):
    recs = panel_mod.run_tasks(tasks(candidate, regimes, episodes), workers)
    return summarise(recs, validation_score)
