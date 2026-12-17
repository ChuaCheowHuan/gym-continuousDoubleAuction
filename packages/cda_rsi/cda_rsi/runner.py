"""A resumable queue of long commands, each under the watchdog (`cda_rsi.supervise`).

    python -m cda_rsi.runner run QUEUE.json      # start or resume the queue
    python -m cda_rsi.runner status QUEUE.json   # what is done, failed, running
    python -m cda_rsi.runner reset QUEUE.json STEP   # forget a step's failures (or stamp)

The queue file is JSON (docs/runner.md has an example):

    {"state": "state", "cwd": ".", "env": {"OMP_NUM_THREADS": "1"},
     "defaults": {"stall_s": 3600, "retries": 3, "backoff_s": 60, "poll_s": 30,
                  "fail_patterns": [], "cleanup": null},
     "steps": [{"name": "p3b", "cmd": ["{python}", "-m", "cda_rsi.phase3b", "search", ...],
                "watch": ["out/p3b/**/progress.jsonl"], "stall_s": 5400}]}

Steps run in order. A step is done when its command exits 0; a stamp `state/done/NAME` then
skips it on every later start. A step that stalls, matches a fail pattern or exits non-zero is
killed with its process tree, `cleanup` runs (for example `ray stop --force`), and the step
starts again after `backoff_s` (doubling) from its own last checkpoint; every command in a
queue must resume when run again. After `retries` failed attempts the step is stamped
`state/failed/NAME` and the queue stops, since later steps usually need its output. Failed
attempts are counted in `state/attempts/NAME`, so a machine that restarts in a loop does not
retry a broken step for ever; a restart of the machine itself is not counted.

Only one runner works on a state folder at a time (an OS file lock, released when the
process dies), so a logon task can start the runner at every logon without doubling a run.
Every event is a line in `state/events.jsonl` and in `state/run.log`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

from cda_rsi import supervise

DEFAULTS: Dict[str, Any] = {
    "stall_s": supervise.DEFAULT_STALL_S,
    "retries": 3,
    "backoff_s": 60.0,
    "poll_s": 30.0,
    "fail_patterns": [],
    "cleanup": None,
    "watch": [],
}
STEP_KEYS = set(DEFAULTS) | {"name", "cmd"}
QUEUE_KEYS = {"state", "cwd", "env", "defaults", "steps"}
#: Exit codes of `run`: 0 every step done, 2 a step gave up, 3 another runner holds the lock.
EXIT_FAILED, EXIT_LOCKED = 2, 3


class QueueError(ValueError):
    pass


def load(path: str) -> Dict[str, Any]:
    """Read and check a queue file; relative paths are against the file's folder."""
    with open(path) as fh:
        q = json.load(fh)
    if not isinstance(q, dict) or not isinstance(q.get("steps"), list) or not q["steps"]:
        raise QueueError(f"{path}: needs a non-empty 'steps' list")
    unknown = set(q) - QUEUE_KEYS
    if unknown:
        raise QueueError(f"{path}: unknown keys {sorted(unknown)}")
    base = os.path.dirname(os.path.abspath(path))
    cwd = os.path.join(base, q.get("cwd", "."))
    defaults = dict(DEFAULTS)
    bad = set(q.get("defaults", {})) - set(DEFAULTS)
    if bad:
        raise QueueError(f"{path}: unknown defaults {sorted(bad)}")
    defaults.update(q.get("defaults", {}))
    steps, names = [], set()
    for i, raw in enumerate(q["steps"]):
        if not isinstance(raw, dict):
            raise QueueError(f"{path}: step {i} is not an object")
        unknown = set(raw) - STEP_KEYS
        if unknown:
            raise QueueError(f"{path}: step {i} has unknown keys {sorted(unknown)}")
        name, cmd = raw.get("name"), raw.get("cmd")
        if not name or not isinstance(name, str) or any(c in name for c in "/\\:"):
            raise QueueError(f"{path}: step {i} needs a plain 'name'")
        if name in names:
            raise QueueError(f"{path}: step name {name!r} is used twice")
        if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
            raise QueueError(f"{path}: step {name!r} needs 'cmd' as a list of strings")
        names.add(name)
        step = dict(defaults, **raw)
        if int(step["retries"]) < 0 or float(step["stall_s"]) < 0:
            raise QueueError(f"{path}: step {name!r}: retries and stall_s must be >= 0")
        step["cmd"] = [expand(c) for c in cmd]
        if step["cleanup"]:
            step["cleanup"] = [expand(c) for c in step["cleanup"]]
        step["watch"] = [os.path.join(cwd, w) for w in step["watch"]]
        steps.append(step)
    return {
        "state": os.path.join(base, q.get("state", "state")),
        "cwd": cwd,
        "env": {str(k): str(v) for k, v in (q.get("env") or {}).items()},
        "steps": steps,
    }


def expand(arg: str) -> str:
    """`{python}` is this interpreter, so a queue names the venv it was started from."""
    return arg.replace("{python}", sys.executable)


# --------------------------------------------------------------------------- state


def _stamp(state: str, kind: str, name: str) -> str:
    return os.path.join(state, kind, name)


def is_stamped(state: str, kind: str, name: str) -> bool:
    return os.path.exists(_stamp(state, kind, name))


def stamp(state: str, kind: str, name: str, text: str = "") -> None:
    os.makedirs(os.path.join(state, kind), exist_ok=True)
    with open(_stamp(state, kind, name), "w") as fh:
        fh.write(text or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))


