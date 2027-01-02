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

    def check_state(directory):
        relative = directory.relative_to(source).as_posix()
        index = found.get(f"{relative}/state.json", {}).get("value")
        arrays = found.get(f"{relative}/state.npz", {}).get("value")
        if index is not None:
            valid = isinstance(index, list) and all(
                isinstance(item, dict)
                and isinstance(item.get("path"), str)
                and isinstance(item.get("dtype"), str)
                and isinstance(item.get("shape"), list)
                and all(type(size) is int and size >= 0 for size in item["shape"])
                for item in index
            )
            if not valid:
                issues.append(
                    {"path": relative, "status": "corrupt", "reason": "invalid state index"}
                )
                return
            if arrays is not None:
                expected = {f"leaf_{i}" for i in range(len(index))}
                if set(arrays) != expected or any(
                    arrays[f"leaf_{i}"]["dtype"] != item["dtype"]
                    or arrays[f"leaf_{i}"]["shape"] != item["shape"]
                    for i, item in enumerate(index)
                ):
                    issues.append(
                        {
                            "path": relative,
                            "status": "corrupt",
                            "reason": "state index and arrays disagree",
                        }
                    )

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
    config = manifest.get("config") if manifest else None
    planned = config.get("seeds") if isinstance(config, dict) else None
    run_config = config.get("run") if isinstance(config, dict) else None
    final_iteration = run_config.get("num_iters") if isinstance(run_config, dict) else None
    if not isinstance(planned, list) or any(type(seed) is not int or seed < 0 for seed in planned):
        issues.append(
            {"path": "manifest.json", "status": "incomplete", "reason": "planned seeds unavailable"}
        )
        planned = []
    if type(final_iteration) is not int or final_iteration <= 0:
        issues.append(
            {
                "path": "manifest.json",
                "status": "incomplete",
                "reason": "final iteration unavailable",
            }
        )
        final_iteration = None
    statuses = {}
    seeds = {
        path.name
        for path in source.iterdir()
        if path.is_dir() and not path.is_symlink() and SEED.fullmatch(path.name)
    }
    seeds.update(name for name in runs if isinstance(name, str) and SEED.fullmatch(name))
    seeds.update(f"s{seed}" for seed in planned)
    for seed in sorted(seeds):
        directory = source / seed
        if directory.is_symlink():
            issues.append({"path": seed, "status": "corrupt", "reason": "symbolic link"})
            statuses[seed] = "incomplete"
            continue
        progress = read(directory / "progress.jsonl", required=True)
        for name in ("times.jsonl", "early_check.json"):
            read(directory / name, required=True)
        checked_champions = set()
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
                        if (
                            isinstance(champion, str)
                            and re.fullmatch(r"champion_[0-9]+", champion)
                            and champion not in checked_champions
                        ):
                            checked_champions.add(champion)
                            for name in ("state.json", "state.npz"):
                                read(directory / "champions" / champion / name, required=True)
                            check_state(directory / "champions" / champion)
        archive_dir = directory / "champions"
        if archive_dir.is_dir() and not archive_dir.is_symlink():
            for champion_dir in sorted(archive_dir.iterdir()):
                if (
                    re.fullmatch(r"champion_[0-9]+", champion_dir.name)
                    and champion_dir.name not in checked_champions
                    and champion_dir.is_dir()
                    and not champion_dir.is_symlink()
                ):
                    for name in ("state.json", "state.npz"):
                        read(champion_dir / name, required=True)
                    check_state(champion_dir)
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
                marker = read(checkpoint / "jax_checkpoint.json", required=True)
                if marker is not None and (
                    type(marker.get("format_version")) is not int
                    or marker["format_version"] != 1
                    or type(marker.get("iteration")) is not int
                    or marker["iteration"] != int(checkpoint.name[5:])
                ):
                    issues.append(
                        {
                            "path": checkpoint.relative_to(source).as_posix(),
                            "status": "corrupt",
                            "reason": "checkpoint marker mismatch",
                        }
                    )
                for name in ("state.json", "state.npz", "league_state.json"):
                    read(checkpoint / name, required=True)
                check_state(checkpoint)
        entry = runs.get(seed)
        attempts = entry.get("attempts") if isinstance(entry, dict) else None
        status = "incomplete"
        if not isinstance(attempts, list) or not attempts:
            issues.append({"path": seed, "status": "incomplete", "reason": "attempts unavailable"})
        elif any(
            not isinstance(a, dict)
            or ("exit" in a and a["exit"] is not None and type(a["exit"]) is not int)
            for a in attempts
        ):
            issues.append({"path": seed, "status": "corrupt", "reason": "malformed attempt"})
        else:
            exits = [a.get("exit") for a in attempts]
            if exits[-1] == 3:
                stop = found.get(f"{seed}/stop.json", {}).get("value")
                if (
                    isinstance(stop, dict)
                    and isinstance(stop.get("reason"), str)
                    and stop["reason"]
                ):
                    status = "stopped"
                else:
                    issues.append(
                        {"path": seed, "status": "incomplete", "reason": "stop evidence missing"}
                    )
            elif exits[-1] == 0:
                checkpoint = (
                    f"{seed}/checkpoints/iter_{final_iteration:05d}"
                    if final_iteration is not None
                    else None
                )
                required = ("jax_checkpoint.json", "state.json", "state.npz", "league_state.json")
                if (
                    checkpoint
                    and all(f"{checkpoint}/{name}" in found for name in required)
                    and not any(
                        item["status"] == "corrupt" and item["path"].startswith(checkpoint)
                        for item in issues
                    )
                ):
                    status = "completed"
                else:
                    issues.append(
                        {
                            "path": seed,
                            "status": "incomplete",
                            "reason": "final checkpoint unavailable",
                        }
                    )
            elif exits[-1] is not None and sum(code not in (None, 0, 3) for code in exits) >= 2:
                status = "failed"
                issues.append({"path": seed, "status": "failed", "reason": "attempts failed twice"})
            else:
                issues.append(
                    {"path": seed, "status": "incomplete", "reason": "unfinished attempt"}
                )
        statuses[seed] = status
    return {
        "artefacts": found,
        "issues": issues,
        "seeds": statuses,
        "path_metrics": None,
        "eligible": False,
    }


