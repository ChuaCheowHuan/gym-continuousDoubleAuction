"""The two LLM roles behind L3 (plan §5.1), behind one interface.

    backend.complete(prompt, system) -> Completion(text, cost_usd, model)

- **Mutator** (`DeepSeekAPI`): many small, cheap edits. The DeepSeek chat-completions API,
  called directly with the key in `DEEPSEEK_API_KEY` (the plan's default; `dsh` comes later).
  Each call's token usage is priced and added to a `SpendMeter`; a call that would pass the
  generation's cap raises `BudgetExhausted` instead of being sent.
- **Architect** (`ClaudeCodeArchitect`): large or multi-file changes and edits to the proposer
  itself. Claude Code run headless (`claude -p`) on the Claude Pro subscription. The paid API is
  never used: the subprocess runs with `ANTHROPIC_API_KEY` and every other Anthropic API
  credential removed from its environment, so Claude Code can only use the subscription login.
  When the subscription's limit is hit it raises `QuotaPaused`, and the loop pauses (it never
  falls back to another model for architect work).
- `DshMutator` is the slot for DeepSeek Harness once it has a scriptable entry point.
- `ScriptedLLM` answers from a list or a function, for tests and dry runs.

**Locked.** Every real backend above is refused while `REAL_BACKENDS_LOCKED` is true, because a
candidate run is not yet isolated from the loop's files (#23, #26): `build` raises
`IsolationRequired`, and so does each real backend's own transport. `ScriptedLLM`, the disabled
architect (`driver: "none"`) and injected test transports keep working.

Nothing here runs in the candidate's sandbox: the proposer runs in the loop's process, and only
its answer (a file) crosses into the sandbox, after `guard` has checked it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Union


class QuotaPaused(RuntimeError):
    """The architect's subscription limit was reached: pause, do not fall back."""


class BudgetExhausted(RuntimeError):
    """The mutator's spend cap for this generation is used up."""


class IsolationRequired(RuntimeError):
    """A real LLM backend was asked for while Phase 4 is locked (`REAL_BACKENDS_LOCKED`)."""


#: Phase 4 (L3) is locked to scripted backends until candidate runs have OS-level isolation.
#: The static guard is a blocklist and cannot be complete (#23); the sandbox runs a candidate as
#: the loop's own user, so an accepted candidate could rewrite the evaluator and its digest.
#: Unlock only in the reviewed change that lands the isolation chosen in #26, with that
#: isolation's tests, and run L3 only with the project owner's approval.
REAL_BACKENDS_LOCKED = True

LOCK_MESSAGE = (
    "Phase 4 is locked: real LLM backends (DeepSeek API, dsh, the Claude Code architect) are "
    "refused until candidate runs have OS-level isolation. The AST guard cannot stop every "
    "escape (cda_rsi #23), and the sandbox runs a candidate as the loop's own user, so it could "
    "rewrite the evaluator and FROZEN.sha256. To unlock: implement the isolation chosen in "
    "cda_rsi #26 (read-only repository and evaluator, only the run directory writable, no "
    "network), then set REAL_BACKENDS_LOCKED = False in cda_rsi/evolve/llm.py in the same "
    "reviewed change; running L3 also needs the project owner's approval. Tests and dry runs "
    "pass ScriptedLLM backends to Loop(root, backends=...)."
)


def require_unlocked(what: str) -> None:
    """Raise `IsolationRequired` for `what`, a real backend, while Phase 4 is locked."""
    if REAL_BACKENDS_LOCKED:
        raise IsolationRequired(f"{what}: {LOCK_MESSAGE}")


class LLMError(RuntimeError):
    """A call failed for a reason that is not a quota (bad answer, network, exit code)."""


@dataclass
class Completion:
    text: str
    cost_usd: float = 0.0
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


class SpendMeter:
    """Dollars spent on the mutator, against a cap that the loop resets each generation."""

    def __init__(self, cap_usd: Optional[float]):
        self.cap_usd = cap_usd
        self.spent_usd = 0.0
        self._lock = threading.Lock()

    def check(self, estimate_usd: float = 0.0) -> None:
        with self._lock:
            if self.cap_usd is not None and self.spent_usd + estimate_usd > self.cap_usd:
                raise BudgetExhausted(
                    f"mutator spend {self.spent_usd:.4f} USD + {estimate_usd:.4f} would pass "
                    f"the cap {self.cap_usd:.4f} USD"
                )

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent_usd += float(usd)

    def reset(self) -> None:
        with self._lock:
            self.spent_usd = 0.0


class Backend:
    role = "mutator"
    name = "backend"

    def complete(self, prompt: str, system: str = "") -> Completion:  # pragma: no cover
        raise NotImplementedError


