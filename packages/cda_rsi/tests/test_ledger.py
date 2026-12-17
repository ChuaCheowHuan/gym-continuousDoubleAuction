"""The arms ledger: k per panel version and the alpha it sets, fresh seeds for a replication,
salts never reused, the gate re-applied at the ledger's alpha, `ready`, the shipped history and
the command line. Nothing here trains or scores: a fake scorer stands in for the evaluator."""

from __future__ import annotations

import json

import pytest

from cda_rsi import ledger
from cda_rsi.evaluator import panel as panel_mod

EDGE = ["dial_a", "dial_b"]
NO_HARM = ["base", "batch"]
OPPONENTS = ["mm", "momentum", "meanrev", "random_opp"]


def fake_panel(version=5, base_seed=20261130):
    return {
        "version": version,
        "protocol": {"base_seed": base_seed},
        "regimes": [{"name": r, "role": "edge"} for r in EDGE]
        + [{"name": r, "role": "no_harm"} for r in NO_HARM],
    }


def fake_record(spec, panel, edge, harm):
    """A full score record whose edge and no-harm cells hold the given means."""
    cells = []
    for i, o in enumerate(OPPONENTS):
        for r in EDGE:
            cells.append(
                {"opponent": o, "regime": r, "role": "edge", "return_mean": edge + 1e-5 * i}
            )
        for r in NO_HARM:
            cells.append({"opponent": o, "regime": r, "role": "no_harm", "return_mean": harm})
    return {
        "evaluator": {"digest": "d" * 64, "panel_version": panel["version"]},
        "candidate": spec,
        "split": "validation",
        "status": "ok",
        "score": edge,
        "score_sem": 0.0,
        "marked_score": edge,
        "edge_score": edge,
        "no_harm_score": harm,
        "no_harm_margin": 1e-4,
        "cells": cells,
        "invariants": {"hits": {}},
        "activity": {},
    }


def scorer(cand_edge=0.001, cand_harm=0.0, seen=None):
    """A stand-in for `evaluator.score.score`: passive scores 0, random loses, the candidate
    earns `cand_edge` on the edge cells. Records the base seed of every panel it was given."""

    def score_fn(spec, split, workers, panel=None):
        if seen is not None:
            seen.append(panel["protocol"]["base_seed"])
        if spec["kind"] == "idle":
            return fake_record(spec, panel, 0.0, 0.0)
        if spec["kind"] == "random":
            return fake_record(spec, panel, -0.0004, -0.0015)
        return fake_record(spec, panel, cand_edge, cand_harm)

    return score_fn


CAND = {"name": "D8:policy_0", "kind": "module", "checkpoint": "/x", "module_id": "policy_0"}


def ledger_with(*arms, version=5):
    data = {"arms": [], "replications": []}
    for name, decision in arms:
        ledger.add_arm(data, name, version, decision)
    return data


def test_k_counts_distinct_arms_per_panel_version_and_sets_alpha():
    data = ledger_with(("D0", "fail"), ("D1", "more"), ("D1", "pass"), ("D2", "fail"))
    ledger.add_arm(data, "A1", 4, "fail")
    assert ledger.tried(data, 5) == 3  # D1's look 2 is the same arm
    assert ledger.tried(data, 4) == 1
    assert ledger.alpha_for(data, 5) == pytest.approx(0.05 / 3)
    assert ledger.alpha_for(data, 6) == 0.05


def test_an_unknown_decision_is_refused():
    with pytest.raises(ValueError, match="decision"):
        ledger.add_arm({"arms": []}, "D9", 5, "maybe")


def test_fresh_seeds_differ_from_the_panel_and_from_each_other():
    base = 20261130
    seeds = {ledger.fresh_base_seed(base, s) for s in range(1, 50)}
    assert len(seeds) == 49 and base not in seeds
    assert ledger.fresh_base_seed(base, 3) == ledger.fresh_base_seed(base, 3)
    with pytest.raises(ValueError, match="salt"):
        ledger.fresh_base_seed(base, 0)
    panel = fake_panel()
    salted = ledger.salted_panel(panel, 2)
    assert panel["protocol"]["base_seed"] == base  # the frozen panel is not touched
    assert salted["protocol"]["base_seed"] == ledger.fresh_base_seed(base, 2)
    # The cell seeds move with it: every cell plays new episodes.
    a = panel_mod.cell_seed(base, "mm", "dial_a", episode=0)
    b = panel_mod.cell_seed(salted["protocol"]["base_seed"], "mm", "dial_a", episode=0)
    assert a != b


