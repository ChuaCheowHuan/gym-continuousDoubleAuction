"""The L0 results report (`cda_rsi/l0/report.py`): seed records from `sanity_gate curve` rows,
the seed plan applied unchanged, the reference and control comparisons, and the refusals."""

import json

import pytest

from cda_rsi import seedplan
from cda_rsi.l0 import __main__ as cli
from cda_rsi.l0 import report

DIGEST = "25f2d3f7" + "0" * 56
BASE = {"passive": 0.0, "random": -0.0004}


def _row(it, module, edge, passed=False, digest=DIGEST, harm=0.0):
    return {
        "iteration": it,
        "env_steps": it * 2048,
        "module": module,
        "score": edge - 0.001,
        "score_sem": 0.0001,
        "edge_score": edge,
        "passed": passed,
        "no_harm": {"diff": harm},
        "baseline_edge_scores": dict(BASE),
        "digest": digest,
    }


def _curve(tmp_path, arm, seeds, digest=DIGEST):
    """seeds: {seed name: [(iteration, edge p0, edge p1, passed p0)]}"""
    out = tmp_path / arm / "curve"
    for seed, pts in seeds.items():
        d = out / seed
        d.mkdir(parents=True)
        with open(d / "curve.jsonl", "w") as fh:
            for it, e0, e1, ok in pts:
                fh.write(json.dumps(_row(it, "policy_0", e0, ok, digest)) + "\n")
                fh.write(json.dumps(_row(it, "policy_1", e1, False, digest)) + "\n")
    return str(out)


def _predictor(tmp_path, edge=0.00135, digest=DIGEST):
    p = tmp_path / "calibration.json"
    p.write_text(
        json.dumps(
            {
                "rule": {"name": "predictor", "params": {"contracts": 5, "model": {"w": [1]}}},
                "rule_result": {"edge_score": edge, "digest": digest},
                "digest": digest,
            }
        )
    )
    return str(p)


def test_seed_score_is_the_final_iteration_mean_and_any_checkpoint_passing_counts():
    rows = [
        _row(441, "policy_0", 0.003, passed=True),
        _row(441, "policy_1", 0.001),
        _row(489, "policy_0", 0.002),
        _row(489, "policy_1", -0.001),
    ]
    rec = report.seed_record("seed0", rows)
    assert rec["iteration"] == 489
    assert rec["score"] == pytest.approx(0.0005)
    assert rec["gate_passed"] and rec["passed_at"] == ["441/policy_0"]
    assert report.seed_record("seed0", rows, iteration=441)["score"] == pytest.approx(0.002)
    with pytest.raises(ValueError, match="no row at iteration 100"):
        report.seed_record("seed0", rows, iteration=100)


def test_seeds_are_read_in_numeric_order_and_the_seed_plan_is_applied_unchanged(tmp_path):
    seeds = {f"seed{i}": [(489, 0.002 + i * 1e-4, 0.001, i < 2)] for i in (10, 2, 0, 1, 3)}
    path = _curve(tmp_path, "D1", seeds)
    assert list(report.load_curve(path)) == ["seed0", "seed1", "seed2", "seed3", "seed10"]
    rep = report.build({"D1": path})
    arm = rep["arms"][0]
    recs = [{k: r[k] for k in ("seed", "score", "gate_passed")} for r in arm["records"]]
    assert arm["seedplan"] == seedplan.decide(recs)
    assert arm["seedplan"]["looks"][0]["seeds"] == 3
    assert rep["baselines"] == BASE and rep["digest"] == DIGEST


def test_look_one_fails_when_no_seed_passed_the_gate(tmp_path):
    path = _curve(tmp_path, "D0", {f"seed{i}": [(489, 0.001, 0.001, False)] for i in range(3)})
    plan = report.build({"D0": path})["arms"][0]["seedplan"]
    assert plan["decision"] == "fail" and plan["seeds_used"] == 3


