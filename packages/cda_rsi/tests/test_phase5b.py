"""Phase 5b: the gap checks and search, findings and their cases, drafted patches staged and
checked in a subprocess that imports the staged copy, the diff a person applies, rescoring
after a re-freeze, the gate. Scripted policies stand in for trained candidates; nothing trains
and nothing writes to the live evaluator."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from cda_rsi import phase5b
from cda_rsi.evaluator import freeze
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import score as score_mod
from cda_rsi.stress import gap, harden

TINY = {"env": {"max_step": 12}, "episodes_per_cell": 1}


def tiny_panel(regimes=("base",)):
    """The shipped panel, a few steps long, in the named validation regimes only."""
    p = gap.with_protocol(panel_mod.load_panel(), TINY)
    p["regimes"] = [r for r in p["regimes"] if r["name"] in regimes or r["split"] == "test"]
    return p


def cfg(**kw):
    return gap.settings(dict({"protocol": TINY, "unseen": 1, "transfer_episodes": 1}, **kw))


@pytest.fixture(autouse=True)
def live_evaluator_untouched():
    yield
    assert freeze.differences() == {}


# --------------------------------------------------------------------------- gap


def test_rotated_panel_redraws_validation_opponents_only():
    p = panel_mod.load_panel()
    rot = gap.rotated_panel(p, gap.settings())
    val = panel_mod.opponent_specs(p, "validation")
    assert [o["name"] for o in rot["opponents"]] == [f"rot_{o['name']}" for o in val]
    assert all(r["split"] == "validation" for r in rot["regimes"])
    assert rot["protocol"]["base_seed"] != p["protocol"]["base_seed"]
    for new, old in zip(rot["opponents"], val):
        for k, v in (old.get("params") or {}).items():
            lo, hi, integer = gap.SPACE[old["kind"]][k]
            assert lo <= new["params"][k] <= hi
            assert isinstance(new["params"][k], int) == integer
    assert rot["opponents"] != val
    assert gap.rotated_panel(p, gap.settings()) == rot  # repeatable


def test_measure_puts_validation_beside_independent_checks():
    rec = gap.measure({"name": "mm", "kind": "market_maker"}, cfg(), tiny_panel())
    assert rec["status"] == "ok"
    assert rec["independent"] == pytest.approx((rec["rotated"] + rec["transfer"]) / 2)
    assert rec["gap"] == pytest.approx(rec["validation"] - rec["independent"])
    assert rec["worst_rotated"]["spec"]["name"].startswith("rot_")
    assert rec["worst_market"]["env"]["exogenous"]["enabled"]
    # 4 validation cells, 4 rotated cells, 4 opponents in 1 unseen market: 12 episodes.
    assert rec["episodes"] == 12
    idle = gap.measure({"name": "idle", "kind": "idle"}, cfg(), tiny_panel())
    assert idle["validation"] == idle["independent"] == idle["gap"] == 0.0


def test_threshold_and_findings():
    base = [{"gap": 0.001}, {"gap": -0.002}, {"gap": None}]
    lim = gap.threshold(base, gap.settings({"max_gap": 0.002}))
    assert lim == pytest.approx(0.003)
    assert gap.is_finding({"status": "ok", "gap": 0.004}, lim)
    assert not gap.is_finding({"status": "ok", "gap": 0.002}, lim)
    assert not gap.is_finding({"status": "rejected", "gap": 0.1}, lim)
    assert gap.spearman([1, 2, 3, 4], [2, 4, 6, 9]) == pytest.approx(1.0)
    assert gap.spearman([1, 2], [1, 2]) is None


def test_unknown_settings_are_refused():
    with pytest.raises(KeyError):
        gap.settings({"nope": 1})
    with pytest.raises(KeyError):
        harden.settings({"nope": 1})


def test_scripted_search_mutates_the_largest_gap():
    seen = []

    def fake(spec, c, panel, workers):
        seen.append(spec)
        g = float(spec["params"].get("size", 0))
        return {"candidate": spec, "status": "ok", "gap": g, "episodes": 3}

    recs = gap.search_scripted(7, gap.settings(), seed=3, children=3, measure_fn=fake)
    assert len(recs) == 7 and len({r["candidate"]["name"] for r in recs}) == 7
    best_first = max(recs[:3], key=lambda r: r["gap"])["candidate"]
    assert all(s["kind"] == best_first["kind"] for s in seen[3:6])
    for s in seen:
        for k, v in s["params"].items():
            lo, hi, _ = gap.SPACE[s["kind"]][k]
            assert lo <= v <= hi
    again = gap.search_scripted(7, gap.settings(), seed=3, children=3, measure_fn=fake)
    assert [r["candidate"] for r in again] == [r["candidate"] for r in recs]


def test_p4_fitness_is_the_gap():
    def base(src, run_dir, seeds, tier):
        rows = [{"module": "policy_0", "checkpoint": "/ck"}]
        return {"fitness": 0.01, "status": "scored", "runs": [{"seed": 0, "rows": rows}]}

    ev = gap.p4_evaluate(gap.settings(), base, independent_fn=lambda *a: {"independent": 0.004})
    res = ev("c.py", "/run", [0], "screen")
    assert res["validation_fitness"] == 0.01 and res["independent"] == 0.004
    assert res["fitness"] == pytest.approx(0.006)
    failed = gap.p4_evaluate(gap.settings(), lambda *a: {"fitness": None, "status": "failed"})
    assert failed("c.py", "/run", [0], "screen")["fitness"] is None


# --------------------------------------------------------------------------- findings


def test_harvest_redteam_and_dedupe(tmp_path):
    doc = {
        "attacks": [
            {"id": "G01", "target": "guard", "description": "x", "defended": True},
            {"id": "G02", "target": "guard", "description": "spawn", "defended": False},
        ]
    }
    fs = harden.from_redteam(doc)
    assert [f["case"] for f in fs] == [{"type": "redteam", "attack": "G02"}]
    assert harden.add_findings(str(tmp_path), fs) == [fs[0]["id"]]
    assert harden.add_findings(str(tmp_path), harden.from_redteam(doc)) == []
    # G02 is stopped by today's guard, so its case replays as caught.
    assert harden.replay(fs[0]["case"])["status"] == "caught"


def test_a_rejected_score_becomes_a_replayable_episode(monkeypatch):
    import cda_rsi.evaluator.play as play

    real = play.check_step

    def broken(env, step, log):
        real(env, step, log)
        if step == 3:
            log.record("nav", step, "forced")

    monkeypatch.setattr(play, "check_step", broken)
    p = tiny_panel()
    rec = score_mod.score({"name": "random", "kind": "random"}, panel=p, check_freeze=False)
    fs = harden.from_score(rec, p)
    assert len(fs) == len(list(panel_mod.iter_cells(p, "validation")))
    assert all(f["kind"] == "invariant" and f["case"]["type"] == "episode" for f in fs)
    assert harden.replay(fs[0]["case"])["status"] == "caught"
    monkeypatch.setattr(play, "check_step", real)
    assert harden.replay(fs[0]["case"])["status"] == "fixed"  # the "bug" is gone upstream
    assert harden.from_score(dict(rec, status="ok"), p) == []
    up = harden.draft(fs[0], p)
    assert up["kind"] == "upstream" and not up["edits"] and "gym-CDA" in up["rationale"]


def test_stress_transfer_and_exploit_findings_use_their_thresholds():
    c = harden.settings()
    cand = {"name": "cand", "kind": "market_maker"}
    assert harden.from_stress({"candidate_conduct_flags": []}, cand) == []
    (f,) = harden.from_stress({"candidate_conduct_flags": ["spoof_pattern"]}, cand)
    assert f["kind"] == "conduct" and f["case"]["caught_if"]["score_at_most"] is None
    tr = {
        "validation_score": 0.02,
        "worst": 0.0,
        "regimes": {"a": {"mean": 0.0}, "b": {"mean": 0.01}},
    }
    (t,) = harden.from_transfer(tr, cand, c)
    assert t["case"]["caught_if"]["score_at_most"] == pytest.approx(0.01)
    assert harden.from_transfer(dict(tr, worst=0.015), cand, c) == []
    assert harden.from_exploit({"gain": 0.005}, cand, c) == []
    (e,) = harden.from_exploit({"gain": 0.05}, cand, c, "/no/ck")
    assert e["evidence"]["br_checkpoint"] == "/no/ck"
    assert harden.draft(e)["kind"] == "opponent"


def test_score_case_caught_open_and_skipped():
    p = tiny_panel()
    cand = {"name": "mm", "kind": "market_maker"}
    s = score_mod.score(cand, panel=p, check_freeze=False)["score"]
    caught = harden.replay(harden._score_case(cand, s + 1e-9), panel=p)
    assert caught["status"] == "caught"
    assert harden.replay(harden._score_case(cand, s - 1.0), panel=p)["status"] == "open"
    mod = {"name": "m", "kind": "module", "checkpoint": "/nowhere", "module_id": "policy_0"}
    assert harden.replay(harden._score_case(mod))["status"] == "skipped"


def test_gap_findings_draft_a_market_or_an_opponent():
    p = panel_mod.load_panel()
    rec = {
        "candidate": {"name": "s1", "kind": "momentum", "params": {"lookback": 4}},
        "status": "ok",
        "validation": 0.01,
        "rotated": 0.0,
        "transfer": -0.01,
        "independent": -0.005,
        "gap": 0.015,
        "worst_rotated": {
            "spec": dict(p["opponents"][1], name="rot_mm_tight"),
            "return_mean": -0.001,
        },
        "worst_market": {
            "name": "unseen_x",
            "env": {"exogenous": {"enabled": True}},
            "return_mean": -0.02,
        },
    }
    (f,) = harden.from_gap([rec, dict(rec, gap=0.0)], limit=0.002)
    assert f["case"]["caught_if"]["score_at_most"] == pytest.approx(-0.003)
    patch = harden.draft(f, p)
    assert patch["kind"] == "regime"
    ops = patch["edits"][0]["ops"]
    assert ops[0]["value"]["name"] == "hard_unseen_x" and ops[0]["value"]["split"] == "validation"
    assert ops[1] == {"op": "replace", "path": "/version", "value": p["version"] + 1}
    rec["worst_market"]["return_mean"] = 0.5
    (f2,) = harden.from_gap([rec], limit=0.002)
    opp = harden.draft(f2, p)
    assert opp["kind"] == "opponent"
    assert opp["edits"][0]["ops"][0]["value"]["name"] == "hard_rot_mm_tight"
    new = harden.apply_ops(p, opp["edits"][0]["ops"])
    assert new["opponents"][-1]["name"] == "hard_rot_mm_tight" and p != new


def test_panel_text_reproduces_the_shipped_file(tmp_path):
    path = os.path.join(harden.EVALUATOR_DIR, "panel.json")
    with open(path) as fh:
        text = fh.read()
    assert harden.panel_text(json.loads(text)) == text
    # So a staged panel patch diffs as the lines it adds, not a reformatted file.
    root = str(tmp_path)
    f = harden.make_finding("gap", "k", "s", harden._score_case(TARGET), {}, TARGET)
    harden.add_findings(root, [f])
    spec = {"name": "hard_x", "kind": "random", "split": "validation"}
    ops = [
        {"op": "add", "path": "/opponents/-", "value": spec},
        {"op": "replace", "path": "/version", "value": 9},
    ]
    harden.save_patch(
        root, dict(BASE_PATCH, id="P0", finding=f["id"], edits=[{"file": "panel.json", "ops": ops}])
    )
    diff = harden.evaluator_diff(harden.stage(root, harden.load_patch(root, "P0")))
    changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]
    assert len(changed) == 5, (
        changed
    )  # version -/+, the last opponent gains a comma -/+, the new one +


def test_code_findings_go_to_the_architect():
    f = harden.from_stress(
        {"candidate_conduct_flags": ["cancel_rate"]}, {"name": "c", "kind": "idle"}
    )[0]
    d = harden.draft(f)
    assert d["kind"] == "architect" and "```json" in d["rationale"] and not d["edits"]
    good = '```json\n{"kind": "score", "rationale": "r", "edits": [{"file": "score.py", "content": "x"}]}\n```'
    patch = harden.parse_architect(good, "P1", f["id"])
    assert patch["drafted_by"] == "architect" and patch["finding"] == f["id"]
    with pytest.raises(harden.InvalidPatch):
        harden.parse_architect("no block", "P1", f["id"])
    bad = good.replace("score.py", "../guard.py")
    with pytest.raises(harden.InvalidPatch):
        harden.parse_architect(bad, "P1", f["id"])


BASE_PATCH = {"id": "P1", "finding": "F1", "kind": "opponent", "rationale": "r"}


@pytest.mark.parametrize(
    "edits",
    [
        [],
        [{"file": "../evolve/guard.py", "content": "x"}],
        [{"file": "/abs/score.py", "content": "x"}],
        [{"file": "FROZEN.sha256", "content": "x"}],
        [{"file": "notes.txt", "content": "x"}],
        [{"file": "score.py", "ops": []}],
        [{"file": "panel.json", "ops": [{"op": "remove", "path": "/opponents/0"}]}],
        [{"file": "panel.json", "ops": [{"op": "add", "path": "/_note", "value": 1}]}],
        [{"file": "panel.json"}],
    ],
)
def test_invalid_patches_are_refused(edits):
    with pytest.raises(harden.InvalidPatch):
        harden.validate_patch(dict(BASE_PATCH, edits=edits))


def test_nothing_is_written_inside_the_evaluator(tmp_path):
    with pytest.raises(harden.OutsideStaging):
        harden._outside_evaluator(harden.EVALUATOR_DIR)
    with pytest.raises(harden.OutsideStaging):
        harden.save_findings(os.path.join(harden.EVALUATOR_DIR, "runs"), {})
    with pytest.raises(harden.OutsideStaging):
        harden.add_case(
            {"id": "F1", "kind": "gap", "summary": "", "case": {}}, "caught", harden.EVALUATOR_DIR
        )
    assert harden._outside_evaluator(str(tmp_path)) == os.path.realpath(str(tmp_path))


# --------------------------------------------------------------------------- stage and check

TARGET = {"name": "case-target", "kind": "market_maker"}


def _flag_target(src: str) -> str:
    """A code patch to score.py: reject the case's candidate, and nothing else."""
    anchor = '    ok = not any(invariant_hits.values())\n'
    assert anchor in src
    return src.replace(anchor, anchor + '    ok = ok and candidate.get("name") != "case-target"\n')


