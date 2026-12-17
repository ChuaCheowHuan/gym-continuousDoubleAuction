"""Phase 6b (plan §7.1.4): live feedback into the curriculum, on synthetic shadow data only.

Market states on known books; per-state returns adding up to a lane's return; a shadow run on a
synthetic recording reporting its states; the feedback step refusing open, unscored, V0 and
state-less windows; per-state gaps on known numbers; the recording cut to a state's intervals; a
regime per short state (a stub fit, and one tiny real CMA-ES fit); the feedback file refusing a
window twice; the cap; Phase 2's feedback arm (refused without a file, capped from generation 0,
the regret filter applied, the fed windows recorded); registration refusing a fed or overlapping
window; the RQ11 gate and power on known numbers; the command line. No network, no live feed.
"""

from __future__ import annotations

import json
import os

import numpy as np
import pytest
from test_live import S, _spec, write_recording

from cda_rsi import phase2, phase6b
from cda_rsi.curriculum import feedback as F
from cda_rsi.curriculum import regimes as R
from cda_rsi.curriculum import state as ST
from cda_rsi.live import registry, shadow_run
from cda_rsi.live import states as states_mod

T0 = 1_767_225_600 * S  # 2026-01-01T00:00:00Z, where write_recording starts
AFTER = T0 + 10 * 3600 * S  # "now", well after a one-hour window


# --------------------------------------------------------------------------- market states


def _points(mids, spread=1.0, dt=S):
    return [(T0 + i * dt, float(m), spread) for i, m in enumerate(mids)]


def test_blocks_features_and_labels_on_known_books():
    trend = list(100 + 0.1 * np.arange(10))  # a straight line: efficiency 1
    chop = [100, 101, 100, 101, 100, 101, 100, 101, 100, 101]  # back and forth: efficiency 1/9
    pts = _points(trend + chop)
    pts[10:] = [(t, m, 4.0) for t, m, _ in pts[10:]]  # the choppy block is wide
    bl = states_mod.blocks(pts, block_s=10)
    assert [(b["i0"], b["i1"]) for b in bl] == [(0, 10), (10, 20)]
    assert bl[0]["t1"] == bl[1]["t0"] == T0 + 10 * S
    assert bl[0]["trend"] == pytest.approx(1.0) and bl[1]["trend"] == pytest.approx(1 / 9)
    assert bl[1]["vol"] > bl[0]["vol"] and bl[1]["spread"] > bl[0]["spread"]
    cuts = states_mod.label_all(bl)
    assert bl[0]["state"] == "quiet-tight-trending"
    assert bl[1]["state"] == "volatile-wide-reverting"
    # The same cuts label another window the same way.
    again = states_mod.blocks(pts, 10)
    states_mod.label_all(again, cuts)
    assert [b["state"] for b in again] == [b["state"] for b in bl]
    assert set(states_mod.all_states()) >= {bl[0]["state"], bl[1]["state"]}
    assert len(states_mod.all_states()) == 8


def test_a_block_too_short_or_flat_has_no_state():
    bl = states_mod.blocks(_points([100, 100, 100, 100, 101]), block_s=4)
    states_mod.label_all(bl)
    assert bl[0]["trend"] is None and bl[0]["state"] is None  # a mid that never moved
    assert bl[1]["i1"] - bl[1]["i0"] == 1 and bl[1]["state"] is None  # one decision


def test_state_returns_add_up_to_the_lane_and_intervals_merge():
    rng = np.random.default_rng(0)
    mids = 100 + np.cumsum(rng.normal(0, 0.2, 200))
    pts = _points(mids)
    navs = [(t, 1000 + 5 * np.sin(i / 7)) for i, (t, _, _) in enumerate(pts)]
    s = states_mod.summary(pts, {"a|conservative": navs}, 1000.0, block_s=20)
    assert s["unlabelled_blocks"] == 0 and sum(s["share"].values()) == pytest.approx(1.0)
    total = sum(v["return"] for v in s["lanes"]["a|conservative"].values())
    assert total == pytest.approx((navs[-1][1] - navs[0][1]) / 1000.0)
    covered = sum(b - a for v in s["intervals"].values() for a, b in v)
    assert covered == 200 * S  # ten 20 s blocks, each in exactly one state's intervals
    for runs in s["intervals"].values():
        assert all(a[1] < b[0] for a, b in zip(runs, runs[1:]))  # adjacent blocks merged


