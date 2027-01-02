"""Read-only closed-staged artefact inspection and an append-only SQLite registry."""

import hashlib
import io
import json
import re
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import numpy as np

from research import schema

SEED = re.compile(r"s[0-9]+$")
CHECKPOINT = re.compile(r"iter_[0-9]+$")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _parse(path, data):
    if path.suffix == ".json":
        return json.loads(data)
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in data.splitlines() if line.strip()]
    if path.suffix == ".npz":
        with np.load(io.BytesIO(data), allow_pickle=False) as archive:
            result = {}
            for name in sorted(archive.files):
                array = archive[name]
                if np.issubdtype(array.dtype, np.number) and not np.isfinite(array).all():
                    raise ValueError("non-finite array")
                item = {"shape": list(array.shape), "dtype": str(array.dtype)}
                if path.name == "score_episodes.npz":
                    item["values"] = array.tolist()
                result[name] = item
            return result
    raise ValueError("unsupported artefact")


def inspect(source):
    """Read artefacts under source without modifying them; retain errors and absent fields."""
    source = Path(source).resolve(strict=True)
    if not source.is_dir():
        raise ValueError("source must be a directory")
    found, issues = {}, []

    def read(path, required=False):
        relative = path.relative_to(source).as_posix()
        if not path.exists():
            if required:
                issues.append({"path": relative, "status": "missing"})
            return None
        try:
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(source):
                raise ValueError("unsafe or non-file artefact")
            data = path.read_bytes()
            value = _parse(path, data)
            if path.name in (
                "manifest.json",
                "score.json",
                "early_check.json",
                "stop.json",
                "league_state.json",
                "jax_checkpoint.json",
            ) and not isinstance(value, dict):
                raise ValueError("expected object")
            if path.name == "progress.jsonl" and any(not isinstance(row, dict) for row in value):
                raise ValueError("invalid progress row")
            if path.name == "times.jsonl" and any(
                not isinstance(row, list) or len(row) != 3 for row in value
            ):
                raise ValueError("invalid timing row")
            # Non-finite values are corrupt for version 1 records.
            json.dumps(value, allow_nan=False)
            found[relative] = {"sha256": _digest(data), "value": value}
            return value
        except (OSError, ValueError, TypeError, UnicodeError, EOFError, zipfile.BadZipFile) as exc:
            issues.append({"path": relative, "status": "corrupt", "reason": str(exc)})
            return None

    manifest = read(source / "manifest.json", required=True)
    read(source / "score.json", required=True)
    read(source / "score_episodes.npz", required=True)
    if manifest is not None and not isinstance(manifest, dict):
        issues.append({"path": "manifest.json", "status": "corrupt", "reason": "expected object"})
        manifest = None
    runs = manifest.get("runs", {}) if manifest else {}
    if not isinstance(runs, dict):
        issues.append({"path": "manifest.json", "status": "corrupt", "reason": "invalid runs"})
        runs = {}
    seeds = {
        path.name
        for path in source.iterdir()
        if path.is_dir() and not path.is_symlink() and SEED.fullmatch(path.name)
    }
    seeds.update(name for name in runs if isinstance(name, str) and SEED.fullmatch(name))
    for seed in sorted(seeds):
        directory = source / seed
        if directory.is_symlink():
            issues.append({"path": seed, "status": "corrupt", "reason": "symbolic link"})
            continue
        progress = read(directory / "progress.jsonl", required=True)
        for name in ("times.jsonl", "early_check.json"):
            read(directory / name, required=True)
        if progress is not None:
            for row in progress:
                league = row.get("league") if isinstance(row, dict) else None
                if isinstance(league, dict):
                    champions = league.get("champions", [])
                    if not isinstance(champions, list):
                        issues.append(
                            {
                                "path": f"{seed}/progress.jsonl",
                                "status": "corrupt",
                                "reason": "invalid champion list",
                            }
                        )
                        continue
                    for champion in champions:
                        if isinstance(champion, str) and re.fullmatch(r"champion_[0-9]+", champion):
                            for name in ("state.json", "state.npz"):
                                read(directory / "champions" / champion / name, required=True)
        read(directory / "stop.json")
        checkpoints = directory / "checkpoints"
        if not checkpoints.exists():
            issues.append({"path": checkpoints.relative_to(source).as_posix(), "status": "missing"})
        if checkpoints.is_dir() and not checkpoints.is_symlink():
            for checkpoint in sorted(checkpoints.iterdir()):
                if checkpoint.name.endswith(".tmp"):
                    issues.append(
                        {"path": checkpoint.relative_to(source).as_posix(), "status": "incomplete"}
                    )
                    continue
                if (
                    not CHECKPOINT.fullmatch(checkpoint.name)
                    or checkpoint.is_symlink()
                    or not checkpoint.is_dir()
                ):
                    continue
                for name in ("jax_checkpoint.json", "state.json", "state.npz", "league_state.json"):
                    read(checkpoint / name, required=True)
        attempts = (
            runs.get(seed, {}).get("attempts", []) if isinstance(runs.get(seed, {}), dict) else []
        )
        if not isinstance(attempts, list) or any(
            not isinstance(a, dict) or a.get("exit") is None for a in attempts
        ):
            issues.append({"path": seed, "status": "incomplete", "reason": "unfinished attempt"})
    return {"artefacts": found, "issues": issues, "path_metrics": None, "eligible": False}


def _connect(database):
    connection = sqlite3.connect(database, timeout=30)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'append-only'); END"
    )
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'append-only'); END"
    )
    return connection


def publish(database, source, source_id, *, synthetic):
    """Inspect source then atomically append one content-addressed versioned event."""
    if type(synthetic) is not bool:
        raise ValueError("synthetic provenance required")
    if not isinstance(source_id, str) or not source_id:
        raise ValueError("source_id required")
    root = Path(source).resolve(strict=True)
    db = Path(database).resolve()
    if db.is_relative_to(root):
        raise ValueError("registry must be outside source")
    observation = inspect(root)
    payload = {"source_id": source_id, "synthetic": synthetic, **observation}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    event_id = "import-" + _digest(body.encode("utf-8"))
    event = schema.legacy_import(payload, event_id)
    event["synthetic"] = synthetic
    append_event(db, event)
    return event_id


def append_event(database, event):
    """Append a schema event and its index row in one transaction."""
    encoded = schema.encode(event)
    with closing(_connect(database)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            existing = connection.execute("SELECT payload FROM events ORDER BY rowid").fetchall()
            history = [schema.decode(row[0]) for row in existing]
            schema.replay([*history, event])
            connection.execute(
                "INSERT OR IGNORE INTO events (id, payload) VALUES (?, ?)", (event["id"], encoded)
            )
            connection.execute(
                "INSERT OR IGNORE INTO records (id, payload) VALUES (?, ?)", (event["id"], encoded)
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def rebuild(database):
    """Rebuild the disposable index from the authoritative event table atomically."""
    with closing(_connect(database)) as connection, connection:
        connection.execute("DELETE FROM records")
        events = connection.execute("SELECT id, payload FROM events ORDER BY rowid").fetchall()
        schema.replay([schema.decode(payload) for _, payload in events])
        for event_id, payload in events:
            event = schema.decode(payload)
            if event["id"] != event_id:
                raise ValueError("event id mismatch")
            connection.execute(
                "INSERT INTO records (id, payload) VALUES (?, ?)", (event_id, payload)
            )


def list_records(database):
    """Read the current index without creating or modifying the registry."""
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        return [
            schema.decode(row[0])
            for row in connection.execute("SELECT payload FROM records ORDER BY id")
        ]
