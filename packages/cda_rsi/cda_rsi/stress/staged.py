"""Run `harden.evaluate_here` with a staged evaluator (plan §7.1.3).

    python -m cda_rsi.stress.staged SPEC.json OUT.json

`harden.run_staged` starts this with the staging root first on `PYTHONPATH`, so `cda_rsi`
here is the staged copy, patch applied. It replays the finding's case and scores the scripted
baselines without the freeze check (a staged evaluator is unfrozen until a person approves it),
and records which package it imported so the caller can refuse a run that saw the live one.
"""

from __future__ import annotations

import json
import sys


def main(argv=None) -> int:
    spec_path, out_path = (argv or sys.argv[1:])[:2]
    from cda_rsi.learner import common
    from cda_rsi.stress import harden

    with open(spec_path) as fh:
        spec = json.load(fh)
    common.write_json(harden.evaluate_here(spec), out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