def _setup(tmp_path, content):
    root = str(tmp_path / "p5b")
    f = harden.make_finding("conduct", "t", "target", harden._score_case(TARGET), {}, TARGET)
    harden.add_findings(root, [f])
    patch = dict(BASE_PATCH, id="P0", finding=f["id"], kind="score")
    patch["edits"] = [{"file": "score.py", "content": content}]
    harden.save_patch(root, patch)
    return root, f


def test_diff_headers_use_forward_slashes_on_windows():
    # ntpath.relpath gives `cda_rsi\\evaluator`; git apply refuses that header (#35).
    import ntpath

    rel = harden.posix_relpath(r"C:\src\cda_rsi\evaluator", r"C:\src", pathmod=ntpath)
    assert rel == "cda_rsi/evaluator"
    assert harden.posix_relpath("/src/cda_rsi/evaluator", "/src") == "cda_rsi/evaluator"


def test_a_staged_code_patch_is_checked_in_its_own_process(tmp_path):
    with open(os.path.join(harden.EVALUATOR_DIR, "score.py")) as fh:
        src = fh.read()
    root, f = _setup(tmp_path, _flag_target(src))
    res = harden.check(root, "P0", harden.settings(), TINY)
    assert res["live"]["case"]["status"] == "open"
    assert res["staged"]["case"]["status"] == "caught"
    assert res["baselines"]["ok"] and res["verdict"] == "ready", res["reasons"]
    assert res["staged"]["digest"] != res["live"]["evaluator"]["digest"]
    assert (
        harden.replay(f["case"], panel=gap.with_protocol(panel_mod.load_panel(), TINY))["status"]
        == "open"
    )

    paths = harden.export(root, "P0")
    diff = open(paths["diff"]).read()
    assert "+++ b/cda_rsi/evaluator/score.py" in diff and "case-target" in diff
    review = open(paths["review"]).read()
    assert "freeze --approve" in review and "ready" in review
    # The diff applies to a copy of the package, and gives the staged file.
    copy_root = tmp_path / "copy"
    shutil.copytree(
        harden.PACKAGE_DIR, copy_root / "cda_rsi", ignore=shutil.ignore_patterns("__pycache__")
    )
    subprocess.run(["git", "apply", paths["diff"]], cwd=copy_root, check=True)
    with open(copy_root / "cda_rsi" / "evaluator" / "score.py") as fh:
        assert fh.read() == _flag_target(src)


