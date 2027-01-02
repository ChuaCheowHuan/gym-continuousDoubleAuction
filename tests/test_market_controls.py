"""Synthetic, offline controls and market-attribution fixtures for #621."""

import copy
import json
import sqlite3
from pathlib import Path

import pytest

from evaluation import controls, economic
from research import registry

ROOT = Path(__file__).resolve().parents[1]


def test_controls_do_not_receive_hidden_reference():
    observation = {
        "time": 0,
        "best_bid": 99,
        "best_ask": 101,
        "position": 0,
        "cash": 1000,
        "time_remaining": 10,
        "reference_price": 999,
        "reference_path": [999],
        "private": "secret",
    }
    assert controls.control_action("flat", observation, size=None, draw=None, frozen=None) == {
        "action": "hold"
    }
    assert controls.control_action("quoting", observation, size=2, draw=None, frozen=None) == {
        "action": "quote",
        "bid": 99,
        "ask": 101,
        "size": 2,
    }
    assert (
        controls.control_action("random", observation, size=2, draw=0, frozen=None)["action"]
        == "buy"
    )
    assert (
        controls.control_action("random", observation, size=2, draw=1, frozen=None)["action"]
        == "sell"
    )
    seen = []

    def frozen(public):
        seen.append(dict(public))
        with pytest.raises(TypeError):
            public["time"] = 7
        return {"action": "hold"}

    assert controls.control_action("frozen", observation, size=None, draw=None, frozen=frozen) == {
        "action": "hold"
    }
    assert (
        "reference_price" not in seen[0]
        and "reference_path" not in seen[0]
        and "private" not in seen[0]
    )
    assert controls.control_action(
        "quoting", dict(observation, best_bid=None), size=2, draw=None, frozen=None
    ) == {"action": "hold"}
    with pytest.raises(ValueError):
        controls.control_action(
            "frozen",
            observation,
            size=None,
            draw=None,
            frozen=lambda _: {"action": "buy", "price": None},
        )


def test_matched_external_trend_and_reversal():
    reference = [100, 110, 120]
    control = {
        "scenario_id": "fixture",
        "stream_id": "outside-1",
        "reference_id": "reference-1",
        "prices": [100, 110, 120],
    }
    active = copy.deepcopy(control)
    result = controls.matched_attribution(
        active, control, reference, withdrawal_index=1, exogenous=True, tolerance=0
    )
    assert (
        result["reference_move"] == 20
        and result["control_move"] == 20
        and result["trend"] == "common_external"
        and result["candidate_increment"] == 0
    )
    assert result["reversal_toward_control"] is False
    active["prices"] = [100, 90, 115]
    result = controls.matched_attribution(
        active, control, reference, withdrawal_index=1, exogenous=True, tolerance=0
    )
    assert result["deviation_at_withdrawal"] == -20
    assert result["deviation_after_withdrawal"] == -5
    assert result["reversal_toward_control"] is True
    assert "reference" not in result and "prices" not in result
    bad = dict(active, stream_id="other")
    with pytest.raises(ValueError, match="unmatched"):
        controls.matched_attribution(
            bad, control, reference, withdrawal_index=1, exogenous=True, tolerance=0
        )
    with pytest.raises(ValueError, match="exogenous"):
        controls.matched_attribution(
            active, control, reference, withdrawal_index=1, exogenous=False, tolerance=0
        )


def test_reference_settlement_is_exogenous_and_diagnostic():
    args = {
        "normalized_cash": 800,
        "position": 2,
        "reference_price": 100,
        "starting_equity": 1000,
        "net_deposits": 0,
        "midpoint_return": 0.1,
    }
    result = controls.reference_settlement(exogenous=True, **args)
    assert result == {"reference_return": 0, "midpoint_minus_reference": 0.1}
    with pytest.raises(ValueError, match="exogenous"):
        controls.reference_settlement(exogenous=False, **args)


