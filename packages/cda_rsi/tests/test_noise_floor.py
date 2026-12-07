"""The acceptance statistics and the noise-floor report, on numbers whose answer is known."""

import sys

import numpy as np
import pytest

from cda_rsi import noise_floor
from cda_rsi.evaluator import stats


def test_seeds_needed_matches_the_textbook_formula():
    # n = 2 (z_0.975 + z_0.8)^2 (sigma / delta)^2 = 15.7 -> 16 at delta = sigma.
    assert stats.seeds_needed(1.0, 1.0) == 16
    assert stats.seeds_needed(1.0, 0.5) == 63
    assert stats.seeds_needed(1.0, 1.0, comparisons=10) > 16
    assert stats.seeds_needed(0.0, 1.0) is None


def test_min_detectable_inverts_seeds_needed():
    d = stats.min_detectable(2.0, 16)
    assert stats.seeds_needed(2.0, d) in (16, 17)


def test_holm():
    assert stats.holm([0.001, 0.02, 0.04], 0.05) == [True, True, True]
    assert stats.holm([0.001, 0.04, 0.04], 0.05) == [True, False, False]
    assert stats.holm([0.2, None], 0.05) == [False, False]


def test_accept_needs_better_and_separated():
    rng = np.random.default_rng(0)
    parent = rng.normal(0, 1, 10)
    assert stats.accept(parent + 5, parent)["accepted"]
    assert not stats.accept(parent - 5, parent)["accepted"]  # separated but worse
    assert not stats.accept(parent + 0.01, parent)["accepted"]  # within noise
    # The same gap fails once enough candidates were tried.
    child = parent + 1.2
    assert stats.accept(child, parent, candidates_tried=1)["p"] < 0.05
    assert not stats.accept(child, parent, candidates_tried=10**6)["accepted"]


def _rows(scores):
    return [
        {
            "seed": s,
            "module": m,
            "score": v,
            "score_sem": 0.01,
            "marked_score": v + 0.3,
            "status": "ok",
            "activity": {
                "pass_fraction": 0.1,
                "rejection_fraction": 0.0,
                "unmatched_fraction": 0.0,
            },
        }
        for s, pair in enumerate(scores)
        for m, v in zip(("policy_0", "policy_1"), pair)
    ]


def test_report_uses_the_per_seed_mean_of_trainables():
    rows = _rows([(0.0, 0.2), (0.1, 0.1), (0.3, 0.1)])
    rep = noise_floor.report(rows)
    assert rep["runs"] == 3
    assert rep["run_score"]["mean"] == pytest.approx(0.4 / 3)  # runs 0.1, 0.1, 0.2
    assert rep["sigma_seed"] == pytest.approx(np.std([0.1, 0.1, 0.2], ddof=1))
    assert rep["marked_run_score"]["mean"] == pytest.approx(0.4 / 3 + 0.3)
    one_sigma = [
        s
        for s in rep["seeds_needed"]
        if s["comparisons"] == 1 and s["delta_in_sigma"] == pytest.approx(1.0)
    ]
    assert one_sigma[0]["seeds"] == 16
    assert "seeds per arm" in noise_floor.render(rep, rows)


def test_rejected_runs_are_left_out():
    rows = _rows([(0.0, 0.2), (0.1, 0.1)])
    rows[0]["status"] = "rejected"
    rep = noise_floor.report(rows)
    assert rep["rejected"] == 1 and rep["module_score"]["n"] == 3


def test_train_command_is_gym_cdas_trainer_at_the_tier():
    cmd = noise_floor.train_command(3, "runs/x/seed3", noise_floor.TIERS["standard"], 2)
    assert cmd[:3] == [sys.executable, "-m", "gym_continuousDoubleAuction.train.train"]
    joined = " ".join(cmd)
    for part in (
        "--agents 4",
        "--max-step 512",
        "--iters 30",
        "--seed 3",
        "--trained-agents 2",
        "--no-episode-data",
    ):
        assert part in joined


def test_set_overrides_reach_gym_cdas_train_config(tmp_path):
    from gym_continuousDoubleAuction.train.config import TrainConfig

    over = noise_floor.parse_sets(['exogenous={"enabled": true}', "terminal_valuation=settlement"])
    assert over == {"exogenous": {"enabled": True}, "terminal_valuation": "settlement"}
    path = noise_floor.write_config(over, str(tmp_path / "c.json"))
    cfg = TrainConfig.from_json(path)
    assert cfg.terminal_valuation == "settlement"
    assert cfg.exogenous["enabled"] is True
    cmd = noise_floor.train_command(0, "r", noise_floor.TIERS["screen"], 2, path)
    assert cmd[-2:] == ["--config", path]
    with pytest.raises(ValueError):
        noise_floor.parse_sets(["terminal_valuation"])


def test_restrict_rescores_on_the_named_regimes():
    def cell(regime, mean, sem):
        return {"regime": regime, "return_mean": mean, "return_sem": sem, "marked_return_mean": 0}

    row = {
        "seed": 0,
        "module": "policy_0",
        "status": "ok",
        "score": 0.0,
        "score_sem": 0.0,
        "marked_score": 0.0,
        "activity": {},
        "cells": [cell("base", 1.0, 0.1), cell("exo_a", 0.2, 0.03), cell("exo_b", 0.4, 0.04)],
    }
    (out,) = noise_floor.restrict([row], ["exo_a", "exo_b"])
    assert out["score"] == pytest.approx(0.3)
    assert out["score_sem"] == pytest.approx(0.025)  # sqrt(0.03^2 + 0.04^2) / 2
    assert [c["regime"] for c in out["cells"]] == ["exo_a", "exo_b"]
    with pytest.raises(ValueError):
        noise_floor.restrict([row], ["nope"])


def _curve_row(seed, module, iteration, score):
    return {
        "iteration": iteration,
        "module": module,
        "checkpoint": f"seed{seed}/chkpt/iter_{iteration:05d}",
        "status": "ok",
        "score": score,
        "score_sem": 0.0001,
        "marked_score": score + 0.001,
    }


def test_from_curve_takes_each_seeds_last_checkpoint(tmp_path):
    import json

    # Two seeds, two trainable modules, two checkpoints each; only the last one counts.
    for seed, last in ((0, (0.002, 0.004)), (1, (0.006, 0.008))):
        d = tmp_path / f"seed{seed}"
        d.mkdir()
        rows = [_curve_row(seed, "policy_0", 392, -1.0), _curve_row(seed, "policy_1", 392, -1.0)]
        rows += [_curve_row(seed, f"policy_{i}", 489, s) for i, s in enumerate(last)]
        (d / "curve.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    rows = noise_floor.from_curve(str(tmp_path))
    assert {(r["seed"], r["module"]) for r in rows} == {
        (s, f"policy_{i}") for s in (0, 1) for i in (0, 1)
    }
    rep = noise_floor.report(rows)
    # Run scores 0.003 and 0.007: sd sqrt(2) * 0.002.
    assert rep["runs"] == 2
    assert rep["sigma_seed"] == pytest.approx(0.002 * np.sqrt(2))
    # Curve rows carry no activity block; the report and its table still render.
    assert rep["activity"] == {}
    assert "| 0 | policy_0 |" in noise_floor.render(rep, rows)
    # floor_from reads what `from-curve` writes.
    out = tmp_path / "nf"
    assert noise_floor.main(["from-curve", str(tmp_path), "--out", str(out)]) == 0
    floor = noise_floor.floor_from(str(out / "noise_floor.json"))
    assert floor["sigma"] == pytest.approx(0.002 * np.sqrt(2))
    assert floor["provisional"] is False
