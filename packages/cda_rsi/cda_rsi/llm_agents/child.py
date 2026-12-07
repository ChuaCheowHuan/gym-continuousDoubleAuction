"""The agent's side of an external seat: a child process that answers JSON lines on stdin.

    python -m cda_rsi.llm_agents.child llm '<backend settings JSON>'
    python -m cda_rsi.llm_agents.child bot <path> <sha256>

Requests (`id` is echoed in every reply):

- `{"op": "hello"}` -> `{"identity": {...}}`
- `{"op": "reset", "seed": n}` -> `{"ok": true}`
- llm: `{"op": "complete", "system", "prompt", "schema", "seed", "view"}` -> `{"text": ...}`
- bot: `{"op": "act", "view": {...}}` -> `{"intent": {...}, "compute_ms": x}`
- `{"op": "close"}` ends the process.

A failure is `{"error": kind, "detail": ...}`: `backend_down` (the seat stops the run), `bot`
(the bot raised or returned something that is not JSON). The child never sees the env: only
what the seat sends.

Network: an llm child may connect only to the loopback (its local model server); a bot child to
nothing. Both are installed before any other code runs.
"""

from __future__ import annotations

import json
import socket
import sys
import time
from typing import Any, Dict

_ORIGINAL_CONNECT = socket.socket.connect


def _loopback(address) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    return isinstance(host, str) and (host in ("localhost", "::1") or host.startswith("127."))


def block_network(allow_loopback: bool) -> None:
    def connect(self, address):
        if allow_loopback and self.family in (socket.AF_INET, socket.AF_INET6):
            if _loopback(address):
                return _ORIGINAL_CONNECT(self, address)
        raise PermissionError(f"network blocked in an agent child: {address!r}")

    def connect_ex(self, address):
        connect(self, address)
        return 0

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]


class LLMHandler:
    def __init__(self, backend_cfg: Dict[str, Any], backend=None):
        from cda_rsi.llm_agents import backends

        self._backends = backends
        self.backend = backend or backends.build(backend_cfg)

    def handle(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        rid = msg.get("id")
        op = msg.get("op")
        try:
            if op == "hello":
                return {"id": rid, "identity": self.backend.identity()}
            if op == "reset":
                return {"id": rid, "ok": True}
            if op == "complete":
                text = self.backend.complete(
                    msg["system"], msg["prompt"], msg["schema"], int(msg["seed"]), msg.get("view")
                )
                return {"id": rid, "text": text}
        except self._backends.BackendDown as exc:
            return {"id": rid, "error": "backend_down", "detail": str(exc)}
        return {"id": rid, "error": "protocol", "detail": f"unknown op {op!r}"}


class BotHandler:
    def __init__(self, source: str, sha256: str):
        from cda_rsi.llm_agents import botguard

        self.sha256 = sha256
        self.bot = botguard.load(source, sha256)

    def handle(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        rid = msg.get("id")
        op = msg.get("op")
        try:
            if op == "hello":
                return {"id": rid, "identity": {"bot_sha256": self.sha256}}
            if op == "reset":
                self.bot.reset(int(msg["seed"]))
                return {"id": rid, "ok": True}
            if op == "act":
                t0 = time.perf_counter()
                intent = self.bot.act(msg["view"])
                ms = (time.perf_counter() - t0) * 1000.0
                json.dumps(intent)
                return {"id": rid, "intent": intent, "compute_ms": ms}
        except Exception as exc:  # noqa: BLE001 - any failure of untrusted code is reported
            return {"id": rid, "error": "bot", "detail": f"{type(exc).__name__}: {exc}"[:500]}
        return {"id": rid, "error": "protocol", "detail": f"unknown op {op!r}"}


class Refused:
    """Answers every request with why the bot did not load."""

    def __init__(self, detail: str):
        self.detail = detail

    def handle(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": msg.get("id"), "error": "bot_rejected", "detail": self.detail}


def serve(handler, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("op") == "close":
            break
        reply = handler.handle(msg)
        stdout.write(json.dumps(reply, default=float) + "\n")
        stdout.flush()


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    kind = argv[0] if argv else ""
    if kind == "llm":
        block_network(allow_loopback=True)
        handler: Any = LLMHandler(json.loads(argv[1]))
    elif kind == "bot":
        block_network(allow_loopback=False)
        with open(argv[1]) as fh:
            source = fh.read()
        # The protocol owns stdout: anything the bot writes goes to stderr instead.
        out, sys.stdout = sys.stdout, sys.stderr
        try:
            handler = BotHandler(source, argv[2])
        except Exception as exc:  # noqa: BLE001 - a refused or broken bot is reported, not run
            handler = Refused(f"{type(exc).__name__}: {exc}"[:500])
        serve(handler, stdout=out)
        return 0
    else:
        print("usage: child llm <backend JSON> | child bot <path> <sha256>", file=sys.stderr)
        return 2
    serve(handler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