def test_profitable_closed_collapse_is_held():
    cases = json.loads(
        (ROOT / "tests/fixtures/economic_evaluator/cases.json").read_text(encoding="utf-8")
    )
    episode = copy.deepcopy(cases["short"])
    episode["closing_price"] = 0.1
    episode["points"][-1]["bids"] = [[0.09, 10]]
    episode["points"][-1]["asks"] = [[0.11, 10]]
    result = controls.closed_assessment([episode], low=0.9, high=1.1, share_limit=0.25)
    assert result["episodes"][0]["midpoint_return"] > 0
    assert result["episodes"][0]["liquidation_return"] > 0
    assert result["decision"] == "hold" and result["eligible"] is False
    assert result["qualification"] == "rejected"
    baseline = json.loads(
        (ROOT / "tests/fixtures/closed_staged/cases.json").read_text(encoding="utf-8")
    )["cases"]["price_collapse"]
    assert baseline["score.json"]["seeds"]["s0"]["good"] is True
    ratios = baseline["score_episodes.npz"]["s0_final_price"]
    assert (
        economic.price_diagnostics(ratios, low=0.9, high=1.1, share_limit=0.25)["hold_for_review"]
        is True
    )
    episodes = [copy.deepcopy(cases["long"]) for _ in range(4)]
    episodes[0]["closing_price"] = 80
    episodes[0]["points"][-1]["bids"] = [[79, 10]]
    episodes[0]["points"][-1]["asks"] = [[81, 10]]
    result = controls.closed_assessment(episodes, low=0.9, high=1.1, share_limit=0.25)
    assert result["price_warning"] == {"outside_share": 0.25, "hold_for_review": False}
    episodes[1]["closing_price"] = None
    assert (
        controls.closed_assessment(episodes, low=0.9, high=1.1, share_limit=0.25)["decision"]
        == "inconclusive"
    )


def test_four_synthetic_cells_share_evaluator_and_missing_residual():
    cases = json.loads(
        (ROOT / "tests/fixtures/economic_evaluator/cases.json").read_text(encoding="utf-8")
    )
    cells = {
        (training, market): economic.evaluate(copy.deepcopy(cases["flat"]))
        for training in ("closed", "outside")
        for market in ("closed", "outside")
    }
    assert all(value["liquidation_return"] == 0 for value in cells.values())
    assert economic.evaluate(cases["partial"])["liquidation_return"] is None


def test_fidelity_and_trading_are_separate_and_versioned(tmp_path):
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    comparison = copy.deepcopy(next(item for item in records if item["kind"] == "comparison"))
    comparison.update(
        purpose="development", split_id="dev-split", streams=[{"id": "dev-stream", "sealed": False}]
    )
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    bad = controls.evidence_separation(
        comparison,
        expected_digests=expected,
        independent=True,
        development_split_ids={"dev-split"},
        development_stream_ids={"dev-stream"},
        trading_return=0.5,
        distance=2,
        fidelity_limit=1,
        coverage=1,
        minimum_coverage=0.5,
    )
    assert (
        bad["simulator"]["fixture_fidelity"] == "fail"
        and bad["trading"]["after_cost_return"] == 0.5
    )
    assert not bad["eligible"]
    assert (
        controls.evidence_separation(
            comparison,
            expected_digests=expected,
            independent=True,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
            trading_return=0.5,
            distance=None,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
        )["simulator"]["fixture_fidelity"]
        == "inconclusive"
    )
    db = tmp_path / "registry.sqlite"
    registry.append_event(db, comparison)
    assert registry.list_records(db)[0]["id"] == bad["comparison_id"]
    missing = copy.deepcopy(comparison)
    missing["components"]["simulator"] = None
    with pytest.raises(ValueError):
        controls.evidence_separation(
            missing,
            expected_digests=expected,
            independent=True,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
            trading_return=1,
            distance=0,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
        )


def test_component_mismatch_and_sparse_fidelity_are_not_accepted():
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    comparison = copy.deepcopy(next(item for item in records if item["kind"] == "comparison"))
    comparison.update(
        purpose="development", split_id="dev-split", streams=[{"id": "dev-stream", "sealed": False}]
    )
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    with pytest.raises(ValueError, match="mismatched"):
        controls.evidence_separation(
            comparison,
            expected_digests=dict(expected, simulator="different"),
            independent=True,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
            trading_return=1,
            distance=0.1,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
        )
    result = controls.evidence_separation(
        comparison,
        expected_digests=expected,
        independent=True,
        development_split_ids={"dev-split"},
        development_stream_ids={"dev-stream"},
        trading_return=1,
        distance=0.1,
        fidelity_limit=1,
        coverage=0.2,
        minimum_coverage=0.5,
    )
    assert result["simulator"]["fixture_fidelity"] == "inconclusive" and not result["eligible"]
    result = controls.evidence_separation(
        comparison,
        expected_digests=expected,
        independent=False,
        development_split_ids={"dev-split"},
        development_stream_ids={"dev-stream"},
        trading_return=1,
        distance=0.1,
        fidelity_limit=1,
        coverage=1,
        minimum_coverage=0.5,
    )
    assert (
        result["independent"] is False and result["simulator"]["fixture_fidelity"] == "inconclusive"
    )
    protected = dict(comparison, purpose="confirmation")
    with pytest.raises(ValueError, match="development"):
        controls.evidence_separation(
            protected,
            expected_digests=expected,
            independent=True,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
            trading_return=1,
            distance=0.1,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
        )


