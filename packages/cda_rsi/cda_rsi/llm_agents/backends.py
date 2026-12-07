"""Model backends for modes 1 and 2. They run in the LLM child process, never in the seat's.

    backend.identity() -> {"model": name, "digest": model digest}
    backend.complete(system, prompt, schema, seed, view) -> the model's raw text

- `OllamaBackend`: a local Ollama server on the loopback (`/api/chat` with the answer
  constrained to the JSON schema, temperature 0, a fixed seed). Any other host is refused, so
  a config cannot point a seat at a remote service.
- `FakeBackend`: canned behaviours for tests and smoke runs (`FAKES`), no model at all.
- API backends (`deepseek`, `claude`, `openai`): refused unless `allow_api` is set (Huan's
  rule, 2026-12-07: no API calls without asking), and not wired even then.

A backend that cannot be reached raises `BackendDown`; the seat then stops the run rather than
pass quietly through every step.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Mapping, Optional

API_KINDS = ("deepseek", "claude", "openai")
LOOPBACK = ("127.0.0.1", "localhost", "::1")


class BackendDown(RuntimeError):
    """The model server could not be reached."""


class ApiNotAllowed(PermissionError):
    """An API backend was configured without `allow_api`."""


class Backend:
    name = "backend"

    def identity(self) -> Dict[str, str]:  # pragma: no cover - interface
        raise NotImplementedError

    def complete(
        self,
        system: str,
        prompt: str,
        schema: Mapping[str, Any],
        seed: int,
        view: Optional[Mapping[str, Any]] = None,
    ) -> str:  # pragma: no cover - interface
        raise NotImplementedError


def _loopback_url(url: str) -> str:
    host = urllib.parse.urlparse(url).hostname
    if host not in LOOPBACK:
        raise ValueError(f"the local backend must be on the loopback, got host {host!r}")
    return url.rstrip("/")


class OllamaBackend(Backend):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout_s: float = 30.0, opener=None):
        if not model:
            raise ValueError("ollama backend: set backend.model (e.g. a 4B instruct model)")
        self.url = _loopback_url(url)
        self.model = model
        self.timeout_s = float(timeout_s)
        self._open = opener or urllib.request.urlopen
        self._digest: Optional[str] = None

    def _call(self, path: str, payload: Optional[dict] = None) -> dict:
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(
            self.url + path, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with self._open(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read().decode())
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            raise BackendDown(f"ollama at {self.url} is not answering: {exc}") from None

    def identity(self) -> Dict[str, str]:
        if self._digest is None:
            tags = self._call("/api/tags")
            for m in tags.get("models", []):
                if m.get("name") == self.model or m.get("model") == self.model:
                    self._digest = str(m.get("digest"))
                    break
            else:
                raise BackendDown(f"ollama has no model {self.model!r}; pull it first")
        return {"model": self.model, "digest": f"ollama:{self.model}@{self._digest}"}

    def complete(self, system, prompt, schema, seed, view=None) -> str:
        out = self._call(
            "/api/chat",
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                "format": dict(schema),
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "seed": int(seed)},
            },
        )
        return str((out.get("message") or {}).get("content", ""))


# --- fakes ----------------------------------------------------------------------------------


def _mm_echo(view: Mapping[str, Any]) -> dict:
    """The panel's `mm_tight` (half spread 1, 1 contract, inventory 50, refresh every 8) as an
    intent from the view alone: a fake LLM that should score exactly as `mm_tight` does."""
    t = int(view["step"]) + 1
    pos = int(view["position"])
    if t % 8 == 0:
        return {"action": "cancel_buys" if (t // 8) % 2 else "cancel_sells"}
    if pos > 50:
        return {"action": "sell", "order": "limit", "ticks": 0, "offset": "join", "size": 1}
    if pos < -50:
        return {"action": "buy", "order": "limit", "ticks": 0, "offset": "join", "size": 1}
    side = "buy" if t % 2 else "sell"
    return {"action": side, "order": "limit", "ticks": 1, "offset": "join", "size": 1}


def _hashy(view: Mapping[str, Any], prompt: str) -> dict:
    """A deterministic answer that depends on the whole prompt: different every step."""
    h = sum(prompt.encode()) % 7
    return [
        {"action": "pass"},
        {"action": "buy", "order": "market"},
        {"action": "sell", "order": "market"},
        {"action": "buy", "order": "limit", "ticks": 1},
        {"action": "sell", "order": "limit", "ticks": 1},
        {"action": "cancel_buys"},
        {"action": "cancel_sells"},
    ][h]


FAKES: Dict[str, Callable[[Mapping[str, Any], str], Any]] = {
    "pass": lambda view, prompt: {"action": "pass"},
    "mm_echo": lambda view, prompt: _mm_echo(view),
    "hashy": _hashy,
    "garbage": lambda view, prompt: "I think you should buy!",
    "long_stance": lambda view, prompt: {"bias": "long", "half_spread": 1, "max_inventory": 40},
    "stance_cycle": lambda view, prompt: {
        "bias": ("long", "short", "flat")[(int(view["step"]) // 64) % 3],
        "half_spread": 1 + (int(view["step"]) // 64) % 3,
        "max_inventory": 30,
    },
}


class FakeBackend(Backend):
    name = "fake"

    def __init__(self, fake: str, delay_s: float = 0.0, down: bool = False):
        if fake not in FAKES:
            raise ValueError(f"unknown fake {fake!r}; known: {sorted(FAKES)}")
        self.fake = fake
        self.delay_s = float(delay_s)
        self.down = bool(down)

    def identity(self) -> Dict[str, str]:
        if self.down:
            raise BackendDown("fake backend configured down")
        return {"model": f"fake:{self.fake}", "digest": f"fake:{self.fake}"}

    def complete(self, system, prompt, schema, seed, view=None) -> str:
        if self.down:
            raise BackendDown("fake backend configured down")
        if self.delay_s:
            time.sleep(self.delay_s)
        out = FAKES[self.fake](view or {}, prompt)
        return out if isinstance(out, str) else json.dumps(out)


def build(cfg: Mapping[str, Any]) -> Backend:
    """A backend from a `backend` settings block (`config.DEFAULTS["backend"]` and its keys)."""
    kind = cfg.get("kind", "ollama")
    if kind in API_KINDS:
        if not cfg.get("allow_api"):
            raise ApiNotAllowed(
                f"backend {kind!r} is a paid API: set allow_api only with Huan's OK "
                "(LLM agents plan, 2026-12-07)"
            )
        raise NotImplementedError(f"API backend {kind!r} is not wired yet; it waits for Huan's OK")
    if kind == "ollama":
        return OllamaBackend(
            cfg.get("url", "http://127.0.0.1:11434"),
            cfg.get("model", ""),
            float(cfg.get("http_timeout_s", 30.0)),
        )
    if kind == "fake":
        return FakeBackend(
            cfg.get("fake", "pass"), cfg.get("delay_s", 0.0), bool(cfg.get("down", False))
        )
    raise ValueError(f"unknown backend kind {kind!r}")
