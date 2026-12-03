"""The sanity gate: the rule on known records, the gate file, the override log, the loops it
closes, and the curve's checkpoint and step discovery. Nothing here trains or scores."""

from __future__ import annotations

import json
import os

import pytest

from cda_rsi import phase2, phase3, phase3b, phase4, phase5c, phase6b, sanity_gate
from cda_rsi.evaluator import freeze

REGIMES = ["base", "batch_clearing", "taker_10bps", "exo_settlement", "exo_replay_btc"]
OPPONENTS = ["random", "mm_tight", "momentum_fast", "meanrev_fast"]


def record(values, digest="d" * 64, status="ok"):
    """A slim score record whose cell means are `values` (one per cell, in a fixed order)."""
    cells = []
    for i, (o, r) in enumerate((o, r) for o in OPPONENTS for r in REGIMES):
        cells.append({"opponent": o, "regime": r, "return_mean": values[i]})
    return {
        "evaluator": {"digest": digest},
        "status": status,
        "score": sum(values) / len(values),
        "cells": cells,
    }


N = len(REGIMES) * len(OPPONENTS)
PASSIVE = record([0.0] * N)
RANDOM = record([-0.02 + 0.001 * (i % 3) for i in range(N)])


def test_a_clear_winner_passes():
    cand = record([0.01 + 0.001 * (i % 4) for i in range(N)])
    res = sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})
    assert res["passed"]
    assert res["tests"]["passive"]["wins"] == N
    assert res["tests"]["passive"]["p"] < 0.025


def test_losing_to_passive_fails_even_when_beating_random():
    # The design review's L0: about -1.2%, level with random, below doing nothing.
    cand = record([-0.012 + 0.001 * (i % 5) for i in range(N)])
    res = sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})
    assert not res["passed"]
    assert not res["tests"]["passive"]["beaten"]
    assert res["tests"]["random"]["beaten"]


def test_a_noisy_small_edge_does_not_pass():
    cand = record([(0.03 if i % 2 else -0.029) for i in range(N)])
    res = sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})
    assert res["tests"]["passive"]["diff"] > 0
    assert not res["passed"]


def test_a_rejected_candidate_never_passes():
    cand = record([0.05] * N, status="rejected")
    assert not sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})["passed"]


def test_records_from_two_evaluators_are_refused():
    cand = record([0.05] * N, digest="e" * 64)
    with pytest.raises(ValueError, match="different evaluators"):
        sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})


def test_exo_score_is_the_exogenous_cells_only():
    vals = [1.0 if r.startswith("exo_") else 0.0 for _o in OPPONENTS for r in REGIMES]
    assert sanity_gate.exo_score(record(vals)) == 1.0


@pytest.fixture
def gate(tmp_path, monkeypatch):
    path = tmp_path / "gate.json"
    monkeypatch.setenv("CDA_RSI_SANITY_GATE", str(path))
    monkeypatch.setenv("CDA_RSI_SANITY_GATE_LOG", str(tmp_path / "overrides.jsonl"))
    monkeypatch.delenv("CDA_RSI_SANITY_GATE_OVERRIDE", raising=False)
    return path


def test_closed_without_a_pass(gate):
    with pytest.raises(sanity_gate.SanityGateClosed, match="no agent has passed"):
        sanity_gate.require("phase2 run")


def test_open_after_a_pass_under_this_evaluator(gate):
    gate.write_text(json.dumps({"passed": True, "digest": freeze.verify()}))
    sanity_gate.require("phase2 run")
    assert sanity_gate.status()["open"]


def test_a_failed_record_or_an_older_evaluator_keeps_it_closed(gate):
    gate.write_text(json.dumps({"passed": False, "digest": freeze.verify()}))
    assert not sanity_gate.status()["open"]
    gate.write_text(json.dumps({"passed": True, "digest": "0" * 64}))
    st = sanity_gate.status()
    assert not st["open"] and "pass again" in st["reason"]


def test_the_override_is_logged(gate, tmp_path, monkeypatch):
    monkeypatch.setenv("CDA_RSI_SANITY_GATE_OVERRIDE", "pipeline check")
    sanity_gate.require("phase4 run")
    (line,) = (tmp_path / "overrides.jsonl").read_text().splitlines()
    assert json.loads(line)["what"] == "phase4 run"


@pytest.mark.parametrize(
    "mod,argv",
    [
        (phase2, ["run", "--out", "x"]),
        (phase3, ["run", "--out", "x"]),
        (phase3b, ["search", "--out", "x"]),
        (phase4, ["run", "--out", "x"]),
        (phase5c, ["tune", "--checkpoint", "c", "--module", "m", "--out", "x"]),
        (
            phase6b,
            ["build", "--window", "w", "--reports", "r", "--recording", "c", "--feedback", "f"],
        ),
    ],
)
def test_every_loop_above_l0_refuses_while_closed(gate, mod, argv, capsys):
    assert mod.main(argv) == 3
    assert "sanity gate is closed" in capsys.readouterr().err


def test_ungated_commands_still_run(gate):
    assert phase3.main(["menu"]) == 0
    assert phase3b.main(["space"]) == 0


def test_checkpoints_and_steps_are_found(tmp_path):
    run = tmp_path / "seed0"
    for it in (50, 25, 100):
        d = run / "chkpt" / f"iter_{it:05d}"
        d.mkdir(parents=True)
        (d / "league_state.json").write_text("{}")
    (run / "chkpt" / "iter_00075").mkdir()  # being written: no league_state yet
    prog = run / "seed0" / "progress.jsonl"
    prog.parent.mkdir()
    prog.write_text(
        "\n".join(
            json.dumps({"training_iteration": i, "num_env_steps_sampled_lifetime": 2048 * i})
            for i in (25, 50)
        )
        + "\nnot json\n"
    )
    assert [i for i, _ in sanity_gate.checkpoints(str(run))] == [25, 50, 100]
    assert sanity_gate.env_steps(str(run)) == {25: 51200, 50: 102400}
    assert os.path.basename(sanity_gate.checkpoints(str(run))[0][1]) == "iter_00025"