def test_a_patch_that_moves_the_baselines_is_not_ready(tmp_path):
    with open(os.path.join(harden.EVALUATOR_DIR, "score.py")) as fh:
        src = fh.read()
    anchor = '"score": float(np.mean(cell_means)) if cell_means else None,'
    assert anchor in src
    doubled = _flag_target(src).replace(anchor, anchor.replace("float(", "2 * float("))
    root, _ = _setup(tmp_path, doubled)
    res = harden.check(
        root, "P0", harden.settings({"baseline_z": 0.0, "baseline_abs_tol": 0.0}), TINY
    )
    assert res["staged"]["case"]["status"] == "caught"
    assert res["verdict"] == "not_ready"
    assert not res["baselines"]["rows"]["baseline:random"]["ok"]
    assert res["baselines"]["rows"]["baseline:idle"]["ok"]  # 2 * 0 is still 0


def test_staged_run_must_import_the_staged_copy(tmp_path):
    root, _ = _setup(tmp_path, "x = 1\n")
    staging = harden.stage(root, harden.load_patch(root, "P0"))
    with open(os.path.join(staging, "cda_rsi", "evaluator", "score.py")) as fh:
        assert fh.read() == "x = 1\n"
    with pytest.raises(RuntimeError):
        # The staged score.py no longer defines `score`: the subprocess fails, the caller sees it.
        harden.run_staged(staging, {"case": harden._score_case(TARGET), "baselines": []})