def test_three_good_seeds_say_add_seeds_never_pass(tmp_path):
    path = _curve(
        tmp_path, "D1", {f"seed{i}": [(489, 0.002 + i * 1e-4, 0.002, True)] for i in range(3)}
    )
    rep = report.build({"D1": path})
    plan = rep["arms"][0]["seedplan"]
    assert plan["decision"] == "incomplete" and plan["seeds_needed"] == 5
    assert plan["looks"][0]["decision"] == "more"
    assert "run to 5 seeds" in report.render(rep)


def test_predictor_and_control_comparisons(tmp_path):
    d0 = _curve(tmp_path, "D0", {f"seed{i}": [(489, 0.0005, 0.0005, False)] for i in range(3)})
    d1 = _curve(
        tmp_path, "D1", {f"seed{i}": [(489, 0.002 + i * 1e-4, 0.002, True)] for i in range(3)}
    )
    rep = report.build({"D0": d0, "D1": d1}, predictor=_predictor(tmp_path), control="D0")
    d0r, d1r = rep["arms"]
    assert rep["references"]["predictor"]["edge_score"] == pytest.approx(0.00135)
    assert "model" not in rep["references"]["predictor"]["params"]
    assert d1r["vs"]["predictor"]["above"] == 3 and d1r["vs"]["predictor"]["p_t"] < 0.05
    assert d0r["vs"]["predictor"]["above"] == 0
    assert d1r["paired"]["wins"] == 3 and d1r["paired"]["mean_diff"] == pytest.approx(0.00155)
    assert "paired" not in d0r
    md = report.render(rep)
    assert "vs predictor (above, p)" in md and "vs D0 (wins, p)" in md


def test_oracle_record_reads_its_edge_score(tmp_path):
    p = tmp_path / "oracle.json"
    p.write_text(
        json.dumps(
            {
                "evaluator": {"digest": DIGEST},
                "candidate": {"name": "oracle"},
                "cells": [
                    {"opponent": "a", "regime": "x", "role": "edge", "return_mean": 0.004},
                    {"opponent": "a", "regime": "y", "role": "no_harm", "return_mean": 0.0},
                ],
            }
        )
    )
    ref = report.reference(str(p))
    assert ref["name"] == "oracle" and ref["edge_score"] == pytest.approx(0.004)
    assert ref["digest"] == DIGEST


def test_refuses_mixed_evaluators_and_a_missing_control(tmp_path):
    d0 = _curve(tmp_path, "D0", {"seed0": [(489, 0.001, 0.001, False)]})
    other = _curve(tmp_path, "D1", {"seed0": [(489, 0.001, 0.001, False)]}, digest="91dbb076")
    with pytest.raises(ValueError, match="different evaluators"):
        report.build({"D0": d0, "D1": other})
    with pytest.raises(ValueError, match="different evaluators"):
        report.build({"D0": d0}, predictor=_predictor(tmp_path, digest="c5caa23d"))
    with pytest.raises(ValueError, match="control arm"):
        report.build({"D0": d0}, control="D9")
    with pytest.raises(FileNotFoundError):
        report.load_curve(str(tmp_path / "nothing"))


def test_command_line_writes_the_report(tmp_path, capsys):
    d0 = _curve(tmp_path, "D0", {f"seed{i}": [(489, 0.001, 0.001, False)] for i in range(3)})
    out = tmp_path / "out"
    code = cli.main(
        [
            "report",
            "--arm",
            f"D0={d0}",
            "--predictor",
            _predictor(tmp_path),
            "--out",
            str(out),
            "--title",
            "D arms",
        ]
    )
    assert code == 0 and "D0: fail" in capsys.readouterr().out
    assert json.loads((out / "seeds_D0.json").read_text())[0] == {
        "seed": "seed0",
        "score": pytest.approx(0.001),
        "gate_passed": False,
    }
    md = (out / "README.md").read_text()
    assert md.startswith("# D arms") and "**fail** at look 1" in md
    assert json.loads((out / "report.json").read_text())["arms"][0]["name"] == "D0"