def _connect(database):
    connection = sqlite3.connect(database, timeout=30)
    connection.execute("BEGIN IMMEDIATE")
    had_validity = (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'invalidated'"
        ).fetchone()
        is not None
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
    )
    connection.execute("CREATE TABLE IF NOT EXISTS invalidated (id TEXT PRIMARY KEY)")
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'append-only'); END"
    )
    connection.execute(
        "CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'append-only'); END"
    )
    if not had_validity:
        events = connection.execute("SELECT payload FROM events ORDER BY rowid").fetchall()
        state = schema.replay([schema.decode(row[0]) for row in events])
        connection.executemany(
            "INSERT INTO invalidated (id) VALUES (?)", [(item,) for item in state["invalidated"]]
        )
    connection.commit()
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
            state = schema.replay([*history, event])
            connection.execute(
                "INSERT OR IGNORE INTO events (id, payload) VALUES (?, ?)", (event["id"], encoded)
            )
            connection.execute(
                "INSERT OR IGNORE INTO records (id, payload) VALUES (?, ?)", (event["id"], encoded)
            )
            connection.execute("DELETE FROM invalidated")
            connection.executemany(
                "INSERT INTO invalidated (id) VALUES (?)",
                [(item,) for item in state["invalidated"]],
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
        state = schema.replay([schema.decode(payload) for _, payload in events])
        connection.execute("DELETE FROM invalidated")
        connection.executemany(
            "INSERT INTO invalidated (id) VALUES (?)", [(item,) for item in state["invalidated"]]
        )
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


def list_validity(database):
    """Return original records with the replay-derived invalidation flag."""
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute("BEGIN")  # Pin schema, event history and records to one snapshot.
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'invalidated'"
        ).fetchone()
        if not exists:
            events = connection.execute("SELECT payload FROM events ORDER BY rowid").fetchall()
            invalid = set(schema.replay([schema.decode(row[0]) for row in events])["invalidated"])
            return [
                {"record": schema.decode(payload), "invalidated": event_id in invalid}
                for event_id, payload in connection.execute(
                    "SELECT id, payload FROM records ORDER BY id"
                )
            ]
        rows = connection.execute(
            "SELECT records.payload, invalidated.id IS NOT NULL FROM records "
            "LEFT JOIN invalidated ON records.id = invalidated.id ORDER BY records.id"
        )
        return [
            {"record": schema.decode(payload), "invalidated": bool(invalid)}
            for payload, invalid in rows
        ]
