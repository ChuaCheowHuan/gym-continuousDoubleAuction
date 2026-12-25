"""Reading the frozen reference outputs (issue #548).

The differential tests used to run gym-CDA, the RLlib reference, beside the JAX code. Its answers
are now stored under `golden/`, written by the generators there (`golden/generate*.py`, the only
files under `test/` that import the reference), and the tests compare the JAX code with the file.

A long run is stored as a digest per step: `digest` of the step's canonical answer (a short
SHA-256 of its JSON), which keeps a fixture small. The JAX side builds the same canonical answer
from its arrays and must match the digest exactly; the failure message shows the JAX answer.
"""

import functools
import hashlib
import json
from pathlib import Path

import numpy as np

GOLDEN = Path(__file__).resolve().parent / "golden"


@functools.lru_cache(maxsize=None)
def load(name):
    """A stored fixture, by file name under `golden/` (read once; do not change what it returns)."""
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def canon(value):
    """A value as plain JSON types: tuples and sets to lists (sets sorted), numpy to Python."""
    if isinstance(value, dict):
        return {str(k): canon(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted(canon(v) for v in value)
    if isinstance(value, (list, tuple)):
        return [canon(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value)
    return value


def dumps(value):
    """The canonical JSON of a value: one spelling for one value."""
    return json.dumps(canon(value), sort_keys=True, separators=(",", ":"))


def digest(value):
    """A short exact fingerprint of a value: 12 hex digits (48 bits) of the SHA-256 of its JSON.
    It guards against drift, not against an adversary: two different answers share one by
    chance once in 2^48."""
    return hashlib.sha256(dumps(value).encode()).hexdigest()[:12]


def render_cases(cases):
    """A fixture of named cases, one case to a line, so that a change is a readable diff."""
    lines = ",\n".join(f"{json.dumps(k)}:{dumps(v)}" for k, v in sorted(cases.items()))
    return "{\n" + lines + "\n}\n"
