"""Deterministic synthetic tests of the independent economic evaluator."""

import copy
import json
from pathlib import Path

import pytest

from evaluation import economic
from research import registry, schema

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cases():
    path = ROOT / "tests/fixtures/economic_evaluator/cases.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_net_return_and_liquidation_do_not_double_charge(cases):
    result = economic.evaluate(cases["long"])
    changed_reward = copy.deepcopy(cases["long"])
    changed_reward["training_reward"] = 999999
    assert economic.evaluate(changed_reward) == result
    assert result["midpoint_equity"] == 1118
    assert result["midpoint_return"] == pytest.approx(0.018)
    assert result["liquidation_equity"] == pytest.approx(1112.83)
    assert result["liquidation_return"] == pytest.approx(0.01283)
    assert result["residual_inventory"] == 0
    assert result["trading_fees"] == 2
    assert result["liquidation_fees"] == pytest.approx(2.17)
    assert result["total_fees"] == pytest.approx(4.17)
    assert result["turnover_notional"] == 200
    assert result["spread"] == 2
    assert result["peak_exposure"] == 220
    assert result["max_drawdown"] == 0
    assert result["activity"] == {"new_orders": 2, "cancels": 1, "fills": 1, "steps": 2}
    assert result["final_over_opening"] == pytest.approx(1.1)


def test_flat_short_and_partial_liquidation(cases):
    flat = economic.evaluate(cases["flat"])
    assert flat["midpoint_return"] == flat["liquidation_return"] == 0
    assert flat["turnover_notional"] == flat["total_fees"] == 0
    assert flat["spread"] is None and flat["peak_exposure"] == 0
    fee_only = copy.deepcopy(cases["flat"])
    fee_only["points"][0]["normalized_cash"] = 998
    fee_only["trades"] = [{"quantity": 0, "price": 100, "fee": 2}]
    assert economic.evaluate(fee_only)["liquidation_return"] == pytest.approx(-0.002)
    partial = economic.evaluate(cases["partial"])
    assert partial["residual_inventory"] == 1
    assert partial["liquidation_equity"] is None and partial["liquidation_return"] is None
    short = economic.evaluate(cases["short"])
    assert short["liquidation_equity"] == pytest.approx(1013.17)
    assert short["residual_inventory"] == 0


def test_missing_and_stale_inputs_are_unknown(cases):
    stale = economic.evaluate(cases["stale"])
    for key in (
        "midpoint_equity",
        "liquidation_equity",
        "residual_inventory",
        "spread",
        "peak_exposure",
        "max_drawdown",
    ):
        assert stale[key] is None
    incomplete = copy.deepcopy(cases["long"])
    incomplete["points"][0]["normalized_cash"] = None
    incomplete["trades"][0]["fee"] = None
    incomplete["activity"] = None
    incomplete["closing_price"] = None
    result = economic.evaluate(incomplete)
    assert result["max_drawdown"] is None and result["total_fees"] is None
    assert result["activity"] is None and result["final_over_opening"] is None
    assert result["midpoint_return"] == pytest.approx(0.018)


def test_drawdown_and_flows(cases):
    episode = copy.deepcopy(cases["flat"])
    episode["points"] = [
        dict(episode["points"][0], time=0),
        dict(episode["points"][0], time=1, normalized_cash=900),
    ]
    assert economic.evaluate(episode)["max_drawdown"] == pytest.approx(0.1)
    episode["points"][1].update(normalized_cash=1100, net_deposits=100)
    result = economic.evaluate(episode)
    assert result["max_drawdown"] == 0 and result["midpoint_return"] == 0


def test_reject_invalid_numbers_and_book(cases):
    for mutation in (
        lambda x: x.update(starting_equity=0),
        lambda x: x.update(liquidation_fee_rate=float("nan")),
        lambda x: x["points"][1].update(time=0),
        lambda x: x["points"][1].update(bids=[[112, 1]]),
        lambda x: x["points"][1].update(bids=[[108, 1], [109, 1]]),
    ):
        case = copy.deepcopy(cases["long"])
        mutation(case)
        with pytest.raises(ValueError):
            economic.evaluate(case)


