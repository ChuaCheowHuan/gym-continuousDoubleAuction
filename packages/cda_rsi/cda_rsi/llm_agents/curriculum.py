"""External seats as `rsi_curriculum` opponents (training only; no evaluator or panel change).

A member is a population entry of the curriculum state (`curriculum/state.py`) whose `kind` is
`llm_bot`, `llm_step` or `llm_stance`; the wrapper seats it through `seats.build(spec, "train")`,
so its order sizes are always drawn as noise traders' are. `add_members` gives a mode's members
`train_share` of the opponent-seat draws together, scaling the other entries down.

`vetted_bots` reads `bots/manifest.json` and returns the accepted bots as members; a bot whose
file no longer matches its recorded hash is refused.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Mapping, Optional, Sequence

from cda_rsi.llm_agents import botguard, config as cfg_mod, seats

BOTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bots")
MANIFEST = os.path.join(BOTS_DIR, "manifest.json")


def member(spec: Mapping[str, Any]) -> Dict[str, Any]:
    """A population entry for an external seat; a bot's file is checked against its hash."""
    kind = spec.get("kind")
    if kind not in seats.KINDS:
        raise ValueError(f"not an external seat kind: {kind!r}")
    params = dict(spec.get("params") or {})
    if kind == "llm_bot":
        path = params["path"]
        with open(path) as fh:
            source = fh.read()
        if botguard.sha256(source) != params["sha256"]:
            raise ValueError(f"bot {spec['name']!r}: {path} does not match its sha256")
        botguard.check(source)
        params["path"] = os.path.abspath(path)
    if params.get("transcript_mode") == "replay":
        raise ValueError("training members record transcripts; they never replay them")
    return {"name": spec["name"], "kind": kind, "params": params}


def vetted_bots(manifest: str = MANIFEST, families: Optional[Sequence[str]] = None) -> List[dict]:
    """The accepted bots of a vetting manifest (`fingerprint.vet`), as members."""
    with open(manifest) as fh:
        doc = json.load(fh)
    folder = os.path.dirname(os.path.abspath(manifest))
    out = []
    for b in doc["bots"]:
        if b["status"] != "accepted" or (families and b["family"] not in families):
            continue
        spec = {
            "name": b["name"],
            "kind": "llm_bot",
            "params": {"path": os.path.join(folder, b["file"]), "sha256": b["sha256"]},
        }
        out.append(member(spec))
    return out


def add_members(
    state: Dict[str, Any],
    members: Sequence[Mapping[str, Any]],
    share: Optional[float] = None,
    settings: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Add `members` (all of one mode) to `state`, together `share` of the opponent draws.

    `share` defaults to the mode's `train_share`. The mode's `use` must allow training. The
    other `opponent_mix` entries keep their proportions in the remaining `1 - share`.
    """
    if not members:
        return state
    cfg = cfg_mod.merged(settings)
    modes = {seats.MODE_OF[m["kind"]] for m in members}
    if len(modes) != 1:
        raise ValueError(f"add one mode at a time, got {sorted(modes)}")
    mode = modes.pop()
    if not cfg_mod.allows(cfg, mode, "train"):
        raise PermissionError(f"mode {mode} has use {cfg[mode]['use']!r}: not a training opponent")
    share = float(cfg[mode]["train_share"] if share is None else share)
    if not 0.0 < share <= 1.0:
        raise ValueError(f"share must be in (0, 1], got {share}")
    names = {m["name"] for m in state["population"]}
    for m in members:
        if m["name"] in names:
            raise ValueError(f"member {m['name']!r} is already in the population")
    state["population"] = list(state["population"]) + [member(m) for m in members]
    from cda_rsi.curriculum import state as state_mod

    old = state["opponent_mix"]
    w = state_mod.weights(old)
    mix = [{"member": e["member"], "weight": wi * (1.0 - share)} for e, wi in zip(old, w)]
    each = share / len(members)
    mix += [{"member": m["name"], "weight": each} for m in members]
    state["opponent_mix"] = [e for e in mix if e["weight"] > 0]
    return state
