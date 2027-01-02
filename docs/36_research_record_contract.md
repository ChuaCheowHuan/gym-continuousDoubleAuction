# Research record contract, version 1

The versioned JSON contract in [schema.py](../research/schema.py) and the synthetic
[examples](../tests/fixtures/research_schema/records.json) provide the shared interface for
[#621](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/621),
[#622](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/622) and
[#654](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/654).
The contract uses no vendor, active training job or existing run directory.

Each record has a version, kind, unique event ID and synthetic flag. Version 1 supports proposal,
trial, attempt, snapshot, evaluation, release, comparison and rollback records. Required keys are
listed in schema.py. JSON null denotes unknown or absent. The snapshot records checkpoint and
restart lineage. Evaluation preserves raw outcomes, costs, intervals and verdict separately.

A comparison identifies the policy, encoder, world model, simulator, controller, benchmark and
data versions. Each present component has an ID, digest and parent ID. An absent world model
is represented by null. Comparison records include input identity, availability, instrument and
units, stream and split IDs, seed, population, episode, trader, adaptation, checkpoint, approval,
reservation, receipt and eligibility. Synthetic records cannot qualify. Legacy scores retain
unknown fields in outcomes with unavailable values explicitly null and an ineligible flag.

Canonical encoding sorts keys, rejects non-finite numbers and requires version 1. Replay treats
identical event IDs as idempotent and rejects conflicting duplicates. A referenced comparison
freezes the benchmark, data, metric and evaluator identities and all non-target components.
A policy target may also change its encoder and world model. Simulator and controller targets
freeze both. Each component version ID is scoped by component kind and has one immutable digest
and parent ID across replayed comparisons. Sealed streams cannot be reused or relabelled. Receipt
and reservation IDs are unique. Rollback retains observations and propagates invalidity through
comparison references and evidence links. Validation rejects non-finite numbers, including nested
values and numeric overflow; null remains available for unknown values.

The in-memory fixture replay does not authenticate digests, persist a ledger, enforce permissions
or perform economic qualification. Consumers must validate provenance, chronological availability,
time and unit semantics, stream access, approval authority, protected splits and decision rules.
Null or synthetic evidence cannot supply missing evidence. Closed-market evidence alone cannot
qualify a live candidate. Terminal-only baseline scores leave path quantities unknown.

Run python -m pytest tests/test_research_schema.py -q for fixture checks. The baseline import example
reads the synthetic closed-staged fixture. Fixture results do not measure trading performance.