def test_complement():
    assert states_mod.complement([(5, 7), (1, 3)], 0, 10) == [(0, 1), (3, 5), (7, 10)]
    assert states_mod.complement([], 0, 10) == [(0, 10)]
    assert states_mod.complement([(0, 10)], 0, 10) == []


# --------------------------------------------------------------------------- the shadow window


def _shadow(tmp_path, stage="V1", candidates=None, seconds=600, block_s=60.0):
    """A scored window on a synthetic recording, run through the shadow runner."""
    from cda_rsi.evaluator.opponents import BUY_LIMIT, JOIN, SELL_LIMIT, action

    rec = str(tmp_path / "rec")
    if not os.path.exists(rec):
        write_recording(rec, seconds=seconds)
    reg = str(tmp_path / "reg")
    spec = _spec(stage=stage, state_block_s=block_s)
    if candidates is not None:
        spec["candidates"] = candidates
    registry.register(spec, reg, lambda ck, m: "h", lineage=lambda ck: [])
    doc = registry.claim_scoring("w1", reg)
    k = {"n": 0}

    def quoter(obs):
        k["n"] += 1
        return action(BUY_LIMIT if k["n"] % 2 else SELL_LIMIT, 0, JOIN, 0.0)

    fns = {c["name"]: quoter for c in doc["candidates"]}
    runner = shadow_run.runner_for(doc, fns)
    runner.run(shadow_run.replay_events(doc, rec))
    out = str(tmp_path / "out")
    rep = shadow_run.save_report(out, "w1", runner, doc)
    return rec, reg, out, doc, rep


def test_the_shadow_report_has_market_states(tmp_path):
    _, _, out, doc, rep = _shadow(tmp_path)
    st = rep["states"]
    assert st["block_s"] == 60.0 and st["blocks"] == 10 and st["thresholds"]["vol"] is not None
    lanes = {(r["name"], r["model"]): r for r in rep["lanes"]}
    for key, by_state in st["lanes"].items():
        name, model = key.split("|")
        lane = lanes[(name, model)]
        # The states partition the decisions, so they add up to the marked return from the
        # first decision (the first NAV is the capital: nothing has filled yet).
        assert sum(v["return"] for v in by_state.values()) == pytest.approx(lane["return"])
    md = open(os.path.join(out, "w1", "report.md")).read()
    assert "Return by market state" in md


# --------------------------------------------------------------------------- closed windows


def test_feedback_refuses_open_unscored_v0_and_stateless_windows(tmp_path):
    reg = str(tmp_path / "reg")
    registry.register(_spec(stage="V1"), reg, lambda ck, m: "h", lineage=lambda ck: [])
    with pytest.raises(F.FeedbackError, match="not scored"):
        F.closed("w1", reg, str(tmp_path), now_ns=AFTER)
    registry.claim_scoring("w1", reg)
    with pytest.raises(F.FeedbackError, match="still open"):
        F.closed("w1", reg, str(tmp_path), now_ns=T0 + 1800 * S)
    with pytest.raises(F.FeedbackError, match="no shadow report"):
        F.closed("w1", reg, str(tmp_path), now_ns=AFTER)
    os.makedirs(tmp_path / "w1")
    (tmp_path / "w1" / "report.json").write_text(json.dumps({"lanes": []}))
    with pytest.raises(F.FeedbackError, match="no market states"):
        F.closed("w1", reg, str(tmp_path), now_ns=AFTER)
    with pytest.raises(F.FeedbackError, match="not registered"):
        F.closed("w9", reg, str(tmp_path), now_ns=AFTER)
    registry.register(_spec("w0", stage="V0"), reg, lambda ck, m: "h", lineage=lambda ck: [])
    registry.claim_scoring("w0", reg)
    with pytest.raises(F.FeedbackError, match="V0"):
        F.closed("w0", reg, str(tmp_path), now_ns=AFTER)


def test_cap_must_leave_most_of_the_curriculum():
    for bad in (0.0, 1.0, 1.5):
        with pytest.raises(ValueError):
            F.settings({"cap": bad})
    with pytest.raises(KeyError):
        F.settings({"nope": 1})


# --------------------------------------------------------------------------- gaps


def _report(lanes, share):
    return {"states": {"share": share, "lanes": lanes, "intervals": {}}}