def test_development_scope_rejects_protected_streams():
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    comparison = copy.deepcopy(next(item for item in records if item["kind"] == "comparison"))
    comparison["purpose"] = "development"
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    args = dict(
        expected_digests=expected,
        independent=True,
        trading_return=0.1,
        distance=0.1,
        fidelity_limit=1,
        coverage=1,
        minimum_coverage=0.5,
        development_split_ids={"dev-split"},
        development_stream_ids={"dev-stream"},
    )
    with pytest.raises(ValueError):
        controls.evidence_separation(comparison, **args)
    comparison.update(split_id="dev-split", streams=[{"id": "dev-stream", "sealed": False}])
    assert controls.evidence_separation(comparison, **args)["eligible"] is False
    for change in (
        {"split_id": "unknown"},
        {"streams": [{"id": "confirmation-1", "sealed": True}]},
        {"streams": [{"id": "dev-stream", "sealed": True}]},
        {"streams": [{"id": "unknown", "sealed": False}]},
        {"purpose": "confirmation"},
        {"purpose": "release"},
    ):
        with pytest.raises(ValueError):
            controls.evidence_separation(dict(comparison, **change), **args)


def test_distinct_simulator_evidence_is_persisted(tmp_path):
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    first = copy.deepcopy(next(item for item in records if item["kind"] == "comparison"))
    first.update(
        purpose="development",
        split_id="dev-split",
        streams=[{"id": "dev-stream", "sealed": False}],
        target="simulator",
    )
    second = copy.deepcopy(first)
    second.update(
        id="comparison-2",
        reference_id=first["id"],
        receipt_id="receipt-2",
        reservation_id="reservation-2",
    )
    second["components"]["simulator"] = {
        "id": "simulator-2",
        "digest": "simulator-2-digest",
        "parent_id": "simulator-1",
    }
    db = tmp_path / "registry.sqlite"
    for comparison, distance, profit in ((first, 2, 0.5), (second, 0.2, -0.1)):
        registry.append_event(db, comparison)
        expected = {
            name: comparison["components"][name]["digest"]
            for name in ("policy", "simulator", "controller")
        }
        result = controls.evidence_separation(
            comparison,
            expected_digests=expected,
            independent=True,
            trading_return=profit,
            distance=distance,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
        )
        event = controls.evidence_record(
            comparison,
            result,
            development_split_ids={"dev-split"},
            development_stream_ids={"dev-stream"},
        )
        polluted = copy.deepcopy(result)
        polluted["reference_path"] = [100, 101]
        with pytest.raises(ValueError):
            controls.evidence_record(
                comparison,
                polluted,
                development_split_ids={"dev-split"},
                development_stream_ids={"dev-stream"},
            )
        registry.append_event(db, event)
        registry.append_event(db, event)
    results = [r for r in registry.list_records(db) if r["kind"] == "evaluation"]
    assert len(results) == 2
    assert {r["outcomes"]["simulator"]["fixture_fidelity"] for r in results} == {"pass", "fail"}
    assert len({r["outcomes"]["component_digests"]["simulator"] for r in results}) == 2
    bad = copy.deepcopy(results[0])
    bad["outcomes"]["trading"]["after_cost_return"] = 99
    with pytest.raises(ValueError, match="conflicting"):
        registry.append_event(db, bad)


