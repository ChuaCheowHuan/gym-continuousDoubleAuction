"""Offline examples and integrity checks for the versioned research contract."""

import copy
import json
from pathlib import Path

import pytest

from research import schema

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests/fixtures/research_schema/records.json"


@pytest.fixture
def records():
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))


def test_round_trip_and_explicit_missing(records):
    for record in records:
        assert schema.encode(schema.decode(schema.encode(record))) == schema.encode(record)
    baseline = next(r for r in records if r["kind"] == "comparison")
    assert baseline["components"]["world_model"] is None
    assert baseline["checkpoint_id"] is None
    for kind in ("policy", "simulator", "controller"):
        assert any(r["kind"] == "proposal" and r["target"] == kind for r in records)


def test_unknown_version_and_missing_fields(records):
    bad = copy.deepcopy(records[0])
    bad["version"] = 2
    with pytest.raises(ValueError, match="unknown version"):
        schema.decode(json.dumps(bad))
    comparison = next(r for r in records if r["kind"] == "comparison")
    for field in (
        "target",
        "metric_version",
        "streams",
        "purpose",
        "split_id",
        "approval_ref",
        "reservation_id",
        "receipt_id",
        "input_digest",
    ):
        bad = copy.deepcopy(comparison)
        del bad[field]
        with pytest.raises(ValueError):
            schema.encode(bad)


def test_idempotent_event_and_conflicting_id(records):
    event = next(r for r in records if r["kind"] == "comparison")
    assert len(schema.replay([event, event])["records"]) == 1
    other = copy.deepcopy(event)
    other["purpose"] = "changed"
    with pytest.raises(ValueError, match="conflicting event"):
        schema.replay([event, other])


def test_frozen_counterparts_and_sealed_streams(records):
    reference = next(r for r in records if r["kind"] == "comparison")
    candidate = copy.deepcopy(reference)
    candidate.update(
        id="comparison-2",
        target="policy",
        reference_id=reference["id"],
        receipt_id="receipt-2",
        reservation_id="reservation-2",
        streams=[{"id": "stream-2", "sealed": True}],
    )
    candidate["components"]["policy"]["digest"] = "candidate-policy"
    assert len(schema.replay([reference, candidate])["records"]) == 2
    changed = copy.deepcopy(candidate)
    changed["components"]["simulator"]["digest"] = "changed"
    with pytest.raises(ValueError, match="frozen counterpart"):
        schema.replay([reference, changed])
    candidate["streams"] = reference["streams"]
    with pytest.raises(ValueError, match="sealed stream"):
        schema.replay([reference, candidate])


def test_duplicate_billing_and_rollback(records):
    reference = next(r for r in records if r["kind"] == "comparison")
    candidate = copy.deepcopy(reference)
    candidate.update(
        id="comparison-2",
        streams=[{"id": "another", "sealed": False}],
        reservation_id="another-reservation",
    )
    with pytest.raises(ValueError, match="duplicate receipt"):
        schema.replay([reference, candidate])
    rollback = next(r for r in records if r["kind"] == "rollback")
    state = schema.replay([reference, rollback])
    assert state["invalidated"] == [reference["id"]]
    assert state["records"][reference["id"]] == reference


def test_baseline_legacy_fields_preserved_without_eligibility():
    path = ROOT / "tests/fixtures/closed_staged/cases.json"
    baseline = json.loads(path.read_text(encoding="utf-8"))["cases"]["complete"]["score.json"]
    baseline["unknown_future_field"] = {"value": 17}
    imported = schema.legacy_import(baseline, "legacy-score")
    assert schema.decode(schema.encode(imported))["outcomes"] == baseline
    assert imported["verdict"] is None
    assert "ineligible" in imported["flags"]


def test_rollback_propagates_to_claims(records):
    comparison = next(r for r in records if r["kind"] == "comparison")
    release = copy.deepcopy(next(r for r in records if r["kind"] == "release"))
    release["evidence_ids"] = [comparison["id"]]
    rollback = next(r for r in records if r["kind"] == "rollback")
    state = schema.replay([comparison, release, rollback])
    assert state["invalidated"] == ["comparison-1", "release-1"]
    assert state["records"]["release-1"] == release


def test_sealed_stream_cannot_be_relabelled_and_synthetic_cannot_qualify(records):
    original = next(r for r in records if r["kind"] == "comparison")
    candidate = copy.deepcopy(original)
    candidate.update(id="other", receipt_id="other", reservation_id="other")
    candidate["streams"][0]["sealed"] = False
    with pytest.raises(ValueError, match="sealed stream"):
        schema.replay([original, candidate])
    candidate["eligibility"] = True
    with pytest.raises(ValueError, match="synthetic"):
        schema.encode(candidate)


def test_prior_stream_use_and_later_rollback_dependencies(records):
    comparison = next(r for r in records if r["kind"] == "comparison")
    earlier = copy.deepcopy(comparison)
    earlier["streams"][0]["sealed"] = False
    later = copy.deepcopy(comparison)
    later.update(id="later", receipt_id="later", reservation_id="later")
    with pytest.raises(ValueError, match="sealed stream"):
        schema.replay([earlier, later])
    rollback = next(r for r in records if r["kind"] == "rollback")
    assert schema.replay([rollback, comparison])["invalidated"] == [comparison["id"]]
