"""The gated predictor's search (`cda_rsi.gate_search`), with a fake scorer: no episodes run."""

import json
import os

import numpy as np
import pytest

from cda_rsi import gate_search as gs
from cda_rsi import ledger

pytest.importorskip("cma")

EDGE_CELLS = [("random", f"dial_{i}") for i in range(4)]
HARM_CELLS = [("random", f"quiet_{i}") for i in range(4)]


def _record(spec, panel):
    """An evaluator-shaped record. The gate's settings move edge and no-harm the way the real
    seat does: a closed gate costs edge, an open one costs no-harm; seeds add a little noise."""
    p = spec.get("params", {})
    base = int(panel["protocol"]["base_seed"])
    if spec["kind"] == "idle":
        edge, harm, trades = 0.0, 0.0, 0.0
    elif spec["kind"] == "random":
        edge, harm, trades = -0.001, -0.001, 100.0
    else:
        gate = float(p.get("min_prints", 0.0)) if spec["kind"] == gs.KIND else 0.0
        edge = 0.0013 - 0.0004 * max(0.0, gate - 1.5)
        harm = -0.002 * max(0.0, 1.2 - gate) / 1.2
        trades = 50.0
    rng = np.random.default_rng([base, len(json.dumps(p, sort_keys=True, default=str))])
    cells = []
    for (opp, reg), mean in [(c, edge) for c in EDGE_CELLS] + [(c, harm) for c in HARM_CELLS]:
        noise = 0.0 if spec["kind"] == "idle" else float(rng.normal(0, 2e-5))
        cells.append(
            {
                "opponent": opp,
                "regime": reg,
                "role": "edge" if reg.startswith("dial") else "no_harm",
                "return_mean": mean + noise,
            }
        )
    e = float(np.mean([c["return_mean"] for c in cells if c["role"] == "edge"]))
    h = float(np.mean([c["return_mean"] for c in cells if c["role"] == "no_harm"]))
    return {
        "evaluator": {"digest": "fake"},
        "candidate": spec,
        "split": "validation",
        "status": "ok",
        "score": (e + h) / 2,
        "score_sem": 0.0,
        "marked_score": 0.0,
        "edge_score": e,
        "no_harm_score": h,
        "no_harm_margin": 1e-4,
        "cells": cells,
        "invariants": {"hits": {}},
        "activity": {"trades": trades},
        "episodes": 8,
    }


class Scorer:
    def __init__(self, fail_after=None):
        self.calls, self.seeds, self.fail_after = 0, [], fail_after

    def __call__(self, spec, panel):
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise RuntimeError("the machine went down")
        self.calls += 1
        self.seeds.append((spec["name"], int(panel["protocol"]["base_seed"])))
        return _record(spec, panel)


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setenv("CDA_RSI_LEDGER", str(tmp_path / "ledger.json"))
    folder = tmp_path / "gate_t1"
    folder.mkdir()
    gs.write_plan(str(folder), {"budget": 12, "popsize": 4, "replicates": 2})
    return str(folder)


def _panel():
    from cda_rsi.evaluator import panel as panel_mod

    return panel_mod.load_panel()


def test_the_space_round_trips_and_integers_stay_in_range():
    x = gs.encode(gs.START)
    assert gs.decode(x) == gs.START
    for v in (np.zeros(len(gs.SPACE)), np.ones(len(gs.SPACE)), np.full(len(gs.SPACE), 0.37)):
        pt = gs.decode(v)
        for k, (kind, lo, hi) in gs.SPACE.items():
            assert lo <= pt[k] <= hi and (kind != "int" or isinstance(pt[k], int))
    assert gs.decode(np.full(len(gs.SPACE), 2.0))["contracts"] == 10  # clipped to the cube


def test_the_search_starts_at_the_7_dec_hand_gate_and_may_reach_its_cap():
    import inspect

    from cda_rsi.evaluator import baselines

    hand = dict(gs.REFERENCES["hand_gate_7dec"]["params"])
    default = inspect.signature(baselines._Rule.__init__).parameters["max_position"].default
    hand.setdefault("max_position", default)  # 200, the seat's default
    assert {k: gs.START[k] for k in hand} == hand
    assert gs.SPACE["max_position"][2] >= hand["max_position"] == 200  # Huan, 11 Dec


def test_tuning_seeds_are_neither_the_panel_s_nor_any_ledger_salt_s():
    base = int(_panel()["protocol"]["base_seed"])
    tuning = {gs.tune_base_seed(base, s) for s in range(1, 50)}
    ledger_seeds = {ledger.fresh_base_seed(base, s) for s in range(1, 50)}
    assert base not in tuning and not tuning & ledger_seeds and len(tuning) == 49
    with pytest.raises(ValueError):
        gs.settings({"tune_salt": 0})


def test_a_plan_is_written_once_and_a_changed_plan_is_refused(out):
    with pytest.raises(SystemExit, match="exists"):
        gs.write_plan(out, {})
    saved = gs.check_plan(out)
    assert saved["seat"] == "gated_predictor" and len(saved["sha256"]) == 64
    path = os.path.join(out, gs.PLAN)
    rec = json.load(open(path))
    rec["settings"]["penalty"] = 10.0
    json.dump(rec, open(path, "w"))
    with pytest.raises(SystemExit, match="does not match"):
        gs.check_plan(out)
    with pytest.raises(KeyError):
        gs.settings({"thresh": 1})


