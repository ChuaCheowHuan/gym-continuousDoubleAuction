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


# --- panel version 4: edge and no-harm cells --------------------------------------------------

V4_EDGE = ["exo_settlement", "exo_batch", "exo_taker_10bps", "exo_high_price"]
V4_HARM = ["base", "batch_clearing", "taker_10bps", "exo_replay_btc"]
#: Panel version 5 (2026-12-06): the edge markets are the dial markets; the no-harm ones stay.
V5_EDGE = ["dial_settlement", "dial_batch", "dial_taker_10bps", "dial_high_price"]
#: Panel version 6: each dial market again with equal-size informed orders, and two noise markets.
V6_EDGE = V5_EDGE + [f"{n}_u" for n in V5_EDGE]
V6_NOISE = ["noise_mm_1tick", "noise_mm_3tick"]


def v4_record(edge, harm, digest="d" * 64, margin=1e-4):
    """A slim v4 record: `edge(i)` / `harm(i)` give the i-th edge / no-harm cell's mean."""
    cells, i, j = [], 0, 0
    for o in OPPONENTS:
        for r in V4_EDGE:
            cells.append({"opponent": o, "regime": r, "role": "edge", "return_mean": edge(i)})
            i += 1
        for r in V4_HARM:
            cells.append({"opponent": o, "regime": r, "role": "no_harm", "return_mean": harm(j)})
            j += 1
    vals = [c["return_mean"] for c in cells]
    return {
        "evaluator": {"digest": digest},
        "candidate": {"name": "c"},
        "status": "ok",
        "score": sum(vals) / len(vals),
        "no_harm_margin": margin,
        "cells": cells,
    }


V4_PASSIVE = v4_record(lambda i: 0.0, lambda j: 0.0)
V4_RANDOM = v4_record(lambda i: -0.0005 + 1e-5 * (i % 3), lambda j: -0.0013 + 1e-5 * (j % 3))
V4_BASE = {"passive": V4_PASSIVE, "random": V4_RANDOM}


def test_v4_tests_run_over_the_edge_cells_only():
    # Earns in every edge cell, sits out the no-harm cells: passes, and the tests saw 16 cells.
    cand = v4_record(lambda i: 2e-4 + 1e-5 * (i % 4), lambda j: 0.0)
    res = sanity_gate.decide(cand, V4_BASE)
    assert res["passed"] and res["tests"]["passive"]["cells"] == 16
    assert res["no_harm"]["cells"] == 16 and res["no_harm"]["held"]
    assert res["edge_score"] == pytest.approx(2e-4 + 1.5e-5)


def test_v4_a_loss_beyond_the_margin_where_there_is_no_edge_fails():
    # The 2026-12-05 arms: an edge in the exo market, losses in the markets they never saw.
    cand = v4_record(lambda i: 2e-4 + 1e-5 * (i % 4), lambda j: -0.004)
    res = sanity_gate.decide(cand, V4_BASE)
    assert all(t["beaten"] for t in res["tests"].values())
    assert not res["no_harm"]["held"] and not res["passed"]
    # A small loss inside the margin still passes.
    inside = v4_record(lambda i: 2e-4 + 1e-5 * (i % 4), lambda j: -5e-5)
    assert sanity_gate.decide(inside, V4_BASE)["passed"]


def test_v3_records_without_roles_are_judged_as_before():
    # No roles: every cell is an edge cell and nothing is checked for harm.
    cand = record([0.01 + 0.001 * (i % 4) for i in range(N)])
    res = sanity_gate.decide(cand, {"passive": PASSIVE, "random": RANDOM})
    assert res["passed"] and res["tests"]["passive"]["cells"] == N
    assert res["no_harm"] == {"cells": 0, "diff": None, "margin": 1e-4, "held": True}


def test_calibration_needs_a_clear_edge_for_the_rule_and_none_for_random():
    good = v4_record(lambda i: 2e-4 + 1e-5 * (i % 4), lambda j: 1e-5)
    res = sanity_gate.calibration(good, V4_BASE)
    assert res["calibrated"] and all(res["checks"].values())
    # A rule whose edge does not separate from passive: the panel cannot pass anyone.
    weak = v4_record(lambda i: 3e-4 if i % 2 else -2.9e-4, lambda j: 0.0)
    res = sanity_gate.calibration(weak, V4_BASE)
    assert not res["calibrated"] and not res["checks"]["rule_separates"]
    assert not res["checks"]["gate_reachable"]


def test_a_market_maker_that_quotes_everywhere_still_calibrates_the_panel():
    # Measured 2026-12-05 under panel v4: mm_tight +0.024% on the edge cells (p 3e-6) but
    # -0.023% on the no-harm cells. The panel can say yes (sitting out those cells, it passes);
    # the rule itself does not pass, because it quotes where there is nothing to earn.
    mm = v4_record(lambda i: 2.4e-4 + 1e-5 * (i % 4), lambda j: -2.3e-4)
    res = sanity_gate.calibration(mm, V4_BASE)
    assert res["calibrated"] and not res["rule_result"]["passed"]
    assert not res["rule_result"]["no_harm"]["held"]
    assert res["rule_sitting_out_no_harm"]["passed"]


def test_the_shipped_panel_gives_every_validation_regime_a_role():
    from cda_rsi.evaluator import panel as panel_mod

    p = panel_mod.load_panel()
    val = panel_mod.regimes(p, "validation")
    roles = {r["name"]: r["role"] for r in val}
    assert sorted(n for n, ro in roles.items() if ro == "edge") == sorted(V6_EDGE)
    assert sorted(n for n, ro in roles.items() if ro == "no_harm") == sorted(V4_HARM + V6_NOISE)
    for r in val:
        exo = bool((r["env"].get("exogenous") or {}).get("enabled"))
        # An edge market has a fundamental to find and pays at it.
        assert exo == (r["role"] == "edge" or r["name"] in ["exo_replay_btc", *V6_NOISE])
    assert p["protocol"]["no_harm_margin"] == 1e-4 and p["protocol"]["episodes_per_cell"] == 8


# --- panel version 5: calibration on a public baseline seat ----------------------------------


def test_calibrate_takes_a_baseline_seat_and_refuses_one_that_reads_hidden_state(monkeypatch):
    from cda_rsi.evaluator import score as score_mod

    seen = {}

    def fake_score(spec, split, workers):
        seen["spec"] = spec
        rec = v4_record(lambda i: 2e-4 + 1e-5 * (i % 4), lambda j: 0.0)
        rec["cells"] = [dict(c, return_sem=0.0, final_position_mean_abs=0.0) for c in rec["cells"]]
        return dict(
            rec,
            candidate=spec,
            split="validation",
            score_sem=0.0,
            marked_score=0.0,
            invariants={"ok": True, "hits": {}},
        )

    monkeypatch.setattr(score_mod, "score", fake_score)
    monkeypatch.setattr(sanity_gate, "score_baselines", lambda w, c=None: V4_BASE)
    spec = {"name": "predictor", "kind": "predictor", "params": {"model": {"w": [1.0]}}}
    res = sanity_gate.calibrate(1, "predictor", rule_spec=spec)
    assert seen["spec"] == spec and res["calibrated"]
    with pytest.raises(ValueError, match="hidden state"):
        sanity_gate.calibrate(1, "oracle", rule_spec={"name": "o", "kind": "oracle"})


def test_calibrate_cli_needs_a_model_for_the_predictor():
    with pytest.raises(SystemExit, match="--model"):
        sanity_gate.main(["calibrate", "--baseline", "predictor"])