#: The DeepSeek API's defaults. Prices are per million tokens, in USD, and are settings, not
#: facts: check the current price list and set `price_in` / `price_out` in the Phase 4 config.
DEEPSEEK_DEFAULTS = {
    "url": "https://api.deepseek.com/chat/completions",
    "model": "deepseek-chat",
    "price_in": 0.27,
    "price_out": 1.10,
    "max_tokens": 4096,
    "temperature": 0.8,
    "timeout_s": 180.0,
    "key_env": "DEEPSEEK_API_KEY",
}


def _post_json(url: str, payload: dict, headers: Dict[str, str], timeout: float) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        return json.loads(resp.read().decode())


class DeepSeekAPI(Backend):
    role = "mutator"
    name = "deepseek_api"

    def __init__(
        self,
        meter: SpendMeter,
        settings: Optional[dict] = None,
        post: Callable[..., dict] = _post_json,
        environ: Optional[Dict[str, str]] = None,
    ):
        self.cfg = dict(DEEPSEEK_DEFAULTS, **(settings or {}))
        self.meter = meter
        self._post = post
        env = os.environ if environ is None else environ
        self._key = env.get(self.cfg["key_env"], "")

    def _cost(self, tin: int, tout: int) -> float:
        return (tin * self.cfg["price_in"] + tout * self.cfg["price_out"]) / 1e6

    def complete(self, prompt: str, system: str = "") -> Completion:
        if self._post is _post_json:
            require_unlocked("the DeepSeek API")
        if not self._key:
            raise LLMError(f"{self.cfg['key_env']} is not set")
        # The worst case of this call, so the cap holds before the call, not only after it.
        est_in = (len(prompt) + len(system)) // 3
        self.meter.check(self._cost(est_in, int(self.cfg["max_tokens"])))
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        payload = {
            "model": self.cfg["model"],
            "messages": messages,
            "max_tokens": int(self.cfg["max_tokens"]),
            "temperature": float(self.cfg["temperature"]),
        }
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        try:
            data = self._post(self.cfg["url"], payload, headers, float(self.cfg["timeout_s"]))
        except urllib.error.HTTPError as exc:
            if exc.code == 402:
                raise BudgetExhausted("DeepSeek account balance is exhausted (HTTP 402)") from exc
            raise LLMError(f"DeepSeek HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMError(f"DeepSeek request failed: {exc}") from exc
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"unexpected DeepSeek answer: {str(data)[:200]}") from None
        usage = data.get("usage") or {}
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = self._cost(tin, tout)
        self.meter.add(cost)
        return Completion(text, cost, self.cfg["model"], tin, tout)


class DshMutator(Backend):
    """DeepSeek Harness. Its README documents only a web UI (plan §5.1); until a scriptable
    entry point is confirmed and its version pinned, this driver refuses to run."""

    role = "mutator"
    name = "dsh"

    def __init__(self, command: Optional[Sequence[str]] = None):
        self.command = list(command or [])

    def complete(self, prompt: str, system: str = "") -> Completion:
        if not self.command:
            raise LLMError(
                "the dsh driver has no confirmed command line yet; use mutator.driver 'api'"
            )
        require_unlocked("the dsh mutator")
        proc = subprocess.run(
            self.command, input=(system + "\n\n" + prompt).strip(), capture_output=True, text=True
        )
        if proc.returncode != 0:
            raise LLMError(f"dsh exit {proc.returncode}: {proc.stderr[-300:]}")
        return Completion(proc.stdout, 0.0, "dsh")


#: Environment variables that would let Claude Code bill the paid API instead of the
#: subscription. All are removed from the architect's environment.
PAID_API_VARS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "AWS_BEARER_TOKEN_BEDROCK",
)

#: How a subscription limit shows in Claude Code's output. Matched case-insensitively.
QUOTA_PATTERNS = (
    r"usage limit",
    r"limit reached",
    r"rate.?limit",
    r"quota",
    r"out of (extra )?usage",
    r"resets? (at|in)",
)


def architect_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    env = dict(os.environ if environ is None else environ)
    for var in PAID_API_VARS:
        env.pop(var, None)
    return env