def test_search_tunes_on_its_own_seeds_then_holds_out_and_replicates(out):
    scorer = Scorer()
    panel = _panel()
    s = gs.run(out, scorer=scorer, panel=panel)
    assert s["evaluations"] == 12
    official = int(panel["protocol"]["base_seed"])
    tuning = gs.tune_base_seed(official, 1)
    searched = [seed for name, seed in scorer.seeds if name.startswith("g")]
    assert len(searched) == 12 and set(searched) == {tuning}
    h = s["holdout"]
    assert h["point"] == s["best"]["point"] and h["passed"] in (True, False)
    # The holdout scored the candidate, passive, random and three references on official seeds.
    held = [seed for name, seed in scorer.seeds if not name.startswith("g")][:6]
    assert set(held) == {official}
    assert set(h["references"]) == {"predictor_10dec", "hand_gate_7dec", "best_gate_open"}
    if h["passed"]:
        rep = s["replication"]
        assert rep["salts"] == [1, 2] and len(rep["rows"]) == 2
        assert rep["arms_tried"] == 1 and rep["alpha"] == pytest.approx(0.05)
        assert {r["arm"] for r in rep["rows"]} == {"gate_t1"}
    text = gs.report(out)
    assert "Holdout" in text and "| gen |" in text


def test_a_stopped_run_resumes_without_scoring_anything_twice(out, tmp_path):
    first = Scorer(fail_after=7)
    with pytest.raises(RuntimeError):
        gs.run(out, scorer=first, panel=_panel())
    assert len(gs.load_evals(out)) == 7
    second = Scorer()
    resumed = gs.run(out, scorer=second, panel=_panel())
    assert second.calls == resumed_calls(resumed) - 7

    # The same plan in a fresh folder, never stopped, reaches the same points.
    clean = tmp_path / "gate_t2"
    clean.mkdir()
    gs.write_plan(str(clean), {"budget": 12, "popsize": 4, "replicates": 2})
    whole = gs.run(str(clean), scorer=Scorer(), panel=_panel())
    assert [e["point"] for e in gs.load_evals(out)] == [
        e["point"] for e in gs.load_evals(str(clean))
    ]
    assert whole["best"]["point"] == resumed["best"]["point"]


def resumed_calls(summary):
    """Scores a run makes from scratch: the search, then the holdout and any replication."""
    n = summary["evaluations"] + 3 + len(gs.REFERENCES) + 1
    if summary["replication"]:
        n += 3 * len(summary["replication"]["salts"])
    return n


def test_no_replication_after_a_failed_holdout(out):
    def closed(spec, panel):
        rec = _record(spec, panel)
        if spec["kind"] == gs.KIND:  # every gated seat harms the quiet markets
            for c in rec["cells"]:
                if c["role"] == "no_harm":
                    c["return_mean"] = -0.01
            rec["no_harm_score"] = -0.01
        return rec

    s = gs.run(out, scorer=closed, panel=_panel())
    assert s["holdout"]["passed"] is False and s["replication"] is None
    assert "Not run" in gs.report(out)


def test_g2_s_shipped_plan_still_checks(monkeypatch):
    """New settings left at their defaults stay out of the plan, so G2's plan still matches.

    G2 ran under evaluator digest 57a4355c; a later re-freeze moves the digest (which rightly
    makes the plan a new search), so this checks everything but the digest."""
    folder = os.path.join(gs.ROOT, "docs", "results", "gate_g2")
    with open(os.path.join(folder, "plan.json")) as fh:
        digest = json.load(fh)["evaluator_digest"]
    from cda_rsi.evaluator import freeze

    monkeypatch.setattr(freeze, "digest", lambda _files: digest)
    saved = gs.check_plan(folder)
    assert saved["sha256"].startswith("302c0755")
    assert "tune_sets" not in saved["settings"] and "fitness_margin" not in saved["settings"]


def test_each_point_is_scored_on_every_tuning_set_and_averaged(tmp_path, monkeypatch):
    monkeypatch.setenv("CDA_RSI_LEDGER", str(tmp_path / "ledger.json"))
    folder = str(tmp_path / "gate_t2")
    os.makedirs(folder)
    plan = gs.write_plan(folder, {"budget": 4, "popsize": 2, "tune_sets": 2})
    assert plan["settings"]["tune_sets"] == 2 and "tune_salt 1, 2" in plan["tuning"]
    panel = _panel()
    scorer = Scorer()
    evals = gs.search(folder, gs.settings(plan["settings"]), {}, scorer, panel, 1e-4)
    base = int(panel["protocol"]["base_seed"])
    sets = {gs.tune_base_seed(base, 1), gs.tune_base_seed(base, 2)}
    assert len(evals) == 4 and scorer.calls == 8
    assert {seed for _, seed in scorer.seeds} == sets
    row = evals[0]
    one = [
        gs.slim(_record(gs.spec("g0m0", gs.KIND, row["point"], {}), gs.tune_panel(panel, s)))
        for s in (1, 2)
    ]
    for k in ("edge", "no_harm", "trades"):
        assert row["result"][k] == pytest.approx(np.mean([r[k] for r in one]))
    assert [r["edge"] for r in row["result"]["sets"]] == [r["edge"] for r in one]


def test_the_fitness_can_aim_inside_the_no_harm_margin():
    res = {"status": "ok", "edge": 0.0005, "no_harm": -0.00008, "trades": 50.0}
    cfg = gs.settings({"penalty": 10.0})
    assert gs.objective(res, cfg, 1e-4)["fitness"] == pytest.approx(0.0005)
    cfg = gs.settings({"penalty": 10.0, "fitness_margin": 5e-5})
    # aiming at -0.005%: a point at -0.008% pays 10 x 0.003%
    assert gs.objective(res, cfg, 1e-4)["fitness"] == pytest.approx(0.0005 - 10 * 3e-5)
    with pytest.raises(ValueError):
        gs.settings({"tune_sets": 0})