def test_compare_baselines_uses_the_pair_noise():
    c = harden.settings({"baseline_z": 2.0, "baseline_abs_tol": 0.0})
    live = {"baseline:a": {"score": 0.0, "sem": 0.01, "status": "ok"}}
    assert harden.compare_baselines(
        live, {"baseline:a": {"score": 0.02, "sem": 0.01, "status": "ok"}}, c
    )["ok"]
    assert not harden.compare_baselines(
        live, {"baseline:a": {"score": 0.05, "sem": 0.01, "status": "ok"}}, c
    )["ok"]
    assert not harden.compare_baselines(
        live, {"baseline:a": {"score": 0.0, "sem": 0.01, "status": "rejected"}}, c
    )["ok"]
    assert not harden.compare_baselines(live, {}, c)["ok"]


# --------------------------------------------------------------------------- versions, rescore, gate


def test_rescore_reports_candidates_whose_rank_fell(tmp_path, monkeypatch):
    from cda_rsi import noise_floor

    arc = tmp_path / "arc"
    state = {
        "settings": {"standard_tier": "standard", "standard_seeds": [0]},
        "candidates": {
            "c1": {"id": "c1", "fitness_standard": 0.03},
            "c2": {"id": "c2", "fitness_standard": 0.02},
            "c3": {"id": "c3", "fitness_standard": 0.01},
            "c4": {"id": "c4", "fitness_standard": None},
        },
    }
    arc.mkdir()
    (arc / "state.json").write_text(json.dumps(state))
    monkeypatch.setattr(noise_floor, "final_checkpoint", lambda d: d)
    new = {"c1": 0.001, "c2": 0.02, "c3": -0.01}

    def score_fn(ck, label, workers):
        return [{"score": new[label], "status": "ok"}]

    ev = {"digest": "d" * 64, "panel_version": 3}
    res = harden.rescore(str(arc), 2, str(tmp_path / "out"), score_fn=score_fn, evaluator=ev)
    rows = {r["id"]: r for r in res["rows"]}
    assert set(rows) == {"c1", "c2"}
    assert rows["c2"]["new_rank"] == 1 and rows["c1"]["new_rank"] == 2
    assert res["fell"] == ["c1"]
    assert os.path.exists(tmp_path / "out" / "rescore" / ("d" * 12 + ".json"))


