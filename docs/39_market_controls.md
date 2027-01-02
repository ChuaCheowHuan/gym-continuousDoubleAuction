# Synthetic market controls and paired diagnostics

[controls.py](../evaluation/controls.py) supplies deterministic control decisions and diagnostics
for supplied synthetic observations. Its flat control holds; the quoting control supplies both
visible prices; the random control uses an externally supplied binary draw; and the frozen control
calls a supplied policy with a read-only projection of public scalar observation fields. Old
champions can use the same frozen interface. No policy receives the reference fields through this
interface. This is an interface boundary, not process isolation: the caller must keep protected
paths out of policy closures, globals, derived features and controller inputs.

matched_attribution compares supplied price paths with the same scenario, reference and outside
stream IDs. It reports reference and control movements separately, their difference, active-minus-control
difference, deviations from the reference at the end, and whether the difference shrinks after
the declared withdrawal index. A common external trend requires the control and reference moves
to agree at each supplied point within an explicit tolerance; divergence is unexplained.
The reference path is evaluator-only and is not returned. A moving reference and identical active
and control paths show a common trend; a difference that shrinks after withdrawal is a diagnostic
of candidate-associated movement. Matching IDs alone does not establish causal identification,
independence or actual equality of random streams. Callers must validate those properties.

Reference settlement requires explicit exogenous flow and produces a diagnostic mark from the
same supplied cash, position and starting NAV. It is not executable liquidation. Closed-market
assessment uses the independent [economic evaluator](38_economic_evaluator.md) and caller-supplied
price limits. Opening and closing price diagnostics must agree with available fresh book midpoints;
when a midpoint is unavailable the displacement is unknown. Exceeding the outside-share threshold
holds the case and rejects qualification even
when both midpoint and executable returns are positive. An exact boundary does not trigger the
hold. Synthetic evidence is always ineligible for release.

The fidelity fixture requires a development-purpose comparison, explicit development split and
stream allowlists, unsealed streams, and an explicit independence declaration. Non-independent
evidence remains inconclusive. It compares a supplied distance and
coverage with explicitly supplied limits.
Its fixture verdict is separate from the supplied trading return. Component digests are checked
against caller-supplied expected policy, simulator and controller values via the versioned research
schema. Missing or mismatched digests are rejected. A fixture fidelity pass is not empirical market
calibration or trading qualification. evidence_record revalidates and wraps each result in a
schema-compatible event with a deterministic comparison-scoped ID and evidence dependency. The
registry retains separately versioned results and rejects conflicting reuse. Each evidence event
contains the SHA-256 digest of the canonical comparison record. Schema replay checks that binding
against the earlier authoritative comparison, including component IDs, split, streams and evaluator
metadata. Registry publication and index rebuild use that replay, so an orphan or changed comparison
cannot silently acquire evidence. The digest checks internal consistency rather than authenticating
external provenance. The caller is
responsible for independent observations,
uncertainty, provenance, regime coverage, authenticated identities and protected split access.

The [synthetic tests](../tests/test_market_controls.py) use supplied arrays and the existing
[baseline fixture](../tests/fixtures/closed_staged/cases.json), schema and registry. They do not
launch markets or establish trading performance. Real data, runs and calibration require the
separate approvals and plans in the roadmap.