def failures(state: str, name: str) -> int:
    try:
        with open(_stamp(state, "attempts", name)) as fh:
            return int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def set_failures(state: str, name: str, n: int) -> None:
    stamp(state, "attempts", name, str(int(n)))


def event(state: str, kind: str, **fields: Any) -> None:
    os.makedirs(state, exist_ok=True)
    t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rec = {"t": t, "event": kind, **fields}
    with open(os.path.join(state, "events.jsonl"), "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    words = " ".join(f"{k}={v}" for k, v in fields.items())
    line = f"{t} {kind} {words}".rstrip()
    with open(os.path.join(state, "run.log"), "a") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


class Lock:
    """An exclusive lock on `state/runner.lock`, held until `release` or the process dies."""

    def __init__(self, state: str):
        os.makedirs(state, exist_ok=True)
        self.path = os.path.join(state, "runner.lock")
        self.fh = None

    def acquire(self) -> bool:
        fh = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        self.fh = fh
        return True

    def release(self) -> None:
        if self.fh is not None:
            self.fh.close()
            self.fh = None


# --------------------------------------------------------------------------- running


def run_queue(
    queue: Dict[str, Any],
    supervisor=supervise.run,
    sleep=time.sleep,
) -> int:
    state = queue["state"]
    lock = Lock(state)
    if not lock.acquire():
        print(f"another runner holds {lock.path}; nothing started", file=sys.stderr)
        return EXIT_LOCKED
    try:
        env = dict(os.environ, **queue["env"])
        event(state, "start", pid=os.getpid())
        for step in queue["steps"]:
            name = step["name"]
            if is_stamped(state, "done", name):
                continue
            if is_stamped(state, "failed", name):
                event(state, "blocked", step=name, why="failed earlier; `reset` to retry")
                return EXIT_FAILED
            if not run_step(step, queue["cwd"], env, state, supervisor, sleep):
                return EXIT_FAILED
        event(state, "all_done")
        return 0
    finally:
        lock.release()


def run_step(step, cwd, env, state, supervisor, sleep) -> bool:
    name = step["name"]
    log_path = os.path.join(state, "logs", f"{name}.log")
    while True:
        n = failures(state, name)
        if n > int(step["retries"]):
            stamp(state, "failed", name)
            event(state, "gave_up", step=name, failures=n)
            return False
        stamp(state, ".", "current", name)  # state/current
        event(state, "step_start", step=name, attempt=n + 1)
        out = supervisor(
            step["cmd"],
            log_path,
            stall_s=float(step["stall_s"]),
            watch=step["watch"],
            fail_patterns=step["fail_patterns"],
            poll_s=float(step["poll_s"]),
            env=env,
            cwd=cwd,
        )
        if out.ok:
            stamp(state, "done", name)
            set_failures(state, name, 0)
            event(state, "step_done", step=name, seconds=round(out.seconds))
            return True
        set_failures(state, name, n + 1)
        event(state, f"step_{out.reason}", step=name, code=out.code, detail=out.detail)
        if step["cleanup"]:
            cleanup(step["cleanup"], cwd, env, log_path)
        if n + 1 <= int(step["retries"]):
            wait = float(step["backoff_s"]) * 2**n
            event(state, "restart", step=name, after_s=round(wait), failures=n + 1)
            sleep(wait)


def cleanup(cmd: List[str], cwd: str, env: Dict[str, str], log_path: str) -> None:
    supervise.note(log_path, f"cleanup: {' '.join(cmd)}")
    with open(log_path, "a") as log:
        try:
            subprocess.run(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.write(f"cleanup failed: {exc}\n")


def status(queue: Dict[str, Any]) -> List[Dict[str, Any]]:
    state = queue["state"]
    current = None
    try:
        with open(os.path.join(state, "current")) as fh:
            current = fh.read().strip()
    except OSError:
        pass
    probe = Lock(state)
    held = not probe.acquire()
    probe.release()
    rows = []
    for step in queue["steps"]:
        name = step["name"]
        if is_stamped(state, "done", name):
            st = "done"
        elif is_stamped(state, "failed", name):
            st = "failed"
        elif held and name == current:
            st = "running"
        else:
            st = "waiting"
        rows.append({"step": name, "status": st, "failures": failures(state, name)})
    return rows


def reset(queue: Dict[str, Any], name: str, done: bool = False) -> None:
    state = queue["state"]
    if name not in {s["name"] for s in queue["steps"]}:
        raise QueueError(f"no step named {name!r}")
    kinds = ["failed", "attempts"] + (["done"] if done else [])
    for kind in kinds:
        p = _stamp(state, kind, name)
        if os.path.exists(p):
            os.remove(p)
    event(state, "reset", step=name, done=done)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.runner", description=__doc__.split("\n")[0]
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("run", "status"):
        sub.add_parser(c).add_argument("queue")
    r = sub.add_parser("reset")
    r.add_argument("queue")
    r.add_argument("step")
    r.add_argument("--done", action="store_true", help="also remove the done stamp (rerun it)")
    a = ap.parse_args(argv)
    q = load(a.queue)
    if a.cmd == "run":
        return run_queue(q)
    if a.cmd == "status":
        for row in status(q):
            print(f"{row['step']:<24} {row['status']:<8} failures={row['failures']}")
        return 0
    reset(q, a.step, a.done)
    return 0


if __name__ == "__main__":
    sys.exit(main())