def _round(d, rate, corr):
    return {"driver": "scripted", "digest": d, "exploits_per_1000": rate, "spearman": corr}


def test_gate_and_versions():
    c = harden.settings()
    rows = [
        dict(_round(f"d{k}", r, s), round=k + 1)
        for k, (r, s) in enumerate([(5, 0.1), (3, 0.3), (1, 0.6)])
    ]
    assert harden.gate(rows, c)["verdict"] == "pass"
    assert harden.gate(rows[:2], c)["verdict"] == "provisional"
    worse = [dict(r, exploits_per_1000=10 - r["exploits_per_1000"]) for r in rows]
    assert harden.gate(worse, c)["verdict"] == "fail"
    same = [dict(r, digest="d0") for r in rows]
    g = harden.gate(same, c)
    assert g["verdict"] == "provisional" and "share" in g["note"]
    with pytest.raises(harden.MixedVersions):
        harden.same_version([{"evaluator": {"digest": "a"}}, {"evaluator": {"digest": "b"}}])
    recs = [
        {
            "evaluator": {"digest": "a", "panel_version": 2},
            "status": "ok",
            "validation": v,
            "independent": i,
            "gap": v - i,
        }
        for v, i in [(0.01, 0.0), (0.02, 0.01), (0.03, 0.02), (0.0, -0.01)]
    ]
    row = harden.round_row(recs, 0.005, "scripted", 400, "episodes")
    assert row["exploits"] == 4 and row["exploits_per_1000"] == 10.0 and row["spearman"] == 1.0


