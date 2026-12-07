"""JSON lines to and from an agent's child process, with a timeout on every request.

Each request carries an `id`; a reply to an older request (one that timed out) is dropped, so a
late answer can never be applied to a later step. A reader thread feeds a queue, which works
on Windows pipes as well as POSIX ones.

`InProcess` serves the same requests from a handler object in the seat's own process: tests use
it for speed. A bot is never run in-process outside tests (`seats.BotSeat` needs `allow_inprocess`).
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from typing import Any, Callable, Dict, List, Mapping, Optional


class ChildTimeout(TimeoutError):
    """The child did not answer within the request's timeout."""


class ChildDied(RuntimeError):
    """The child process exited (a crash, a resource limit, a kill)."""


class Transport:
    def request(self, msg: Mapping[str, Any], timeout: float) -> Dict[str, Any]:
        raise NotImplementedError  # pragma: no cover

    def close(self) -> None:  # pragma: no cover
        pass


class InProcess(Transport):
    def __init__(self, handler):
        self.handler = handler

    def request(self, msg, timeout):
        return self.handler.handle(json.loads(json.dumps(msg)))


class Subprocess(Transport):
    def __init__(
        self,
        argv: List[str],
        env: Optional[Mapping[str, str]] = None,
        preexec_fn: Optional[Callable[[], None]] = None,
        cwd: Optional[str] = None,
        stderr_path: Optional[str] = None,
    ):
        self._err = open(stderr_path, "ab") if stderr_path else subprocess.DEVNULL
        kwargs: Dict[str, Any] = {}
        if preexec_fn is not None:
            kwargs["preexec_fn"] = preexec_fn
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._err,
            env=dict(env) if env is not None else None,
            cwd=cwd,
            text=True,
            bufsize=1,
            **kwargs,
        )
        self._q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._next = 0
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self._q.put(line)
        self._q.put(None)

    def request(self, msg, timeout):
        self._next += 1
        rid = self._next
        try:
            self.proc.stdin.write(json.dumps(dict(msg, id=rid)) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            raise ChildDied(f"child exited with {self.proc.poll()}") from None
        while True:
            try:
                line = self._q.get(timeout=timeout)
            except queue.Empty:
                raise ChildTimeout(f"no answer in {timeout} s") from None
            if line is None:
                self._q.put(None)
                raise ChildDied(f"child exited with {self.proc.wait()}")
            try:
                reply = json.loads(line)
            except json.JSONDecodeError:
                continue
            if reply.get("id") == rid:
                return reply

    def kill(self) -> None:
        """Stop the child at once (a stuck or disqualified agent)."""
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self.close()

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"op": "close", "id": -1}) + "\n")
                self.proc.stdin.flush()
                self.proc.stdin.close()
                self.proc.wait(timeout=2)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.proc.kill()
                self.proc.wait()
        if self._err is not subprocess.DEVNULL:
            self._err.close()


def child_argv(*args: str) -> List[str]:
    """`python -m cda_rsi.llm_agents.child <args>` with this interpreter."""
    return [sys.executable, "-m", "cda_rsi.llm_agents.child", *args]


def child_env(extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """The allowlisted environment (Phase 4's, #25: no tokens or keys), one thread each."""
    from cda_rsi.evolve.sandbox import child_env as allowlisted

    env = allowlisted(os.environ)
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    # The child imports cda_rsi from wherever this process does.
    import cda_rsi

    root = os.path.dirname(os.path.dirname(os.path.abspath(cda_rsi.__file__)))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    env.update(extra or {})
    return env