class ClaudeCodeArchitect(Backend):
    role = "architect"
    name = "claude_code"

    def __init__(
        self,
        binary: str = "claude",
        extra_args: Sequence[str] = (),
        timeout_s: float = 1800.0,
        run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
        environ: Optional[Dict[str, str]] = None,
    ):
        self.binary = binary
        self.extra_args = list(extra_args)
        self.timeout_s = timeout_s
        self._run = run
        self._environ = environ

    @staticmethod
    def is_quota(text: str) -> bool:
        return any(re.search(p, text, re.IGNORECASE) for p in QUOTA_PATTERNS)

    def complete(self, prompt: str, system: str = "") -> Completion:
        if self._run is subprocess.run:
            require_unlocked("the Claude Code architect")
        if self._run is subprocess.run and shutil.which(self.binary) is None:
            raise LLMError(f"{self.binary!r} is not on PATH (install Claude Code and log in)")
        # The prompt goes on stdin, which `claude -p` reads: one argument is capped at 128 KiB on
        # Linux, and a mutation prompt with six inspirations can be larger (#29).
        cmd = [self.binary, "-p", "--output-format", "json", *self.extra_args]
        if system:
            cmd += ["--append-system-prompt", system]
        # An empty working directory: the architect answers in text, and the loop alone writes
        # what the guard accepts.
        workdir = tempfile.mkdtemp(prefix="cda-rsi-architect-")
        try:
            proc = self._run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                env=architect_env(self._environ),
                cwd=workdir,
            )
        except subprocess.TimeoutExpired as exc:
            raise LLMError(f"architect timed out after {self.timeout_s}s") from exc
        except OSError as exc:  # e.g. E2BIG from a long system prompt: the loop carries on
            raise LLMError(f"architect could not start: {exc}") from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        out = (proc.stdout or "") + (proc.stderr or "")
        result: Union[dict, None] = None
        try:
            result = json.loads(proc.stdout) if proc.stdout.strip() else None
        except json.JSONDecodeError:
            result = None
        if proc.returncode != 0 or (isinstance(result, dict) and result.get("is_error")):
            text = (result or {}).get("result", "") if isinstance(result, dict) else ""
            if self.is_quota(text or out):
                raise QuotaPaused((text or out)[-300:])
            raise LLMError(f"architect exit {proc.returncode}: {(text or out)[-300:]}")
        text = result.get("result", "") if isinstance(result, dict) else proc.stdout
        return Completion(text, 0.0, "claude-code")


class ScriptedLLM(Backend):
    """Answers from `answers` in order (cycling), or from `fn(prompt)`. Records every prompt."""

    def __init__(
        self,
        answers: Optional[List[str]] = None,
        fn: Optional[Callable[[str], str]] = None,
        role: str = "mutator",
        cost_usd: float = 0.0,
        meter: Optional[SpendMeter] = None,
    ):
        self.answers = list(answers or [])
        self.fn = fn
        self.role = role
        self.name = f"scripted_{role}"
        self.cost_usd = cost_usd
        self.meter = meter
        self.prompts: List[str] = []
        self._i = 0

    def complete(self, prompt: str, system: str = "") -> Completion:
        if self.meter is not None:
            self.meter.check(self.cost_usd)
        self.prompts.append(prompt)
        if self.fn is not None:
            text = self.fn(prompt)
        else:
            text = self.answers[self._i % len(self.answers)]
            self._i += 1
        if isinstance(text, BaseException):
            raise text
        if self.meter is not None:
            self.meter.add(self.cost_usd)
        return Completion(text, self.cost_usd, self.name)


_FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)
_IDEA = re.compile(r"^\s*IDEA:\s*(.+)$", re.MULTILINE)


def extract_code(text: str) -> str:
    """The last fenced Python block of an answer (the complete new file)."""
    blocks = _FENCE.findall(text)
    if not blocks:
        raise LLMError("the answer has no fenced python block")
    return blocks[-1].strip() + "\n"


def extract_json(text: str) -> dict:
    """The JSON object after the last ```json fence. Decoded from the fence on rather than cut
    at the next ```, because a proposer's own prompt text contains fences."""
    starts = [m.end() for m in re.finditer(r"```json\s*\n", text)]
    if not starts:
        raise LLMError("the answer has no fenced json block")
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[starts[-1] :].lstrip())
    except json.JSONDecodeError as exc:
        raise LLMError(f"bad json block: {exc}") from None
    if not isinstance(obj, dict):
        raise LLMError("the json block is not an object")
    return obj


def extract_idea(text: str) -> str:
    m = _IDEA.search(text)
    return m.group(1).strip()[:300] if m else ""


def build(role: str, settings: dict, meter: SpendMeter) -> Backend:
    """A backend from the Phase 4 config's `mutator` or `architect` section. Every real
    backend raises `IsolationRequired` while `REAL_BACKENDS_LOCKED` is true."""
    driver = settings.get("driver")
    if role == "mutator":
        if driver in (None, "api"):
            require_unlocked("mutator driver 'api'")
            return DeepSeekAPI(meter, settings.get("api"))
        if driver == "dsh":
            require_unlocked("mutator driver 'dsh'")
            return DshMutator(settings.get("dsh_command"))
    if role == "architect":
        if driver in (None, "claude_code"):
            require_unlocked("architect driver 'claude_code'")
            return ClaudeCodeArchitect(
                settings.get("binary", "claude"),
                settings.get("extra_args", ()),
                float(settings.get("timeout_s", 1800.0)),
            )
        if driver == "none":
            return ScriptedLLM([QuotaPaused("architect disabled in config")], role="architect")
    raise ValueError(f"unknown {role} driver {driver!r}")
