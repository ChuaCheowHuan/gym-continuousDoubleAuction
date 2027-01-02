"""Tests of the read-only artefact importer and event index."""

import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from research import registry, schema

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/fixtures/closed_staged/cases.json"


def materialize(root, case):
    for name, value in case.items():
        if not (name.endswith(".json") or name.endswith(".jsonl") or name.endswith(".npz")):
            continue
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith(".jsonl"):
            path.write_text("".join(json.dumps(row) + "\n" for row in value), encoding="utf-8")
        elif name.endswith(".npz"):
            np.savez(path, **{key: np.asarray(item) for key, item in value.items()})
        else:
            path.write_text(json.dumps(value), encoding="utf-8")


def contents(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def cases():
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def test_baseline_cases_are_read_without_modification(tmp_path, cases):
    for name, case in cases.items():
        root = tmp_path / name
        root.mkdir()
        materialize(root, case)
        before = contents(root)
        result = registry.inspect(root)
        assert contents(root) == before
        assert result["eligible"] is False and result["path_metrics"] is None
        if "manifest.json" in case:
            assert result["artefacts"]["manifest.json"]["value"] == case["manifest.json"]
        if "score.json" in case:
            assert result["artefacts"]["score.json"]["value"] == case["score.json"]
    result = registry.inspect(tmp_path / "interrupted")
    assert any(i["status"] == "incomplete" for i in result["issues"])
    result = registry.inspect(tmp_path / "complete")
    assert any(
        i["path"].endswith("state.npz") and i["status"] == "missing" for i in result["issues"]
    )


def test_reads_real_jsonl_and_npz_and_reports_corruption(tmp_path):
    source = tmp_path / "source"
    materialize(
        source,
        {
            "manifest.json": {"runs": {"s0": {"attempts": [{"exit": 0}]}}},
            "s0/progress.jsonl": [{"training_iteration": 25}, {"training_iteration": 50}],
            "s0/times.jsonl": [[25, 1, 0]],
            "s0/early_check.json": {"ok": True},
            "score.json": {"verdict": "PASS"},
            "score_episodes.npz": {"prices": [1.0, 2.0]},
        },
    )
    result = registry.inspect(source)
    assert result["artefacts"]["s0/progress.jsonl"]["value"][1]["training_iteration"] == 50
    assert result["artefacts"]["score_episodes.npz"]["value"]["prices"]["shape"] == [2]
    (source / "s0/progress.jsonl").write_text('{"ok": true}\n{', encoding="utf-8")
    (source / "score_episodes.npz").write_bytes(b"not a zip")
    result = registry.inspect(source)
    assert {item["path"] for item in result["issues"] if item["status"] == "corrupt"} == {
        "s0/progress.jsonl",
        "score_episodes.npz",
    }


def test_publication_is_idempotent_and_rebuildable(tmp_path, cases):
    source = tmp_path / "source"
    materialize(source, cases["complete"])
    db = tmp_path / "registry.sqlite"
    before = contents(source)
    first = registry.publish(db, source, "fixture", synthetic=True)
    assert registry.publish(db, source, "fixture", synthetic=True) == first
    rows = registry.list_records(db)
    assert len(rows) == 1 and rows[0]["id"] == first
    assert rows[0]["synthetic"] and "ineligible" in rows[0]["flags"]
    assert schema.decode(schema.encode(rows[0])) == rows[0]
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM records")
    assert registry.list_records(db) == []
    registry.rebuild(db)
    assert registry.list_records(db) == rows
    assert contents(source) == before


def test_transaction_rollback_and_retry(tmp_path, cases):
    source = tmp_path / "source"
    materialize(source, cases["stopped"])
    db = tmp_path / "registry.sqlite"
    registry.publish(db, source, "fixture", synthetic=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "CREATE TRIGGER reject_index BEFORE INSERT ON records BEGIN SELECT RAISE(ABORT, 'crash'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        registry.publish(db, source, "second", synthetic=True)
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
        con.execute("DROP TRIGGER reject_index")
    registry.publish(db, source, "second", synthetic=True)
    assert len(registry.list_records(db)) == 2


def test_concurrent_imports_do_not_duplicate(tmp_path, cases):
    source = tmp_path / "source"
    materialize(source, cases["complete"])
    db = tmp_path / "registry.sqlite"
    registry.publish(db, source, "fixture", synthetic=True)
    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = list(
            executor.map(
                lambda _: registry.publish(db, source, "fixture", synthetic=True), range(8)
            )
        )
    assert len(set(ids)) == 1
    assert len(registry.list_records(db)) == 1


def test_registry_cannot_write_inside_source(tmp_path, cases):
    source = tmp_path / "source"
    materialize(source, cases["complete"])
    with pytest.raises(ValueError, match="outside source"):
        registry.publish(source / "registry.sqlite", source, "fixture", synthetic=True)
    with pytest.raises(ValueError, match="provenance"):
        registry.publish(tmp_path / "registry.sqlite", source, "fixture", synthetic=None)


def test_schema_events_and_append_only_history(tmp_path):
    examples = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    db = tmp_path / "registry.sqlite"
    events = [
        r
        for r in examples
        if r["kind"] in {"proposal", "trial", "attempt", "snapshot", "evaluation", "release"}
    ]
    for event in events:
        registry.append_event(db, event)
        registry.append_event(db, event)
    assert {r["id"] for r in registry.list_records(db)} == {r["id"] for r in events}
    conflict = dict(events[0], hypothesis="changed")
    with pytest.raises(ValueError, match="conflicting event"):
        registry.append_event(db, conflict)
    with sqlite3.connect(db) as con:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            con.execute("DELETE FROM events")
    registry.rebuild(db)
    assert {r["id"] for r in registry.list_records(db)} == {r["id"] for r in events}


def test_missing_champion_and_original_episode_values(tmp_path, cases):
    missing = tmp_path / "missing"
    materialize(missing, cases["missing_champion"])
    result = registry.inspect(missing)
    assert any(
        i["path"] == "s0/champions/champion_1/state.npz" and i["status"] == "missing"
        for i in result["issues"]
    )
    collapsed = tmp_path / "collapse"
    materialize(collapsed, cases["price_collapse"])
    result = registry.inspect(collapsed)
    assert result["artefacts"]["score_episodes.npz"]["value"]["s0_final_price"]["values"] == [
        0.001,
        0.001,
    ]


def test_reader_does_not_create_database_and_legacy_provenance(tmp_path, cases):
    db = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        registry.list_records(db)
    assert not db.exists()
    source = tmp_path / "source"
    materialize(source, cases["complete"])
    registry.publish(db, source, "legacy", synthetic=False)
    record = registry.list_records(db)[0]
    assert record["synthetic"] is False and "ineligible" in record["flags"]
    assert record["outcomes"]["path_metrics"] is None


def test_planned_seeds_and_attempt_outcomes(tmp_path):
    source = tmp_path / "source"
    materialize(
        source,
        {
            "manifest.json": {
                "config": {"seeds": [0, 1, 2, 3], "run": {"num_iters": 256}},
                "runs": {
                    "s0": {"attempts": [{"exit": 0}]},
                    "s1": {"attempts": []},
                    "s2": {"attempts": [{"exit": 1}, {"exit": 1}]},
                    "s3": {"attempts": [{"exit": 3}]},
                },
            },
            "s0/checkpoints/iter_00025/jax_checkpoint.json": {"format_version": 1, "iteration": 25},
        },
    )
    report = registry.inspect(source)
    assert report["seeds"]["s0"] == "incomplete"
    assert report["seeds"]["s1"] == "incomplete"
    assert report["seeds"]["s2"] == "failed"
    assert report["seeds"]["s3"] == "incomplete"
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    manifest["runs"].pop("s1")
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert registry.inspect(source)["seeds"]["s1"] == "incomplete"
    manifest["runs"]["s1"] = {"attempts": [{"exit": "bad"}]}
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert any(
        i["reason"] == "malformed attempt"
        for i in registry.inspect(source)["issues"]
        if "reason" in i
    )
    materialize(source, {"s3/stop.json": {"reason": "early check", "time": "synthetic"}})
    assert registry.inspect(source)["seeds"]["s3"] == "stopped"
    checkpoint = source / "s0/checkpoints/iter_00256"
    checkpoint.mkdir(parents=True)
    materialize(
        source,
        {
            "s0/checkpoints/iter_00256/jax_checkpoint.json": {
                "format_version": 1,
                "iteration": 256,
            },
            "s0/checkpoints/iter_00256/state.json": [
                {"path": "x", "dtype": "float32", "shape": [1]}
            ],
            "s0/checkpoints/iter_00256/league_state.json": {},
        },
    )
    np.savez(checkpoint / "state.npz", leaf_0=np.zeros(1, dtype="float32"))
    assert registry.inspect(source)["seeds"]["s0"] == "completed"


def test_checkpoint_and_champion_consistency(tmp_path):
    source = tmp_path / "source"
    materialize(
        source,
        {
            "manifest.json": {"runs": {"s0": {"attempts": [{"exit": 0}]}}},
            "s0/progress.jsonl": [{"league": {"champions": ["champion_1"]}}],
            "s0/checkpoints/iter_00256/jax_checkpoint.json": {"iteration": 25, "format_version": 1},
            "s0/checkpoints/iter_00256/state.json": [
                {"path": "x", "dtype": "float32", "shape": [2]}
            ],
            "s0/champions/champion_1/state.json": [{"path": "x", "dtype": "float32", "shape": [2]}],
        },
    )
    for sub in ("s0/checkpoints/iter_00256", "s0/champions/champion_1"):
        np.savez(source / sub / "state.npz", leaf_0=np.zeros(1, dtype="float32"))
    result = registry.inspect(source)
    assert any(i["status"] == "corrupt" and "iter_00256" in i["path"] for i in result["issues"])
    assert any(i["status"] == "corrupt" and "champion_1" in i["path"] for i in result["issues"])
    checkpoint = source / "s0/checkpoints/iter_00256"
    champion = source / "s0/champions/champion_1"
    (checkpoint / "jax_checkpoint.json").write_text(
        json.dumps({"iteration": 256, "format_version": 1}), encoding="utf-8"
    )
    for directory in (checkpoint, champion):
        np.savez(directory / "state.npz", leaf_0=np.zeros(2, dtype="float32"))
    result = registry.inspect(source)
    assert not any(i["status"] == "corrupt" for i in result["issues"])
    for array in (np.zeros(2, dtype="float64"), np.zeros(1, dtype="float32")):
        np.savez(checkpoint / "state.npz", leaf_0=array)
        assert any(
            i["status"] == "corrupt" and "iter_00256" in i["path"]
            for i in registry.inspect(source)["issues"]
        )
    np.savez(checkpoint / "state.npz", wrong=np.zeros(2, dtype="float32"))
    assert any(
        i["status"] == "corrupt" and "iter_00256" in i["path"]
        for i in registry.inspect(source)["issues"]
    )
    (checkpoint / "state.npz").unlink()
    assert not any(
        i["status"] == "corrupt" and "iter_00256" in i["path"]
        for i in registry.inspect(source)["issues"]
    )


def test_registry_rollback_validity_view(tmp_path):
    examples = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    reference = copy.deepcopy(next(r for r in examples if r["kind"] == "comparison"))
    candidate = copy.deepcopy(reference)
    candidate.update(
        id="candidate",
        reference_id=reference["id"],
        receipt_id="r2",
        reservation_id="b2",
        streams=[{"id": "s2", "sealed": True}],
    )
    candidate["components"]["policy"].update(id="policy-2", digest="policy-2")
    release = copy.deepcopy(next(r for r in examples if r["kind"] == "release"))
    release["evidence_ids"] = ["candidate"]
    rollback = {
        "version": 1,
        "synthetic": True,
        "kind": "rollback",
        "id": "rollback-policy",
        "component": "policy",
        "version_id": "policy-1",
        "reason": "fixture",
    }
    db = tmp_path / "registry.sqlite"
    unrelated = copy.deepcopy(next(r for r in examples if r["kind"] == "proposal"))
    for event in (reference, candidate, release, unrelated, rollback, rollback):
        registry.append_event(db, event)
    view = registry.list_validity(db)
    assert {row["record"]["id"] for row in view if row["invalidated"]} == {
        "comparison-1",
        "candidate",
        "release-1",
    }
    assert next(row["record"] for row in view if row["record"]["id"] == "candidate") == candidate
    assert (
        next(row for row in view if row["record"]["id"] == unrelated["id"])["invalidated"] is False
    )
    with sqlite3.connect(db) as con:
        con.execute("DROP TABLE invalidated")
    assert registry.list_validity(db) == view
    registry.rebuild(db)
    assert registry.list_validity(db) == view


def test_legacy_validity_read_uses_one_snapshot_during_rollback(tmp_path, monkeypatch):
    examples = json.loads(
        (ROOT / "tests/fixtures/research_schema/records.json").read_text(encoding="utf-8")
    )
    reference = copy.deepcopy(next(r for r in examples if r["kind"] == "comparison"))
    candidate = copy.deepcopy(reference)
    candidate.update(
        id="candidate",
        reference_id=reference["id"],
        receipt_id="r2",
        reservation_id="b2",
        streams=[{"id": "s2", "sealed": True}],
    )
    candidate["components"]["policy"].update(id="policy-2", digest="policy-2")
    release = copy.deepcopy(next(r for r in examples if r["kind"] == "release"))
    release["evidence_ids"] = ["candidate"]
    rollback = {
        "version": 1,
        "synthetic": True,
        "kind": "rollback",
        "id": "rollback-policy",
        "component": "policy",
        "version_id": "policy-1",
        "reason": "fixture",
    }
    db = tmp_path / "registry.sqlite"
    for event in (reference, candidate, release):
        registry.append_event(db, event)
    with sqlite3.connect(db) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("DROP TABLE invalidated")
    original_replay = schema.replay
    interrupted = False

    def interleaved_replay(events):
        nonlocal interrupted
        result = original_replay(events)
        if not interrupted:
            interrupted = True
            registry.append_event(db, rollback)
        return result

    monkeypatch.setattr(schema, "replay", interleaved_replay)
    view = registry.list_validity(db)
    assert interrupted
    assert {row["record"]["id"] for row in view} == {"comparison-1", "candidate", "release-1"}
    assert all(not row["invalidated"] for row in view)
    after = registry.list_validity(db)
    assert {row["record"]["id"] for row in after if row["invalidated"]} == {
        "comparison-1",
        "candidate",
        "release-1",
    }
    assert any(row["record"]["id"] == "rollback-policy" for row in after)
