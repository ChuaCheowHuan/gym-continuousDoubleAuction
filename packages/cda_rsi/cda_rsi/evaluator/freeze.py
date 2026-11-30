"""The evaluator's freeze: a SHA-256 of every file in it, checked before each scoring.

    python -m cda_rsi.evaluator.freeze            # show whether the tree matches FROZEN.sha256
    python -m cda_rsi.evaluator.freeze --approve  # a human re-freezes after reviewing a change

The improvement loop may not edit the evaluator (plan §5, §9). The hash makes an edit visible:
`verify()` raises on any difference, so `score` refuses to run on a changed evaluator until a
person has looked at the change and re-frozen it. A re-freeze is a reviewed commit, never
something a candidate or the loop does.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from typing import Dict

HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN_FILE = os.path.join(HERE, "FROZEN.sha256")
#: Files that make up the evaluator. Everything else in the package (the noise-floor driver,
#: the live recorder, proposers to come) is outside the freeze and may change freely.
SUFFIXES = (".py", ".json")


class EvaluatorChanged(RuntimeError):
    """The evaluator's files differ from the frozen hashes."""


def _sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def current() -> Dict[str, str]:
    """`{file name: sha256}` for every evaluator file as it is on disk now."""
    return {
        name: _sha256(os.path.join(HERE, name))
        for name in sorted(os.listdir(HERE))
        if name.endswith(SUFFIXES) and os.path.isfile(os.path.join(HERE, name))
    }


def digest(hashes: Dict[str, str]) -> str:
    """One hash for the whole evaluator: what a score record cites."""
    text = "".join(f"{h}  {n}\n" for n, h in sorted(hashes.items()))
    return hashlib.sha256(text.encode()).hexdigest()


def frozen() -> Dict[str, str]:
    if not os.path.exists(FROZEN_FILE):
        return {}
    out = {}
    with open(FROZEN_FILE) as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                h, name = line.split(None, 1)
                out[name] = h
    return out


def differences() -> Dict[str, str]:
    """`{file: 'changed' | 'added' | 'removed'}` between the tree and the freeze."""
    now, then = current(), frozen()
    diff = {}
    for name in sorted(set(now) | set(then)):
        if name not in then:
            diff[name] = "added"
        elif name not in now:
            diff[name] = "removed"
        elif now[name] != then[name]:
            diff[name] = "changed"
    return diff


def verify() -> str:
    """Raise `EvaluatorChanged` unless the tree matches the freeze; return its digest."""
    diff = differences()
    if diff:
        listed = ", ".join(f"{n} ({k})" for n, k in diff.items())
        raise EvaluatorChanged(
            f"the frozen evaluator was modified: {listed}. Scores from it would not be "
            "comparable with earlier ones. A person reviews the change and re-freezes with "
            "`python -m cda_rsi.evaluator.freeze --approve`."
        )
    return digest(frozen())


def write() -> str:
    hashes = current()
    with open(FROZEN_FILE, "w") as fh:
        fh.write(
            "# sha256 of each frozen evaluator file. Written by "
            "`python -m cda_rsi.evaluator.freeze --approve` after review; do not edit.\n"
        )
        for name, h in hashes.items():
            fh.write(f"{h}  {name}\n")
    return digest(hashes)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--approve", action="store_true", help="Write FROZEN.sha256 from the files as they are now."
    )
    args = p.parse_args(argv)
    if args.approve:
        print(f"frozen: {write()}")
        return 0
    diff = differences()
    if diff:
        for name, kind in diff.items():
            print(f"{kind:8} {name}")
        return 1
    print(f"unchanged: {digest(frozen())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