def test_state_gaps_on_known_numbers():
    doc = {
        "candidates": [
            {"name": "a", "sim_score": 0.0512},  # 1e-4 per step over 512 steps
            {"name": "b", "sim_score": 0.0512},
            {"name": "c", "sim_score": None},  # no simulated score: no gap
        ]
    }
    lanes = {
        "a|conservative": {
            "quiet": {"return": 0.2, "decisions": 1000, "blocks": 2},  # 2e-4: above sim
            "volatile": {"return": -0.1, "decisions": 1000, "blocks": 2},  # short
        },
        "b|conservative": {
            "quiet": {"return": 0.0, "decisions": 1000, "blocks": 2},  # short by 1e-4
            "volatile": {"return": -0.2, "decisions": 1000, "blocks": 2},  # short
        },
        "a|optimistic": {"volatile": {"return": 1.0, "decisions": 1000, "blocks": 2}},
        "c|conservative": {"volatile": {"return": -1.0, "decisions": 1000, "blocks": 2}},
    }
    g = F.state_gaps(_report(lanes, {"quiet": 0.5, "volatile": 0.5}), doc)
    assert set(g["volatile"]["candidates"]) == {"a", "b"}
    assert g["volatile"]["candidates"]["a"]["gap"] == pytest.approx(1e-4 + 1e-4)
    assert g["volatile"]["share_short"] == 1.0 and g["volatile"]["short"]
    assert g["quiet"]["share_short"] == 0.5
    assert g["quiet"]["mean_gap"] == pytest.approx(0.0, abs=1e-12)
    assert not g["quiet"]["short"]  # half short, but the mean gap is not above 0
    # Too few decisions in the state: never short.
    assert not F.state_gaps(_report(lanes, {"volatile": 1}), doc, {"min_decisions": 5000})[
        "volatile"
    ]["short"]


# --------------------------------------------------------------------------- regimes


def _stub_fit(params):
    seen = []

    def fitter(target, fit_cfg, workers):
        seen.append(target)
        return {"regime": R.make(params), "distance": 0.5}

    return fitter, seen


def _short_everywhere(rep, doc):
    g = F.state_gaps(rep, doc, {"min_decisions": 1, "min_short_share": 0.0, "min_gap": -1.0})
    assert all(v["short"] for v in g.values())
    return g


def test_the_recording_is_cut_to_the_states_intervals(tmp_path):
    rec, reg, out, doc, rep = _shadow(tmp_path)
    cfg = F.settings()
    total = 0
    for state, runs in rep["states"]["intervals"].items():
        series = F.state_series(rec, doc, rep, state, cfg, reg)
        n = sum(len(s) for s in series.values())
        span_s = sum(b - a for a, b in runs) / S
        assert abs(n - span_s) <= 2 * len(runs) + 1  # one sample a second, inside the runs
        total += n
    assert abs(total - 600) <= 2 * rep["states"]["blocks"]


def test_a_regime_per_short_state_tagged_and_named(tmp_path):
    rec, reg, out, doc, rep = _shadow(tmp_path)
    gaps = _short_everywhere(rep, doc)
    fitter, seen = _stub_fit({"noise_traders.arrival_prob": 0.7})
    made, skipped = F.regimes_for(gaps, rep, doc, rec, fitter=fitter, registry_dir=reg)
    assert len(made) == len(gaps) == len(seen) and not skipped
    for r in made:
        assert r["name"].startswith("fb_") and F.is_feedback(r)
        assert r["window"] == "w1" and r["state"] in gaps and r["fit_distance"] == 0.5
        assert r["params"] == {"noise_traders.arrival_prob": 0.7}
    # A state with no recorded book (the recording is elsewhere) is skipped, not fitted.
    made, skipped = F.regimes_for(gaps, rep, doc, str(tmp_path / "empty"), fitter=fitter)
    assert not made and set(skipped) == set(gaps)


def test_one_tiny_real_fit_makes_a_valid_regime(tmp_path):
    pytest.importorskip("cma")
    rec, reg, out, doc, rep = _shadow(tmp_path)
    gaps = _short_everywhere(rep, doc)
    one = dict([next(iter(sorted(gaps.items())))])
    cfg = {"fit": {"evals": 4, "popsize": 2, "episodes": 1, "steps": 40}}
    made, _ = F.regimes_for(one, rep, doc, rec, cfg, registry_dir=reg)
    assert len(made) == 1 and made[0]["fit_distance"] is not None
    env = R.env_overrides(made[0])  # a market gym-CDA's exogenous group accepts
    assert env["exogenous"]["enabled"] and env["terminal_valuation"] == "settlement"


