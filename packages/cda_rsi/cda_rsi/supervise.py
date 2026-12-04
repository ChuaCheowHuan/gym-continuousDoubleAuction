"""Run a long command under a watchdog: stop it when it hangs or crashes, then start it again.

A long run on one PC meets three failures (docs/runner.md): the machine restarts, a process
crashes (Ray's error 1450, an out-of-memory kill), or a process hangs without exiting (a Ray
worker that never registers leaves the trainer waiting forever). The first is the runner's
job (`cda_rsi.runner`, started again at logon); this module handles the other two for one
command:

- **stall**: nothing it is watched by has changed for `stall_s` seconds. Activity is the size
  or modification time of its log, or of any file matching the `watch` globs (a run's
  `progress.jsonl`, its checkpoints), so a quiet trainer that still checkpoints is not stalled;
- **pattern**: a line of its output matches one of `fail_patterns` (a regular expression);
- **exit**: it exits with a non-zero code.

On a stall or a pattern the whole process tree is killed (Ray's raylet and workers with it),
since a hung trainer does not exit on its own. Restarting is the caller's: every command the
runner starts resumes from its own last checkpoint, and `learner.budget.train_to_budget`
restarts a chunk with `--restore`.
"""

from __future__ import annotations

import glob
import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from typing import Callable, Mapping, Optional, Sequence

#: Environment variables that set the defaults of `train_to_budget`'s chunk watchdog.
STALL_ENV = "CDA_RSI_STALL_S"
RETRIES_ENV = "CDA_RSI_CHUNK_RETRIES"
#: A chunk with no new log output, progress row or checkpoint for this long is hung. One
#: iteration at the standard tier takes well under ten minutes on the PC (docs/runner.md).
DEFAULT_STALL_S = 3600.0
DEFAULT_RETRIES = 2


@dataclass(frozen=True)
class Outcome:
    """How one supervised run ended. `reason` is `ok`, `exit`, `stall` or `pattern`."""

    reason: str
    code: Optional[int]
    seconds: float
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.reason == "ok"


def env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else float(default)


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else int(default)


def activity(paths: Sequence[str]) -> float:
    """A number that changes whenever any file named or matched by `paths` grows or is
    rewritten: the sum of their sizes plus the latest modification time."""
    total, latest = 0, 0.0
    for pattern in paths:
        for p in glob.glob(pattern, recursive=True) if glob.has_magic(pattern) else [pattern]:
            try:
                st = os.stat(p)
            except OSError:
                continue
            total += st.st_size
            latest = max(latest, st.st_mtime)
    return total + latest


def popen_kwargs() -> dict:
    """Start the child in its own process group, so its whole tree can be killed."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def kill_tree(proc: subprocess.Popen) -> None:
    """Kill `proc` and every process it started; returns once `proc` has exited."""
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    try:
        proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _scan(path: str, offset: int, patterns: Sequence["re.Pattern[str]"]) -> tuple:
    """New text in the log since `offset`: `(new offset, first matching line or None)`."""
    try:
        with open(path, "rb") as fh:
            fh.seek(offset)
            data = fh.read()
    except OSError:
        return offset, None
    # Only whole lines: a line still being written is read on the next poll.
    cut = data.rfind(b"\n") + 1
    for line in data[:cut].decode("utf-8", "replace").splitlines():
        if any(p.search(line) for p in patterns):
            return offset + cut, line.strip()
    return offset + cut, None


def run(
    cmd: Sequence[str],
    log_path: str,
    stall_s: float = DEFAULT_STALL_S,
    watch: Sequence[str] = (),
    fail_patterns: Sequence[str] = (),
    poll_s: float = 10.0,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Outcome:
    """Run `cmd` once with its output appended to `log_path`; stop it on a stall or a pattern.

    `stall_s <= 0` turns the stall check off.
    """
    patterns = [re.compile(p) for p in fail_patterns]
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    watched = [log_path, *watch]
    started = clock()
    with open(log_path, "ab") as log:
        offset = log.tell()
        proc = subprocess.Popen(
            list(cmd),
            stdout=log,
            stderr=subprocess.STDOUT,
            env=dict(env) if env is not None else None,
            cwd=cwd,
            **popen_kwargs(),
        )
        last, seen = activity(watched), clock()
        while True:
            code = proc.poll()
            offset, hit = _scan(log_path, offset, patterns) if patterns else (offset, None)
            if hit is not None:
                kill_tree(proc)
                return Outcome("pattern", proc.returncode, clock() - started, hit)
            if code is not None:
                reason = "ok" if code == 0 else "exit"
                return Outcome(reason, code, clock() - started, f"exit {code}")
            now = activity(watched)
            if now != last:
                last, seen = now, clock()
            elif stall_s > 0 and clock() - seen >= stall_s:
                kill_tree(proc)
                return Outcome(
                    "stall", proc.returncode, clock() - started, f"no activity for {stall_s:.0f}s"
                )
            sleep(poll_s)


def note(log_path: str, text: str) -> None:
    """Append one marked line to a log the supervised command also writes to."""
    with open(log_path, "a") as fh:
        fh.write(f"\n# watchdog {time.strftime('%Y-%m-%d %H:%M:%S')}: {text}\n")
