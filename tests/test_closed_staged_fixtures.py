"""Offline compatibility checks for the historical one-learner artefact fixtures (#620)."""

import builtins
import importlib.util
import json
import socket
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiments" / "20261231-closed-staged"
FIXTURE = ROOT / "tests" / "fixtures" / "closed_staged" / "cases.json"


@pytest.fixture
def artefacts(monkeypatch):
    """Block side effects even if the historical runner grows eager imports."""
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        assert not name.startswith(("jax", "gym_continuousDoubleAuction_jax"))
        return original_import(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("Fixture checks must not start a process or access the network")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    spec = importlib.util.spec_from_file_location("historical_runner", EXPERIMENT / "run.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return json.loads(FIXTURE.read_text(encoding="utf-8-sig")), runner


def test_baseline_verdict(artefacts):
    data, runner = artefacts
    config = runner.read_json(EXPERIMENT / "config.json")
    for case in data["verdict_cases"]:
        assert case["synthetic"]
        seeds = {f"s{i}": {"good": good} for i, good in enumerate(case["good"])}
        assert runner.verdict(seeds, config["score"]) == case["verdict"]


def test_lifecycle_records(artefacts):
    data, _ = artefacts
    assert data["synthetic"]
    cases = data["cases"]
    for name, case in cases.items():
        assert case["synthetic"], name
        records = case.get("score.json", {}).get("seeds", {})
        if "s0" in records:
            score = records["s0"]
            if "checks" in score:
                assert score["good"] == all(c["low"] > 0 for c in score["checks"].values())
            assert score["good"] == case["expected"]["historical_good"]
    complete = cases["complete"]
    assert complete["manifest.json"]["runs"]["s0"]["attempts"][-1]["exit"] == 0
    assert complete["s0/checkpoints/iter_00256/jax_checkpoint.json"]["iteration"] == 256
    assert complete["s0/early_check.json"]["ok"]
    stopped = cases["stopped"]
    assert stopped["manifest.json"]["runs"]["s0"]["attempts"][-1]["exit"] == 3
    assert stopped["s0/checkpoints/iter_00025/jax_checkpoint.json"]["iteration"] == 25
    assert not stopped["s0/early_check.json"]["ok"]
    failed = cases["twice_failed"]
    assert [a["exit"] for a in failed["manifest.json"]["runs"]["s0"]["attempts"]] == [1, 1]
    interrupted = cases["interrupted"]
    assert "exit" not in interrupted["manifest.json"]["runs"]["s0"]["attempts"][-1]
    saves = [name for name in interrupted if name.endswith("/jax_checkpoint.json")]
    assert [name for name in saves if ".tmp/" not in name] == [
        "s0/checkpoints/iter_00025/jax_checkpoint.json"
    ]
    for name in ("twice_failed", "interrupted", "missing_champion"):
        assert "score.json" not in cases[name]
        assert cases[name]["expected"]["historical_good"] is None
    assert cases["scored_loss"]["score.json"]["seeds"]["s0"]["good"] is False
    assert cases["invalid_nav"]["s0/progress.jsonl"][0]["nav_conservation_error"] > 0
    assert "NavConservationError" in cases["invalid_nav"]["s0/stop.json"]["reason"]


def test_first_champion_projection(artefacts):
    """#667: match the writer's integer count, first ID and archived champion."""
    data, _ = artefacts
    cases = data["cases"]
    for name in ("complete", "missing_champion"):
        case = cases[name]
        promotion = next(row["league"] for row in case["s0/progress.jsonl"] if row["league"])
        assert type(promotion["promoted"]) is int, name
        assert promotion["promoted"] == 1, name
        assert promotion["champions"] == ["champion_1"], name
        slots = case["s0/checkpoints/iter_00256/league_state.json"]["champion_slots"]
        assert slots == [*promotion["champions"], None], name
        archive = f's0/champions/{promotion["champions"][0]}/state.json'
        archives = {path for path in case if path.startswith("s0/champions/")}
        assert archives == ({archive} if name == "complete" else set()), name


def test_promotion_exclusion_reasons(artefacts):
    """#668: synthetic provenance and smoke identity are independent reasons."""
    data, runner = artefacts
    baseline_id = runner.read_json(EXPERIMENT / "config.json")["id"]
    smoke_id = runner.read_json(EXPERIMENT / "smoke.json")["id"]
    assert baseline_id != smoke_id
    cases = data["cases"]
    for name, case in cases.items():
        manifest_id = case.get("manifest.json", {}).get("config", {}).get("id")
        reasons = set()
        if case["synthetic"]:
            reasons.add("synthetic")
        if manifest_id == smoke_id:
            reasons.add("smoke")
        expected = {"synthetic", "smoke"} if name == "smoke" else {"synthetic"}
        assert reasons == expected, name
        assert case["expected"]["promotion_eligible"] == (not reasons), name
    assert cases["complete"]["manifest.json"]["config"]["id"] == baseline_id
    assert cases["smoke"]["smoke"]


def test_activity_policy_pair(artefacts):
    data, runner = artefacts
    pair = data["activity_pair"]
    early = runner.read_json(EXPERIMENT / "config.json")["early_check"]
    assert pair["synthetic"] and pair["iteration"] == early["iteration"]
    orders = pair["new_sales"] + pair["new_buys"]
    historical_share = pair["new_sales"] / max(orders, 1)
    warning = (
        not orders
        or not early["min_sell_share"] <= historical_share <= early["max_sell_share"]
        or pair["trades_a_step"] < early["min_trades"]
    )
    historical_stop = (
        not early["min_sell_share"] <= historical_share <= early["max_sell_share"]
        or pair["trades_a_step"] < early["min_trades"]
    )
    assert pair["historical"] == {"sell_share": historical_share, "stop": historical_stop}
    assert pair["general_study"] == {"sell_share": None, "warning": warning, "stop": False}


def test_price_collapse_diagnostic(artefacts):
    data, runner = artefacts
    case = data["cases"]["price_collapse"]
    price = case["score_episodes.npz"]["s0_final_price"]
    score = case["score.json"]["seeds"]["s0"]
    config = runner.read_json(EXPERIMENT / "config.json")["score"]
    outside = sum(not config["price_low"] <= p <= config["price_high"] for p in price) / len(price)
    assert score["share_of_prices_outside"] == outside
    assert score["may_be_price_pushing"] == (outside > config["price_share"])
    assert score["gain_may_be_on_paper_only"] == (score["good"] and not score["good_at_book"])
    assert score["good"]