def test_the_feedback_file_refuses_a_window_twice(tmp_path):
    doc = _spec(stage="V1")
    gaps = {"quiet": {"share": 1, "share_short": 1, "mean_gap": 1e-4, "decisions": 9, "short": 1}}
    reg = dict(R.make({"noise_traders.arrival_prob": 0.7}), name="fb_x", source=F.SOURCE, gap=1)
    fb = F.add_window(F.empty(), doc, gaps, [reg], {})
    path = str(tmp_path / "fb.json")
    F.write(fb, path)
    back = F.load(path)
    assert F.windows(back) == ["w1"] and [r["name"] for r in back["regimes"]] == ["fb_x"]
    with pytest.raises(F.FeedbackError):
        F.add_window(back, doc, gaps, [reg], {})
    assert F.load(str(tmp_path / "missing.json")) == F.empty()


def test_capped_weights():
    entries = [
        dict(R.base(), weight=0.25),
        dict(R.make({"fundamental.jump_prob": 0.01}), weight=0.75),
    ]
    fed = [{"name": "fb_a", "params": {}, "gap": 3.0}, {"name": "fb_b", "params": {}, "gap": 1.0}]
    out = F.capped(entries, fed, 0.25)
    w = {e["name"]: e["weight"] for e in out}
    assert sum(w.values()) == pytest.approx(1.0)
    assert w["fb_a"] == pytest.approx(0.25 * 0.75) and w["fb_b"] == pytest.approx(0.25 * 0.25)
    assert w[R.BASE_NAME] == pytest.approx(0.25 * 0.75)
    zero = F.capped(entries, [dict(f, gap=0.0) for f in fed], 0.2)
    assert [e["weight"] for e in zero[2:]] == pytest.approx([0.1, 0.1])
    assert F.capped(entries, [], 0.25) == entries


# --------------------------------------------------------------------------- Phase 2's feedback arm


def _feedback_file(tmp_path, regs, window="w1"):
    path = str(tmp_path / "feedback.json")
    fb = F.add_window(F.empty(), _spec(window, stage="V1"), {}, regs, {})
    F.write(fb, path)
    return path


def _fb_regime(params, gap):
    reg = R.make(params)
    return dict(reg, name="fb_" + reg["name"][1:], source=F.SOURCE, gap=gap)


def test_the_feedback_arm_needs_a_file_and_starts_capped(tmp_path):
    with pytest.raises(ValueError, match="feedback"):
        phase2.initial_state("feedback", phase2.settings())
    a = _fb_regime({"fundamental.jump_prob": 0.02}, 2.0)
    path = _feedback_file(tmp_path, [a])
    st = phase2.initial_state("feedback", phase2.settings({"feedback": path}))
    w = {r["name"]: r["weight"] for r in st["regimes"]}
    assert w == {R.BASE_NAME: pytest.approx(0.75), a["name"]: pytest.approx(0.25)}
    assert st["feedback_windows"] == ["w1"]
    # The other arms ignore the file entirely.
    plain = phase2.initial_state("curriculum", phase2.settings({"feedback": path}))
    assert plain == ST.initial("curriculum") and "feedback_windows" not in plain
    assert "feedback" not in phase2.DEFAULT_ARMS and "feedback" in phase2.ARMS


