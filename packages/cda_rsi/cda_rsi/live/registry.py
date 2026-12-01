"""Pre-registration of live windows (plan §11.1): live data is a test set, scored once.

Before a window starts, `register` writes `<registry>/<window>.json` with everything the result
will be judged by: the candidates (checkpoint, module, the module files' SHA-256), their
simulated scores, the baselines, the instrument and its mapping, the fill models, the risk
limits, the window's start and length, and the pass thresholds. The file is written once: a
second `register` of the same window refuses, so thresholds cannot move after the fact.

`claim_scoring` marks the window as scored; a second claim refuses (pass `rescore_reason` to
override, which is logged in the file and in the report). `verify_candidates` re-hashes each
module before the window runs, so the agent that trades is the agent that was registered.

The default registry is `cda_rsi/live/registry/` in this repository, so a registration is a
commit (plan §11.1); `--registry` points elsewhere.

A candidate trained with live feedback (plan §7.1.4) is tested on fresh data only: `register`
refuses a candidate whose Phase 2 run was fed this window, or a window that overlaps one it was
fed on the same feed (`curriculum.feedback.fed_windows` finds them from the checkpoint).
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.path.join(HERE, "registry")

REQUIRED = (
    "window",
    "stage",
    "feed",
    "instrument",
    "candidates",
    "start_utc",
    "hours",
    "thresholds",
)
STAGES = ("V0", "V1", "V2", "P7")

DEFAULT_THRESHOLDS = {
    # Margin, under the conservative fill model, over the best baseline's return (fraction of
    # capital, whole window).
    "min_margin_over_baselines": 0.0,
    # The deflated Sharpe must exceed this.
    "min_deflated_sharpe": 0.95,
    # Conduct flags or a kill-switch trip fail the window.
    "conduct_clean": True,
}


class RegistryError(RuntimeError):
    pass


def path_for(window: str, registry: str = DEFAULT_DIR) -> str:
    if not window or "/" in window or window.startswith("."):
        raise RegistryError(f"bad window id {window!r}")
    return os.path.join(registry, f"{window}.json")


def module_hash(checkpoint: str, module_id: str) -> str:
    from cda_rsi.evaluator.panel import module_hash as _h

    return _h(checkpoint, module_id)


def _default_lineage(checkpoint: str) -> List[str]:
    from cda_rsi.curriculum.feedback import fed_windows

    return fed_windows(checkpoint)


def check_fresh(spec: Dict[str, Any], registry: str = DEFAULT_DIR, lineage=None) -> None:
    """Refuse a candidate fed back from this window, or from one overlapping it."""
    from cda_rsi.curriculum.feedback import overlaps

    lineage = lineage or _default_lineage
    for c in spec["candidates"]:
        fed = list(c.get("feedback_windows") or [])
        if c.get("checkpoint"):
            fed += lineage(c["checkpoint"])
        for w in fed:
            if w == spec["window"]:
                raise RegistryError(f"candidate {c['name']!r} was trained on window {w!r}")
            if os.path.exists(path_for(w, registry)) and overlaps(load(w, registry), spec):
                raise RegistryError(
                    f"candidate {c['name']!r} was trained on window {w!r}, which overlaps "
                    f"{spec['window']!r}: live feedback is tested on fresh data only"
                )


def register(
    spec: Dict[str, Any], registry: str = DEFAULT_DIR, hasher=module_hash, lineage=None
) -> str:
    missing = [k for k in REQUIRED if k not in spec]
    if missing:
        raise RegistryError(f"registration is missing {missing}")
    if spec["stage"] not in STAGES:
        raise RegistryError(f"stage must be one of {STAGES}")
    path = path_for(spec["window"], registry)
    if os.path.exists(path):
        raise RegistryError(f"{path} exists: a window is registered once")
    check_fresh(spec, registry, lineage)
    doc = dict(spec)
    doc["thresholds"] = dict(DEFAULT_THRESHOLDS, **spec["thresholds"])
    cands = []
    for c in spec["candidates"]:
        c = dict(c)
        if c.get("checkpoint"):
            c["sha256"] = hasher(c["checkpoint"], c["module_id"])
        cands.append(c)
    doc["candidates"] = cands
    doc["registered_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    doc["scoring"] = []
    os.makedirs(registry, exist_ok=True)
    with open(path, "x") as fh:
        json.dump(doc, fh, indent=2)
    return path


def load(window: str, registry: str = DEFAULT_DIR) -> Dict[str, Any]:
    path = path_for(window, registry)
    if not os.path.exists(path):
        raise RegistryError(f"window {window!r} is not registered ({path})")
    with open(path) as fh:
        return json.load(fh)


def verify_candidates(doc: Dict[str, Any], hasher=module_hash) -> List[str]:
    """Names of candidates whose module files no longer match the registration."""
    bad = []
    for c in doc["candidates"]:
        if c.get("sha256") and hasher(c["checkpoint"], c["module_id"]) != c["sha256"]:
            bad.append(c["name"])
    return bad


def claim_scoring(
    window: str, registry: str = DEFAULT_DIR, rescore_reason: Optional[str] = None
) -> Dict[str, Any]:
    doc = load(window, registry)
    if doc["scoring"] and not rescore_reason:
        raise RegistryError(f"window {window!r} was already scored at {doc['scoring'][0]['utc']}")
    doc["scoring"].append(
        {
            "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "reason": rescore_reason or "first",
        }
    )
    path = path_for(window, registry)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(doc, fh, indent=2)
    os.replace(tmp, path)
    return doc
