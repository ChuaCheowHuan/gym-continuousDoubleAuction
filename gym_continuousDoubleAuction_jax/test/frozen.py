"""Reading the frozen reference outputs (issue #548).

The differential tests used to run gym-CDA, the RLlib reference, beside the JAX code. Its answers
are now stored under `golden/`, written by generators that ran the reference (`golden/generate*.py`,
kept at the tag `rllib-final`, where the reference is), and the tests compare the JAX code with the file.
`pack`, `freeze_tree` and `render_cases` are the writing side, for a fixture added later.

A long run is stored as a digest per step: `digest` of the step's canonical answer (a short
SHA-256 of its JSON), which keeps a fixture small. The JAX side builds the same canonical answer
from its arrays and must match the digest exactly; the failure message shows the JAX answer.
"""

import base64
import functools
import hashlib
import json
import zlib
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


def pack(array):
    """An array as one string: its dtype, its shape and its bytes, deflated and in base64.
    Floats are stored whole, so a test can hold them to a tolerance."""
    a = np.array(array, copy=True, order="C")
    shape = "x".join(str(n) for n in a.shape)
    return f"{a.dtype.str}:{shape}:{base64.b64encode(zlib.compress(a.tobytes(), 9)).decode()}"


def unpack(text):
    """The array `pack` stored."""
    dtype, shape, data = text.split(":")
    dims = tuple(int(n) for n in shape.split("x")) if shape else ()
    return np.frombuffer(zlib.decompress(base64.b64decode(data)), dtype=dtype).reshape(dims)


#: arrays up to this many numbers are stored whole; a larger one as its sketch
SKETCH_ABOVE = 2048
SKETCH_DIRECTIONS = 16


def sketch(array):
    """A large float array, in a few numbers: its norm and its projections on fixed random unit
    directions (numpy's PCG64 seeded by the array's size, the same on every platform). Two arrays
    within `atol + rtol * |x|` of each other elementwise have sketches within
    `sketch_tolerance(rtol, atol, size, norm)`."""
    x = np.asarray(array, np.float64).ravel()
    directions = np.random.default_rng(x.size).standard_normal((SKETCH_DIRECTIONS, x.size))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    return [float(np.linalg.norm(x)), *(float(v) for v in directions @ x)]


def sketch_tolerance(rtol, atol, size, norm):
    """How far apart two sketches may be when the arrays are within `atol + rtol * |x|`: the
    difference's norm is at most `rtol * norm + atol * sqrt(size)`, and so is every projection."""
    return rtol * norm + atol * float(np.sqrt(size))


def freeze_tree(leaves):
    """A list of arrays as stored: whole (`pack`) up to `SKETCH_ABOVE` numbers, else a sketch."""
    out = []
    for leaf in leaves:
        a = np.asarray(leaf)
        out.append(
            {"whole": pack(a)}
            if a.size <= SKETCH_ABOVE
            else {"sketch": sketch(a), "size": int(a.size)}
        )
    return out


def assert_tree_close(leaves, stored, rtol, atol, where=""):
    """Each array within `atol + rtol * |want|` of the stored one, whole or by its sketch."""
    assert len(leaves) == len(stored), where
    for k, (leaf, want) in enumerate(zip(leaves, stored)):
        a = np.asarray(leaf)
        if "whole" in want:
            np.testing.assert_allclose(
                a, unpack(want["whole"]), rtol=rtol, atol=atol, err_msg=f"{where} {k}"
            )
        else:
            got, ref = np.asarray(sketch(a)), np.asarray(want["sketch"])
            tol = sketch_tolerance(rtol, atol, want["size"], ref[0])
            assert np.abs(got - ref).max() <= tol, (where, k, np.abs(got - ref).max(), tol)