def test_the_regime_step_keeps_learnable_feedback_regimes_under_the_cap(monkeypatch, tmp_path):
    from test_phase2 import _fake_measure

    good = _fb_regime({"fundamental.jump_prob": 0.02}, 2.0)
    solved = _fb_regime({"fundamental.jump_prob": 0.03}, 5.0)
    table = {
        good["name"]: {"agent": 0.0, "oracle": 0.02},  # learnable: kept
        solved["name"]: {"agent": 0.02, "oracle": 0.02},  # no regret: dropped
    }
    monkeypatch.setattr(phase2, "measure_regimes", _fake_measure(table))
    cfg = phase2.settings({"feedback_cap": 0.2})
    st = phase2.initial_state("curriculum", cfg)
    rec = phase2.regime_step(
        st, {"kind": "idle"}, cfg, {}, np.random.default_rng(0), 1, [good, solved]
    )
    assert rec["feedback"] == [good["name"], solved["name"]]
    assert rec["feedback_kept"] == [good["name"]]
    w = {r["name"]: r["weight"] for r in st["regimes"]}
    assert w[good["name"]] == pytest.approx(0.2) and solved["name"] not in w
    assert sum(w.values()) == pytest.approx(1.0)
    # Next generation: the feedback regime is measured again, not mutated as buffer.
    table[good["name"]] = {"agent": 0.02, "oracle": 0.02}
    rec = phase2.regime_step(st, {"kind": "idle"}, cfg, {}, np.random.default_rng(1), 1, [good])
    assert rec["feedback_kept"] == [] and all(not F.is_feedback(r) for r in st["regimes"])
    assert sum(r["weight"] for r in st["regimes"]) == pytest.approx(1.0)


def test_after_generation_records_the_fed_windows(monkeypatch, tmp_path):
    from test_phase2 import _fake_measure

    a = _fb_regime({"fundamental.jump_prob": 0.02}, 2.0)
    path = _feedback_file(tmp_path, [a])
    cfg = phase2.settings({"feedback": path})
    st = phase2.initial_state("feedback", cfg)
    monkeypatch.setattr(phase2.meta, "extend_payoffs", lambda s, new, *a, **k: s["payoffs"])
    monkeypatch.setattr(phase2.meta, "solve", lambda p: [{"member": "league", "weight": 1.0}])
    monkeypatch.setattr(phase2, "measure_regimes", _fake_measure({}))
    st["feedback_windows"] = ["w0"]
    rec = phase2.after_generation(
        st, "feedback", str(tmp_path), 0, cfg, {}, 1, np.random.default_rng(0)
    )
    assert rec["regimes"]["feedback"] == [a["name"]]
    assert st["feedback_windows"] == ["w0", "w1"]


def test_the_report_compares_feedback_with_its_control():
    rows = []
    for arm, base in (("fixed", 0.0), ("curriculum", 0.01), ("feedback", 0.02)):
        for seed in range(4):
            rows.append(
                {
                    "arm": arm,
                    "seed": seed,
                    "generation": 5,
                    "module": "policy_0",
                    "status": "ok",
                    "score": base + 0.001 * seed,
                }
            )
    rep = phase2.report(rows)
    t = rep["tests"]["feedback-curriculum"]
    assert t["diff"]["mean"] == pytest.approx(0.01) and t["wins"] == 4
    assert "feedback-fixed" not in rep["tests"]


# --------------------------------------------------------------------------- fresh windows


def test_registration_refuses_a_fed_or_overlapping_window(tmp_path):
    reg = str(tmp_path / "reg")
    run = tmp_path / "runs" / "feedback" / "seed0"
    ckpt = run / "population" / "gen3"
    ckpt.mkdir(parents=True)
    st = ST.initial("feedback")
    st["feedback_windows"] = ["w1"]
    ST.write(st, str(run / phase2.STATE_FILE))
    assert F.fed_windows(str(ckpt)) == ["w1"]
    assert F.fed_windows(str(tmp_path)) == []
    hasher = lambda ck, m: "h"  # noqa: E731
    registry.register(_spec("w1", stage="V1", candidates=[]), reg, hasher)
    cand = [{"name": "feedback/seed0/gen3:policy_0", "checkpoint": str(ckpt), "module_id": "p"}]
    with pytest.raises(registry.RegistryError, match="trained on window 'w1'"):
        registry.register(dict(_spec("w1b", stage="V1"), candidates=cand), reg, hasher)
    later = {"start_utc": "2026-01-01T00:30:00Z", "candidates": cand}
    with pytest.raises(registry.RegistryError, match="overlaps"):
        registry.register(dict(_spec("w2", stage="V1"), **later), reg, hasher)
    # Same span on another feed, or a later span on this one: fresh data.
    registry.register(dict(_spec("w3", stage="V1", feed="kraken:TEST"), **later), reg, hasher)
    fresh = {"start_utc": "2026-01-02T00:00:00Z", "candidates": cand}
    registry.register(dict(_spec("w4", stage="V1"), **fresh), reg, hasher)
    # A field on the candidate counts as well as its run's state.
    named = [{"name": "x", "module_id": "p", "feedback_windows": ["w5"]}]
    with pytest.raises(registry.RegistryError):
        registry.register(dict(_spec("w5", stage="V1"), candidates=named), reg, hasher)


