"""Pieces Phase 3's loops share: scoring a checkpoint, its module directories, seeds, JSON state."""

from __future__ import annotations

import json
import os
import tempfile
import zlib
from typing import Any, Dict, List, Optional

import numpy as np

from cda_rsi import noise_floor


def key(text: str) -> int:
    """A stable integer for a name, for seeding generators (Python's `hash` is salted)."""
    return zlib.crc32(text.encode())


def rng(*parts: Any) -> np.random.Generator:
    return np.random.default_rng([p if isinstance(p, int) else key(str(p)) for p in parts])


def write_json(obj: Any, path: str) -> None:
    """Atomic: a reader never sees half a file."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(obj, fh, indent=2, default=float)
    os.replace(tmp, path)


def read_json(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path) as fh:
        return json.load(fh)


def module_dirs(checkpoint: str) -> Dict[str, str]:
    """`{module_id: saved RLModule dir}` of a checkpoint's trainable modules (gym-CDA's
    `init_weights_from` takes this)."""
    return {
        m: os.path.abspath(os.path.join(checkpoint, "learner_group", "learner", "rl_module", m))
        for m in noise_floor.trainable_modules(checkpoint)
    }


def score_checkpoint(
    checkpoint: str,
    label: str,
    workers: int,
    split: str = "validation",
    unseal_test: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Every trainable module of `checkpoint` through the frozen evaluator, one row each."""
    from cda_rsi.evaluator.score import score

    rows = []
    for module in noise_floor.trainable_modules(checkpoint):
        spec = {
            "name": f"{label}:{module}",
            "kind": "module",
            "checkpoint": os.path.abspath(checkpoint),
            "module_id": module,
        }
        rec = score(spec, split, workers, unseal_test=unseal_test)
        rows.append(
            {
                "module": module,
                "checkpoint": os.path.abspath(checkpoint),
                "score": rec["score"],
                "score_sem": rec["score_sem"],
                "status": rec["status"],
                "marked_score": rec["marked_score"],
                "activity": rec["activity"],
                "cells": rec["cells"],
                "evaluator": rec["evaluator"],
            }
        )
        print(f"{spec['name']}: {rec['score']:+.4%} [{rec['status']}]", flush=True)
    return rows


def fitness(rows: List[Dict[str, Any]]) -> Optional[float]:
    """Mean evaluator score over a checkpoint's modules; None if any was rejected or unscored.

    A rejected module (an invariant hit) makes the run unfit: the loop must never select a run
    for breaking the ledger.
    """
    if not rows or any(r["status"] != "ok" or r["score"] is None for r in rows):
        return None
    return float(np.mean([r["score"] for r in rows]))