def test_a_replication_scores_all_three_seats_on_the_fresh_seeds():
    data = ledger_with(("D8", "pass"))
    seen = []
    res = ledger.replicate("D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer(seen=seen))
    fresh = ledger.fresh_base_seed(20261130, 1)
    assert seen == [fresh, fresh, fresh]
    assert res["passed"] and res["alpha"] == 0.05 and res["arms_tried"] == 1
    assert res["edge_vs_passive"] > 0 and res["no_harm_held"]


def test_a_replication_needs_the_arm_in_the_ledger_and_an_unused_salt():
    data = ledger_with(("D8", "pass"))
    with pytest.raises(ValueError, match="no validation entry"):
        ledger.replicate("D9", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer())
    ledger.record_replication(
        data, ledger.replicate("D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer())
    )
    with pytest.raises(ValueError, match="already used"):
        ledger.replicate("D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer())


def test_a_replication_that_does_harm_fails():
    data = ledger_with(("D8", "pass"))
    res = ledger.replicate(
        "D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer(cand_harm=-0.0005)
    )
    assert not res["passed"] and not res["no_harm_held"]


def test_ready_needs_a_validation_pass_and_a_replication():
    data = ledger_with(("D8", "more"))
    res = ledger.ready(data, "D8", 5)
    assert not res["ready"] and len(res["reasons"]) == 2
    ledger.add_arm(data, "D8", 5, "pass")
    assert not ledger.ready(data, "D8", 5)["ready"]
    rep = ledger.replicate("D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer())
    ledger.record_replication(data, rep)
    assert ledger.ready(data, "D8", 5)["ready"]
    assert not ledger.ready(data, "D9", 5)["ready"]


def test_arms_added_after_a_replication_raise_the_bar():
    data = ledger_with(("D8", "pass"))
    rep = ledger.replicate("D8", CAND, 1, data=data, panel=fake_panel(), score_fn=scorer())
    rep.update(p_vs_passive=0.004, p_vs_random=0.001)  # passes at 0.05, not at 0.05 / 20
    ledger.record_replication(data, rep)
    assert ledger.ready(data, "D8", 5)["ready"]
    for i in range(19):
        ledger.add_arm(data, f"X{i}", 5, "fail")
    res = ledger.ready(data, "D8", 5)
    assert not res["ready"] and res["alpha"] == pytest.approx(0.0025)


def test_the_shipped_ledger_holds_every_judged_arm():
    data = ledger.load(ledger.DEFAULT_LEDGER)
    v5 = {a["arm"] for a in ledger.arms_on(data, 5)}
    assert {"D0", "D1", "D2", "D3", "D4", "D5", "D6", "D6-noaux", "D7", "D7q"} <= v5
    # Every arm before the gated predictor's re-freeze (2026-12-11) was judged under 25f2d3f7.
    assert {a["digest"] for a in ledger.arms_on(data, 5)} == {"25f2d3f7", "e3236fbf"}
    assert {a["arm"] for a in ledger.arms_on(data, 5) if a["digest"] == "e3236fbf"} == {
        "gate_g1",
        "hand_gate_7dec",
    }
    # The validation passes so far: A5+cap20 (v4, failed its sealed test) and the 7 Dec hand
    # gate (v5, threshold picked in-sample, so its fresh-seed replications are what count).
    passes = [a for a in data["arms"] if a["decision"] == "pass"]
    assert [a["arm"] for a in passes] == ["A5+cap20", "hand_gate_7dec", "gate_g2"]
    assert "sealed test" in passes[0]["note"] and "in-sample" in passes[1]["note"]
    reps = [r for r in data["replications"] if r["arm"] == "hand_gate_7dec"]
    assert [r["salt"] for r in reps] == [1, 2, 3, 4, 5]
    assert [r["passed"] for r in reps] == [True, False, True, True, True]
    assert all(a["decision"] in ledger.DECISIONS for a in data["arms"])
    # Panel version 6 (evaluator 57a4355c): the size-free candidates C1 and C2 failing no-harm,
    # then G2 (C1's model behind a searched gate) passing and replicating 5 of 5.
    v6 = ledger.arms_on(data, 6)
    assert [a["arm"] for a in v6] == ["v6_c1", "v6_c2", "gate_g2", "gate_g3", "u1_unwind"]
    assert [a["digest"] for a in v6] == ["57a4355c"] * 4 + ["a3113ee5"]
    assert [a["decision"] for a in v6] == ["fail", "fail", "pass", "fail", "fail"]
    # U1 (G2 + signal-aware unwind, evaluator a3113ee5): 4 of 5 fresh sets at alpha 0.01.
    u1 = [r for r in data["replications"] if r["arm"] == "u1_unwind"]
    assert [r["salt"] for r in u1] == [11, 12, 13, 14, 15]
    assert [r["passed"] for r in u1] == [True, True, True, False, True]
    assert not ledger.ready(data, "u1_unwind", 6)["ready"]
    # G3's holdout passed but 1 of 5 replications did not meet its plan's all-pass rule.
    g3 = [r for r in data["replications"] if r["arm"] == "gate_g3"]
    assert [r["salt"] for r in g3] == [6, 7, 8, 9, 10]
    assert [r["passed"] for r in g3] == [False, False, False, True, False]
    assert not ledger.ready(data, "gate_g3", 6)["ready"]
    g2 = [r for r in data["replications"] if r["arm"] == "gate_g2"]
    assert [r["salt"] for r in g2] == [1, 2, 3, 4, 5] and all(r["passed"] for r in g2)
    assert ledger.ready(data, "gate_g2", 6)["ready"]


def test_command_line(tmp_path, monkeypatch, capsys):
    path = tmp_path / "ledger.json"
    assert (
        ledger.main(
            [
                "--ledger",
                str(path),
                "add",
                "--arm",
                "D8",
                "--decision",
                "pass",
                "--panel-version",
                "5",
                "--edge",
                "0.001",
            ]
        )
        == 0
    )
    assert (
        ledger.main(
            [
                "--ledger",
                str(path),
                "add",
                "--arm",
                "D9",
                "--decision",
                "fail",
                "--panel-version",
                "5",
            ]
        )
        == 0
    )
    assert "2 arms tried" in capsys.readouterr().out
    assert ledger.main(["--ledger", str(path), "ready", "--arm", "D8", "--panel-version", "5"]) == 1
    assert "NOT READY" in capsys.readouterr().out

    real = ledger.replicate

    def fake_replicate(arm, cand, salt, workers=1, data=None):
        return real(arm, cand, salt, workers, data=data, panel=fake_panel(), score_fn=scorer())

    monkeypatch.setattr(ledger, "replicate", fake_replicate)
    out = tmp_path / "rep.json"
    assert (
        ledger.main(
            [
                "--ledger",
                str(path),
                "replicate",
                "--arm",
                "D8",
                "--salt",
                "1",
                "--checkpoint",
                str(tmp_path),
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert json.loads(out.read_text())["passed"]
    assert ledger.main(["--ledger", str(path), "ready", "--arm", "D8", "--panel-version", "5"]) == 0
    assert ledger.main(["--ledger", str(path), "show"]) == 0
    assert "replication D8 salt 1: pass" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        ledger.main(["--ledger", str(path), "replicate", "--arm", "D8", "--salt", "2"])


# --- entries from an `l0 report` ------------------------------------------------------------

DIGEST = "25f2d3f7" + "0" * 56


def fake_report(arms, digest=DIGEST):
    """`l0 report`'s report.json, reduced to what the ledger reads: per arm its seed plan."""
    out = []
    for name, plan in arms.items():
        out.append({"name": name, "path": f"runs/{name}/curve", "records": [], "seedplan": plan})
    return {"digest": digest, "control": None, "arms": out}


def plan(*looks):
    """A seed plan from (seeds, mean, decision) per look; the last look decides."""
    ls = [{"seeds": n, "mean": m, "p_t": 0.2, "gate_passes": 0, "decision": d} for n, m, d in looks]
    if ls[-1]["decision"] == "more":
        return {"decision": "incomplete", "looks": ls, "seeds_needed": 5}
    return {"decision": ls[-1]["decision"], "looks": ls, "seeds_used": ls[-1]["seeds"]}


def test_an_entry_from_a_report_copies_the_last_look():
    rep = fake_report(
        {
            "D8": plan((3, 0.0004, "more")),
            "D9": plan((3, -0.0001, "fail")),
            "D7": plan((3, 0.0003, "more"), (5, 0.0005, "pass")),
        }
    )
    data = {"arms": [], "replications": []}
    e8 = ledger.add_from_report(data, rep, "D8", 5, source="docs/results/x/report.json")
    assert (e8["decision"], e8["edge"], e8["seeds"]) == ("more", 0.0004, 3)
    assert e8["digest"] == "25f2d3f7" and e8["panel_version"] == 5
    assert e8["source"] == "docs/results/x/report.json"
    assert "t p 0.2" in e8["note"]
    e9 = ledger.add_from_report(data, rep, "D9", 5, source="b")
    assert (e9["decision"], e9["edge"], e9["seeds"]) == ("fail", -0.0001, 3)
    e7 = ledger.add_from_report(data, rep, "D7", 5, source="c")
    assert (e7["decision"], e7["edge"], e7["seeds"]) == ("pass", 0.0005, 5)
    assert ledger.tried(data, 5) == 3


def test_a_report_entry_refuses_what_it_cannot_copy():
    rep = fake_report({"D8": {"decision": "incomplete", "looks": [], "seeds_needed": 3}})
    data = {"arms": [], "replications": []}
    with pytest.raises(ValueError, match="no look"):
        ledger.add_from_report(data, rep, "D8", 5)
    with pytest.raises(ValueError, match="not in the report"):
        ledger.add_from_report(data, rep, "D9", 5)
    # Another evaluator than the arms already judged on this panel version.
    ledger.add_arm(data, "D6", 5, "fail", digest="25f2d3f7")
    other = fake_report({"D8": plan((3, 0.0, "fail"))}, digest="ab" * 32)
    with pytest.raises(ValueError, match="digest"):
        ledger.add_from_report(data, other, "D8", 5)
    assert ledger.tried(data, 5) == 1


def test_the_same_judgement_is_not_added_twice():
    """A driver re-run after a crash must not append the same look again."""
    data = {"arms": [], "replications": []}
    rep = fake_report({"D8": plan((3, 0.0004, "more"))})
    ledger.add_from_report(data, rep, "D8", 5, source="s")
    with pytest.raises(ValueError, match="already"):
        ledger.add_from_report(data, rep, "D8", 5, source="s")
    # Look 2 of the same arm is a new judgement.
    rep2 = fake_report({"D8": plan((3, 0.0004, "more"), (5, 0.0006, "pass"))})
    ledger.add_from_report(data, rep2, "D8", 5, source="s2")
    assert [a["seeds"] for a in data["arms"]] == [3, 5]


def test_command_line_from_a_report(tmp_path, capsys):
    path = tmp_path / "ledger.json"
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps(fake_report({"D9": plan((3, -0.0001, "fail"))})))
    args = ["--ledger", str(path), "add", "--arm", "D9", "--from-report", str(rep)]
    assert ledger.main(args + ["--panel-version", "5"]) == 0
    entry = ledger.load(str(path))["arms"][0]
    assert (entry["decision"], entry["edge"], entry["source"]) == ("fail", -0.0001, str(rep))
    assert "1 arms tried" in capsys.readouterr().out
    # Re-running the same command changes nothing and says so.
    assert ledger.main(args + ["--panel-version", "5"]) == 0
    assert "already" in capsys.readouterr().out
    assert len(ledger.load(str(path))["arms"]) == 1
    with pytest.raises(SystemExit):
        ledger.main(["--ledger", str(path), "add", "--arm", "D9"])