# --------------------------------------------------------------------------- the gate (RQ11)


def _gate_window(window, start, margins, sims, feed="binance:TEST"):
    doc = {"window": window, "feed": feed, "start_utc": start, "hours": 1, "candidates": []}
    judged = {}
    for i, (arm, m) in enumerate(margins):
        name = f"{arm}/seed{i}/gen5:policy_0"
        doc["candidates"].append({"name": name, "sim_score": sims[i]})
        judged[name] = {"conservative": {"return": m, "margin": m}}
    return doc, {"judgement": {"candidates": judged}}


def test_gate_on_known_numbers():
    sims = [0.01, 0.02, 0.03, 0.01, 0.02, 0.03]
    pairs = []
    for w in range(3):
        fb = [("feedback", 0.001 * w + 0.001 * k) for k in range(3)]  # rises 0.001 per window
        ctl = [("curriculum", -0.001 * k) for k in range(3)]  # flat, and ranked backwards
        pairs.append(_gate_window(f"w{w}", f"2026-01-0{w + 1}T00:00:00Z", fb + ctl, sims))
    pairs.reverse()  # time order comes from the windows, not the argument order
    rep = phase6b.gate(pairs)["binance:TEST"]
    fa, ca = rep["arms"]["feedback"], rep["arms"]["curriculum"]
    assert [w["window"] for w in rep["windows"]] == ["w0", "w1", "w2"]
    assert fa["margin_slope"] == pytest.approx(0.001) and ca["margin_slope"] == pytest.approx(0)
    assert fa["rank_correlation"] == [1.0, 1.0, 1.0] and ca["rank_correlation"] == [-1.0] * 3
    assert rep["faster"] == {"margin": True, "rank_correlation": False}
    assert rep["paired_margin"]["mean"] == pytest.approx(0.002 + 0.001)
    assert "RQ11" in phase6b.render_gate(phase6b.gate(pairs))


def test_power_on_known_numbers():
    # z(0.95) + z(0.8) = 2.486; (2.486 x 1 / 1)^2 = 6.18 -> 7 windows.
    assert phase6b.windows_needed(1.0, 1.0) == 7
    assert phase6b.windows_needed(1.0, 0.5) == 25
    with pytest.raises(ValueError):
        phase6b.windows_needed(0.0, 1.0)


# --------------------------------------------------------------------------- command line


def test_command_line_gaps_build_gate(tmp_path, monkeypatch, capsys):
    rec, reg, out, doc, rep = _shadow(tmp_path)
    monkeypatch.setattr(F.time, "time_ns", lambda: AFTER)
    # `build` feeds L1, which the sanity gate closes; this test checks the pipeline on toy data.
    monkeypatch.setenv("CDA_RSI_SANITY_GATE_OVERRIDE", "test: toy pipeline")
    monkeypatch.setenv("CDA_RSI_SANITY_GATE_LOG", str(tmp_path / "overrides.jsonl"))
    base = ["--registry", reg]
    assert phase6b.main(base + ["gaps", "--window", "w1", "--reports", out]) == 0
    assert "Live feedback: window w1" in capsys.readouterr().out
    fitter, _ = _stub_fit({"noise_traders.arrival_prob": 0.7})
    monkeypatch.setattr(F, "default_fitter", fitter)
    path = str(tmp_path / "fb.json")
    args = ["build", "--window", "w1", "--reports", out, "--recording", rec, "--feedback", path]
    loose = ["--set", "min_decisions=1", "--set", "min_short_share=0.0", "--set", "min_gap=-1"]
    assert phase6b.main(base + args + loose + ["--set", "fit.evals=4"]) == 0
    fb = F.load(path)
    assert F.windows(fb) == ["w1"] and fb["regimes"]
    with pytest.raises(SystemExit, match="already fed back"):
        phase6b.main(base + args + loose)
    gate_out = str(tmp_path / "gate")
    assert (
        phase6b.main(base + ["gate", "--reports", out, "--windows", "w1", "--out", gate_out]) == 0
    )
    assert os.path.exists(os.path.join(gate_out, phase6b.GATE_MD))
    assert phase6b.main(["power", "--sd", "1", "--effect", "1"]) == 0
    assert capsys.readouterr().out.strip().endswith("7")