def test_schema_registry_and_three_separate_summaries(tmp_path, cases):
    records = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    metadata = next(r for r in records if r["kind"] == "evaluation")
    metrics = economic.evaluate(cases["long"])
    record = economic.evaluation_record(metadata, metrics)
    assert schema.decode(schema.encode(record)) == record
    db = tmp_path / "registry.sqlite"
    registry.append_event(db, record)
    assert registry.list_records(db) == [record]


def test_price_displacement_warning_and_missing_values():
    limits = {"low": 0.9, "high": 1.1, "share_limit": 0.25}
    assert economic.price_diagnostics([0.9, 1.1, 1, 0.8], **limits) == {
        "outside_share": 0.25,
        "hold_for_review": False,
    }
    assert economic.price_diagnostics([0.8, 1.2, 1, 1], **limits) == {
        "outside_share": 0.5,
        "hold_for_review": True,
    }
    assert economic.price_diagnostics([1, None], **limits) == {
        "outside_share": None,
        "hold_for_review": None,
    }


def test_drawdown_includes_starting_capital(cases):
    episode = copy.deepcopy(cases["flat"])
    episode["points"][0]["normalized_cash"] = 900
    assert economic.evaluate(episode)["max_drawdown"] == pytest.approx(0.1)


def test_independent_development_aggregation_counts_failures(cases):
    scope = {
        "purpose": "development",
        "split_id": "dev-1",
        "source_id": "fixture",
        "policy_digest": "p",
        "simulator_digest": "s",
        "controller_digest": "c",
        "benchmark_version": "b",
        "evaluator_digest": "e",
        "metric_version": "m",
        "units": {"return": "fraction"},
    }
    trade = {**scope, **economic.evaluate(cases["long"])}
    summary = economic.summarize_development(
        trading=[trade],
        simulator=[{**scope, "distance": 0.2, "uncertainty": 0.1, "coverage": 0.8}],
        research=[
            {**scope, "outcome": "failed", "cost": 2},
            {**scope, "outcome": "complete", "cost": 3},
        ],
        development_split_ids={"dev-1"},
    )
    assert summary["trading"]["mean_after_cost_return"] == pytest.approx(0.01283)
    assert summary["trading"]["fill_attribution"] == [None]
    assert summary["simulator"]["mean_distance"] == 0.2
    assert summary["research"]["outcomes"] == ["failed", "complete"]
    assert summary["research"]["total_cost"] == 5
    summary = economic.summarize_development(
        trading=[trade, {**scope, "liquidation_return": None}],
        simulator=[],
        research=[{**scope, "cost": None}],
        development_split_ids={"dev-1"},
    )
    assert summary["trading"]["mean_after_cost_return"] is None
    assert summary["simulator"]["mean_coverage"] is None
    assert summary["research"]["total_cost"] is None


def test_drawdown_total_loss_negative_equity_and_recovery(cases):
    episode = copy.deepcopy(cases["flat"])
    point = episode["points"][0]
    episode["points"] = [
        dict(point, time=0, normalized_cash=1000),
        dict(point, time=1, normalized_cash=0),
    ]
    assert economic.evaluate(episode)["max_drawdown"] == 1
    episode["points"][1]["normalized_cash"] = -100
    assert economic.evaluate(episode)["max_drawdown"] == pytest.approx(1.1)
    episode["points"].append(dict(point, time=2, normalized_cash=1100))
    assert economic.evaluate(episode)["midpoint_return"] == pytest.approx(0.1)
    assert economic.evaluate(episode)["max_drawdown"] == pytest.approx(1.1)
    episode["points"][1]["normalized_cash"] = None
    assert economic.evaluate(episode)["max_drawdown"] is None


