"""The curriculum's state file: what the next training generation plays against, and where.

One JSON file per run, written by `cda_rsi.phase2` between generations and read by the env
wrapper (`extension`) at every episode reset in every env runner. It holds:

- `population`: frozen modules from earlier generations, each a policy spec the evaluator's
  `panel.build_policy` accepts (`kind: "module"`, `checkpoint`, `module_id`), or scripted
  members (`kind` and `params` of an evaluator scripted policy, e.g. the panel's opponents);
- `opponent_mix`: a weight per population member plus `league`, the seat left to gym-CDA's own
  opponent pool (random baselines and champions). Opponent seats are drawn from it;
- `regimes`: the markets of the next generation, each with a sampling weight;
- `payoffs`: the meta-game matrix the mix was solved from, kept so the next generation only
  plays the new rows.

Writes go to a temporary file and are renamed over the old one, so a reader never sees half a
file.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, List, Optional

from cda_rsi.curriculum import regimes as regimes_mod

LEAGUE = "league"
VERSION = 1


def initial(arm: str, root: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A new run's state; `root` is its starting market (a calibrated centre), else base."""
    return {
        "version": VERSION,
        "arm": arm,
        "generation": 0,
        "population": [],
        "opponent_mix": [{"member": LEAGUE, "weight": 1.0}],
        "regimes": [dict(root or regimes_mod.base(), weight=1.0)],
        "payoffs": {"names": [LEAGUE], "matrix": [[0.0]]},
        "history": [],
    }


def write(state: Dict[str, Any], path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".state-", suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=2, default=float)
    os.replace(tmp, path)


def read(path: str) -> Dict[str, Any]:
    with open(path) as fh:
        state = json.load(fh)
    if state.get("version") != VERSION:
        raise ValueError(f"{path}: state version {state.get('version')!r}, expected {VERSION}")
    return state


def weights(entries: List[Dict[str, Any]]) -> List[float]:
    """Normalised `weight`s; all zero (or negative) falls back to uniform."""
    w = [max(float(e.get("weight", 0.0)), 0.0) for e in entries]
    total = sum(w)
    if total <= 0:
        return [1.0 / len(entries)] * len(entries) if entries else []
    return [x / total for x in w]


def scripted_member(spec: Dict[str, Any]) -> Dict[str, Any]:
    """A population entry for an evaluator scripted policy (a panel opponent spec)."""
    from cda_rsi.evaluator import opponents

    if spec["kind"] not in opponents.SCRIPTED:
        raise ValueError(f"unknown scripted policy {spec['kind']!r}")
    return {"name": spec["name"], "kind": spec["kind"], "params": dict(spec.get("params") or {})}


def member(state: Dict[str, Any], name: str) -> Dict[str, Any]:
    for m in state["population"]:
        if m["name"] == name:
            return m
    raise KeyError(name)