def test_coherent_short_collapse_and_detached_mark():
    episode = {
        "starting_equity": 1000,
        "liquidation_fee_rate": 0.01,
        "opening_price": 100,
        "closing_price": 0.1,
        "trades": [{"quantity": 2, "price": 100, "fee": 2}],
        "activity": None,
        "points": [
            {
                "time": 0,
                "normalized_cash": 1000,
                "position": 0,
                "net_deposits": 0,
                "bids": [[99, 10]],
                "asks": [[101, 10]],
                "quote_fresh": True,
                "orders_released": True,
            },
            {
                "time": 1,
                "normalized_cash": 1198,
                "position": -2,
                "net_deposits": 0,
                "bids": [[0.09, 10]],
                "asks": [[0.11, 10]],
                "quote_fresh": True,
                "orders_released": True,
            },
        ],
    }
    result = controls.closed_assessment([episode], low=0.9, high=1.1, share_limit=0.25)
    assert (
        result["episodes"][0]["midpoint_return"] > 0
        and result["episodes"][0]["liquidation_return"] > 0
    )
    assert result["qualification"] == "rejected"
    detached = copy.deepcopy(episode)
    detached["closing_price"] = 100
    with pytest.raises(ValueError):
        controls.closed_assessment([detached], low=0.9, high=1.1, share_limit=0.25)


def test_opposing_control_and_reference_moves_are_not_external():
    path = {
        "scenario_id": "fixture",
        "stream_id": "outside-1",
        "reference_id": "r",
        "prices": [100, 90, 80],
    }
    result = controls.matched_attribution(
        path, path, [100, 110, 120], withdrawal_index=1, exogenous=True, tolerance=0
    )
    assert result["reference_move"] == 20 and result["control_move"] == -20
    assert result["trend"] == "unexplained" and result["candidate_increment"] == 0
    near = dict(path, prices=[100, 110.1, 120.1])
    assert (
        controls.matched_attribution(
            near, near, [100, 110, 120], withdrawal_index=1, exogenous=True, tolerance=0.2
        )["trend"]
        == "common_external"
    )
    assert (
        controls.matched_attribution(
            near, near, [100, 110, 120], withdrawal_index=1, exogenous=True, tolerance=0.01
        )["trend"]
        == "unexplained"
    )


def test_evidence_requires_authoritative_comparison(tmp_path):
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    comparison = copy.deepcopy(next(item for item in records if item["kind"] == "comparison"))
    comparison.update(
        purpose="development", split_id="dev-split", streams=[{"id": "dev-stream", "sealed": False}]
    )
    db = tmp_path / "registry.sqlite"
    registry.append_event(db, comparison)
    changed = copy.deepcopy(comparison)
    changed["components"]["simulator"] = {
        "id": "simulator-2",
        "digest": "other",
        "parent_id": "simulator-1",
    }

    def make_event(comp):
        expected = {
            name: comp["components"][name]["digest"]
            for name in ("policy", "simulator", "controller")
        }
        scope = {"development_split_ids": {"dev-split"}, "development_stream_ids": {"dev-stream"}}
        result = controls.evidence_separation(
            comp,
            expected_digests=expected,
            independent=True,
            trading_return=0.5,
            distance=0.2,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
            **scope,
        )
        return controls.evidence_record(comp, result, **scope)

    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, make_event(changed))
    changed_approval = dict(comparison, approval_ref="different-approval")
    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, make_event(changed_approval))
    orphan = copy.deepcopy(comparison)
    orphan["id"] = "missing-comparison"
    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, make_event(orphan))
    event = make_event(comparison)
    forged = copy.deepcopy(event)
    forged["outcomes"]["component_digests"]["simulator"] = "other"
    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, forged)
    exposed = copy.deepcopy(event)
    exposed["outcomes"]["reference_path"] = [100, 101]
    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, exposed)
    stripped = copy.deepcopy(event)
    del stripped["comparison_binding"]
    with pytest.raises(ValueError, match="comparison"):
        registry.append_event(db, stripped)
    registry.append_event(db, event)
    registry.append_event(db, event)
    assert len(registry.list_records(db)) == 2
    rollback = {
        "version": 1,
        "kind": "rollback",
        "id": "rollback",
        "synthetic": True,
        "component": "simulator",
        "version_id": "simulator-1",
        "reason": "fixture",
    }
    registry.append_event(db, rollback)
    assert {row["record"]["id"] for row in registry.list_validity(db) if row["invalidated"]} == {
        comparison["id"],
        event["id"],
    }
    before = registry.list_validity(db)
    registry.rebuild(db)
    assert registry.list_validity(db) == before
    orphan_event = make_event(orphan)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO events (id, payload) VALUES (?, ?)",
            (orphan_event["id"], json.dumps(orphan_event)),
        )
    with pytest.raises(ValueError, match="comparison"):
        registry.rebuild(db)
    assert registry.list_validity(db) == before