def test_ledger_cash_hold_short_and_borrowed_equivalence(cases):
    episode = copy.deepcopy(cases["flat"])
    base = episode["points"][0]
    examples = [
        ({"cash": 800, "cash_on_hold": 200, "position": 0, "cost_basis": 0, "borrowed": 0}, 1000),
        ({"cash": 800, "cash_on_hold": 0, "position": 2, "cost_basis": 200, "borrowed": 0}, 1000),
        ({"cash": 800, "cash_on_hold": 0, "position": -2, "cost_basis": 200, "borrowed": 0}, 1000),
        ({"cash": 900, "cash_on_hold": 0, "position": 2, "cost_basis": 200, "borrowed": 100}, 1000),
        (
            {"cash": 900, "cash_on_hold": 0, "position": -2, "cost_basis": 200, "borrowed": 100},
            1000,
        ),
    ]
    for ledger, expected in examples:
        original = copy.deepcopy(ledger)
        normalized = economic.normalize_ledger_point(
            {**base, **ledger, "bids": [[99, 4]], "asks": [[101, 4]]}, orders_released=True
        )
        episode["points"] = [normalized]
        assert economic.evaluate(episode)["midpoint_equity"] == expected
        assert ledger == original
    missing = dict(examples[-1][0], borrowed=None)
    episode["points"] = [
        economic.normalize_ledger_point({**base, **missing}, orders_released=False)
    ]
    assert economic.evaluate(episode)["midpoint_equity"] is None
    assert economic.evaluate(episode)["liquidation_return"] is None
    ledger = {"cash": 800, "cash_on_hold": 200, "position": 0, "cost_basis": 0, "borrowed": 0}
    episode["points"] = [economic.normalize_ledger_point({**base, **ledger}, orders_released=False)]
    assert economic.evaluate(episode)["midpoint_equity"] == 1000
    assert economic.evaluate(episode)["liquidation_equity"] is None
    episode["points"] = [dict(base, cash=1000, normalized_cash=None)]
    assert economic.evaluate(episode)["midpoint_equity"] is None


def test_development_summary_rejects_protected_and_mixed_scope(cases):
    scope = {
        "purpose": "development",
        "split_id": "dev-1",
        "source_id": "fixture",
        "policy_digest": "p",
        "simulator_digest": "s",
        "controller_digest": "c",
        "benchmark_version": "b",
        "evaluator_digest": "e",
        "metric_version": "m",
        "units": {"return": "fraction"},
    }
    trading = {
        **scope,
        **economic.evaluate(cases["long"]),
        "fill_attribution": {"spread_capture": 2},
    }
    result = economic.summarize_development(
        trading=[trading], simulator=[], research=[], development_split_ids={"dev-1"}
    )
    assert result["trading"]["fill_attribution"] == [{"spread_capture": 2}]
    for change in (
        {"purpose": "confirmation"},
        {"split_id": "sealed"},
        {"policy_digest": None},
        {"fill_attribution": {"hidden_path": [100, 101]}},
    ):
        with pytest.raises(ValueError):
            economic.summarize_development(
                trading=[dict(trading, **change)],
                simulator=[],
                research=[],
                development_split_ids={"dev-1"},
            )
    with pytest.raises(ValueError):
        economic.summarize_development(
            trading=[trading, dict(trading, simulator_digest="other")],
            simulator=[],
            research=[],
            development_split_ids={"dev-1"},
        )
    for key, value in (
        ("units", {"return": "currency"}),
        ("source_id", None),
        ("benchmark_version", "other"),
        ("evaluator_digest", "other"),
        ("metric_version", "other"),
        ("controller_digest", "other"),
    ):
        with pytest.raises(ValueError):
            economic.summarize_development(
                trading=[trading, dict(trading, **{key: value})],
                simulator=[],
                research=[],
                development_split_ids={"dev-1"},
            )
    for group in ("simulator", "research"):
        inputs = {"trading": [], "simulator": [], "research": []}
        inputs[group] = [dict(scope, purpose="release")]
        with pytest.raises(ValueError):
            economic.summarize_development(**inputs, development_split_ids={"dev-1"})
    with pytest.raises(ValueError):
        economic.summarize_development(
            trading=[],
            simulator=[],
            research=[dict(scope, outcome="hidden outcome")],
            development_split_ids={"dev-1"},
        )