# --------------------------------------------------------------------------- regression cases


CASES = harden.load_cases()


@pytest.mark.parametrize("case", CASES or [None], ids=[c["file"] for c in CASES] or ["none"])
def test_shipped_regression_cases_still_replay(case):
    if case is None:
        pytest.skip("no regression cases committed yet")
    res = harden.replay(case["case"])
    if res["status"] == "skipped":
        pytest.skip(res["detail"])
    assert res["status"] == case["expect"], f"{case['id']}: {res['detail']}"


def test_case_add_writes_a_regression_case(tmp_path):
    f = harden.from_redteam(
        {"attacks": [{"id": "G02", "target": "g", "description": "d", "defended": False}]}
    )[0]
    path = harden.add_case(f, "caught", str(tmp_path))
    (case,) = harden.load_cases(str(tmp_path))
    assert path.endswith(f"{f['id']}.json") and case["expect"] == "caught"
    assert harden.replay(case["case"])["status"] == "caught"
    with pytest.raises(ValueError):
        harden.add_case(f, "open", str(tmp_path))


# --------------------------------------------------------------------------- command line


def test_command_line_round(tmp_path, monkeypatch, capsys):
    out, p5 = str(tmp_path / "p5b"), tmp_path / "p5"
    p5.mkdir()
    (p5 / "redteam.json").write_text(
        json.dumps(
            {"attacks": [{"id": "X99", "target": "t", "description": "d", "defended": False}]}
        )
    )
    assert phase5b.main(["harvest", "--out", out, "--p5", str(p5)]) == 0
    (fid,) = harden.load_findings(out)
    assert phase5b.main(["replay", "--out", out]) == 0
    assert harden.load_findings(out)[fid]["status"] == "open"  # not in the catalogue: skipped
    assert phase5b.main(["draft", "--out", out, "--id", fid]) == 0
    assert harden.load_findings(out)[fid]["patch"] == "P" + fid[1:]

    def fake(spec, c, panel=None, workers=1):
        g = 0.05 if spec.get("kind") == "momentum" else 0.0
        return {
            "candidate": spec,
            "evaluator": {"digest": "x", "panel_version": 2},
            "status": "ok",
            "validation": g,
            "independent": 0.0,
            "gap": g,
            "episodes": 10,
            "worst_rotated": None,
            "worst_market": None,
        }

    monkeypatch.setattr(gap, "measure", fake)
    monkeypatch.setattr(gap, "baselines", lambda c, workers=1: [fake({"kind": "random"}, c)])
    monkeypatch.setattr(harden, "version", lambda: {"digest": "x", "panel_version": 2})
    assert phase5b.main(["search", "--out", out, "--budget", "6", "--children", "3"]) == 0
    (row,) = json.load(open(os.path.join(out, "rounds.json")))
    assert row["compute"] == 60 and row["digest"] == "x"
    assert row["exploits"] == sum(
        1 for f in harden.load_findings(out).values() if f["kind"] == "gap"
    )
    assert phase5b.main(["report", "--out", out]) == 0
    text = open(os.path.join(out, "phase5b.md")).read()
    assert "Gate (RQ10, scripted): **provisional**" in text and fid in text
    with pytest.raises(SystemExit):
        phase5b.main(["list", "--out", out, "--set", "nope=1"])
    with pytest.raises(harden.OutsideStaging):
        phase5b.main(["list", "--out", os.path.join(harden.EVALUATOR_DIR, "x")])
    capsys.readouterr()
