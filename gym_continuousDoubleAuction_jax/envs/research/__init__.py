"""The research layer: the `cda_selfplay` market rebuilt as optional overlays on the JAX exchange (Phase 7).

Every overlay is off by default, so the default behavior is gym-CDA's (the whole parity suite is the proof).
Nothing here is in gym-CDA, so these overlays have no differential test against it: they are checked against
`cda_selfplay` itself, through golden fixtures generated from it (`test/golden/generate_research.py`).
The plan is `docs/phase7.md`.
"""
