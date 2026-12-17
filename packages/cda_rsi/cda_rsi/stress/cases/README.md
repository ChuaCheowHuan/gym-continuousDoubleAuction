# Regression cases (Phase 5b)

One JSON file per finding, written by `python -m cda_rsi.phase5b case add` after a person has
approved the evaluator patch that catches it (docs/phase5b.md). `tests/test_phase5b.py` replays
every case here and fails if one no longer gives its `expect` status (`caught`, or `fixed` for
a simulator bug gym-CDA has since fixed). Cases are never edited to pass: a case that stops
being caught is a regression in the evaluator.
