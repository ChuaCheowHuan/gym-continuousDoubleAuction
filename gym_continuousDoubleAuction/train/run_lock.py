"""One live run per checkpoint folder (docs/29 R-9, #179).

Every run under a `log_base_dir` saves into the same `chkpt/` folder. That is deliberate: a
new run resumes from an earlier run's newest save, so scoping saves per run would make every
resumed run start from nothing (docs/18). It is only safe when the runs are not simultaneous:
two live runs overwrite each other's same-numbered save, and `chkpt_keep` pruning keeps the
newest N across both. A lock file in the folder names the run holding it, and a second run on
the folder is refused with the way out.

A lock whose holder has gone does not block anyone: on the same machine it is stale if its
process no longer exists, and so is one left by this very process (a notebook re-running
`train` after a crash). A holder on another machine cannot be checked and is taken to be live.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import time
from typing import Iterator, Optional

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows has no fcntl: the guard uses msvcrt there
    fcntl = None  # type: ignore[assignment]
try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

from gym_continuousDoubleAuction.logging_setup import get_logger

logger = get_logger(__name__)

#: The lock's file name inside the checkpoint folder. The leading dot keeps it out of
#: `iter_*` listings, which `list_checkpoints` filters by prefix anyway.
LOCK_FILE = ".run.lock"

#: Held (`flock`) for the length of an `acquire`, so that two runs finding the same stale lock
#: take it over one after the other (#296). The file is never removed: it carries no state.
GUARD_FILE = ".run.lock.guard"


class RunLockedError(RuntimeError):
    """Another live run holds this checkpoint folder."""


#: True on Windows, where `os.kill(pid, 0)` is not a probe: signal 0 is `CTRL_C_EVENT`, so it
#: sends Ctrl+C to the pid's console group, or raises WinError 87 for a dead pid (#414).
_WINDOWS = os.name == "nt"

#: Seconds a process may appear to start after the lock was written and still be its holder
#: (the clock's resolution and the time between the process starting and writing the lock).
_START_SLACK_S = 2.0


def _windows_started(pid: int) -> Optional[float]:  # pragma: no cover - Windows only
    """When process `pid` started (Unix time), or None if no live process has that pid.

    Asks the OS (`OpenProcess`, `GetExitCodeProcess`, `GetProcessTimes`); never signals."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        if ctypes.get_last_error() == 5:  # ERROR_ACCESS_DENIED: it exists, it is not ours
            return 0.0
        return None
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None  # 259 = STILL_ACTIVE
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
            return 0.0
        ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return (ticks - 116444736000000000) / 1e7  # 100 ns ticks since 1601 -> Unix time
    finally:
        kernel32.CloseHandle(handle)


def _process_alive(pid: int, started: Optional[float] = None) -> bool:
    """Whether the lock's holder `pid`, which wrote the lock at `started`, still runs."""
    if _WINDOWS:
        try:
            began = _windows_started(pid)
        except OSError:
            return False
        if began is None:
            return False
        # A process that began after the lock was written reuses the holder's pid.
        return not (started and began and began > float(started) + _START_SLACK_S)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists; it is just not ours to signal
    except OSError:
        return False
    return True


class RunLock:
    """Hold a checkpoint folder for the length of a run. Use as a context manager."""

    def __init__(self, directory: str, run_id: str):
        self.directory = directory
        self.run_id = run_id
        self.path = os.path.join(directory, LOCK_FILE)
        self._guard_path = os.path.join(directory, GUARD_FILE)
        self._held = False

    # ---- the file ----

    def _payload(self) -> dict:
        return {
            "run_id": self.run_id,
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "started": time.time(),
        }

    def _read(self) -> Optional[dict]:
        try:
            with open(self.path) as fh:
                held = json.load(fh)
            return held if isinstance(held, dict) else None
        except (OSError, ValueError):
            return None

    def _is_stale(self, held: Optional[dict]) -> bool:
        if held is None:
            return True  # unreadable: a half-written or damaged file names no live run
        if held.get("host") != socket.gethostname():
            return False  # cannot be checked from here: assume live
        pid = held.get("pid")
        if not isinstance(pid, int):
            return True
        started = held.get("started")
        started = float(started) if isinstance(started, (int, float)) else None
        return pid == os.getpid() or not _process_alive(pid, started)

    @contextlib.contextmanager
    def _guard(self) -> Iterator[None]:
        """Serialise "read, judge stale, remove, create" across runs.

        Without it two runs that read the same stale lock both pass the check, the first
        removes it and creates its own, and the second removes that one and creates its own:
        both hold the folder. On POSIX the guard is an `flock`; on Windows, which has no
        `fcntl`, a byte-range lock on the same file (`msvcrt.locking`), so the takeover is
        serialised there too. The OS drops either lock if its holder dies, so the guard itself
        cannot go stale.
        """
        if fcntl is not None:
            with open(self._guard_path, "a") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(fh, fcntl.LOCK_UN)
            return
        if msvcrt is None:  # pragma: no cover - neither: nothing to serialise with
            yield
            return
        with open(self._guard_path, "a+") as fh:  # pragma: no cover - Windows only
            fh.seek(0)
            while True:  # wait for the lock, as `flock` does (LK_LOCK gives up after 10 s)
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)

    # ---- the API ----

    def acquire(self) -> "RunLock":
        os.makedirs(self.directory, exist_ok=True)
        with self._guard():
            return self._acquire_locked()

    def _acquire_locked(self) -> "RunLock":
        for _attempt in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                held = self._read()
                if not self._is_stale(held):
                    raise RunLockedError(self._refusal(held)) from None
                logger.warning("taking over a stale run lock %s (held by %s)", self.path, held)
                try:
                    os.remove(self.path)
                except FileNotFoundError:
                    pass
                continue
            with os.fdopen(fd, "w") as fh:
                json.dump(self._payload(), fh)
            self._held = True
            return self
        raise RunLockedError(f"could not take the run lock at {self.path}")

    def release(self) -> None:
        """Remove the lock, but only if it is still ours."""
        if not self._held:
            return
        self._held = False
        held = self._read()
        if held and held.get("run_id") == self.run_id and held.get("pid") == os.getpid():
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass

    def _refusal(self, held: dict) -> str:
        return (
            f"Another run holds this checkpoint folder: run_id {held.get('run_id')!r}, "
            f"pid {held.get('pid')} on {held.get('host')!r} ({self.path}). Two live runs "
            "overwrite each other's same-numbered saves and share one chkpt_keep limit. "
            "Point this run at its own log_base_dir, wait for the other to finish, or, if "
            "that run is gone, delete the lock file."
        )

    def __enter__(self) -> "RunLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()
