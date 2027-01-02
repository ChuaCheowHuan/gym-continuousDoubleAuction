"""Synthetic, offline controls and market-attribution fixtures for #621."""

import copy
import json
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
        active, control, reference, withdrawal_index=1, exogenous=True
    )
    assert result["external_move"] == 20 and result["candidate_increment"] == 0
    assert result["reversal_toward_control"] is False
    active["prices"] = [100, 90, 115]
    result = controls.matched_attribution(
        active, control, reference, withdrawal_index=1, exogenous=True
    )
    assert result["deviation_at_withdrawal"] == -20
    assert result["deviation_after_withdrawal"] == -5
    assert result["reversal_toward_control"] is True
    assert "reference" not in result and "prices" not in result
    bad = dict(active, stream_id="other")
    with pytest.raises(ValueError, match="unmatched"):
        controls.matched_attribution(bad, control, reference, withdrawal_index=1, exogenous=True)
    with pytest.raises(ValueError, match="exogenous"):
        controls.matched_attribution(
            active, control, reference, withdrawal_index=1, exogenous=False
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
    episode = copy.deepcopy(cases["long"])
    episode["closing_price"] = 0.1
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
    comparison["purpose"] = "development"
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    bad = controls.evidence_separation(
        comparison,
        expected_digests=expected,
        independent=True,
        trading_return=0.5,
        distance=2,
        fidelity_limit=1,
        coverage=1,
        minimum_coverage=0.5,
    )
    better = controls.evidence_separation(
        comparison,
        expected_digests=expected,
        independent=True,
        trading_return=-0.1,
        distance=0.2,
        fidelity_limit=1,
        coverage=1,
        minimum_coverage=0.5,
    )
    assert (
        bad["simulator"]["fixture_fidelity"] == "fail"
        and bad["trading"]["after_cost_return"] == 0.5
    )
    assert (
        better["simulator"]["fixture_fidelity"] == "pass"
        and better["trading"]["qualification"] == "inconclusive"
    )
    assert not bad["eligible"] and not better["eligible"]
    assert (
        controls.evidence_separation(
            comparison,
            expected_digests=expected,
            independent=True,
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
    comparison["purpose"] = "development"
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    with pytest.raises(ValueError, match="mismatched"):
        controls.evidence_separation(
            comparison,
            expected_digests=dict(expected, simulator="different"),
            independent=True,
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
            trading_return=1,
            distance=0.1,
            fidelity_limit=1,
            coverage=1,
            minimum_coverage=0.5,
        )
