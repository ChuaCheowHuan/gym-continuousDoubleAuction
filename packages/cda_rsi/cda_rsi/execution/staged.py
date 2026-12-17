"""Score requests on the staged evaluator (`execution.scoring.StagedScorer`).

    python -m cda_rsi.execution.staged REQUESTS.json OUT.json

Started with the staging root first on `PYTHONPATH`, so `cda_rsi` here is the staged copy
with the overlay patch. It scores without the freeze check (a staged evaluator is unfrozen
until a person approves it) and records which package it imported, so the caller can refuse
a run that saw the live one.
"""

from __future__ import annotations

import json
import os
import sys


def main(argv=None) -> int:
    spec_path, out_path = (argv or sys.argv[1:])[:2]
    import cda_rsi
    from cda_rsi.execution import scoring
    from cda_rsi.learner import common

    with open(spec_path) as fh:
        spec = json.load(fh)
    records = [scoring.score_here(r, check_freeze=False) for r in spec["requests"]]
    common.write_json(
        {"package": os.path.dirname(os.path.abspath(cda_rsi.__file__)), "records": records},
        out_path,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
