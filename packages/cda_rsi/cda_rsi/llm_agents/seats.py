"""The external seats: an LLM or a bot behind the evaluator's policy calls.

Every seat is an `opponents.Policy` (`reset(seed)`, `act(env, index, obs)`), so it plays in the
evaluator's play loop (`harness.py`) and in the `rsi_curriculum` wrapper's opponent seats. On
each step the seat builds its public view (`view.py`), gets an intent from its agent, and turns
it into an action itself (`intents.to_action`): the agent never touches the env, the order size
or the inventory limit.

- `BotSeat` (`llm_bot`, mode 3): a Claude-written bot in a sandboxed child. Over its per-step
  budget (`budget_max_ms`) it passes that step; after `max_overruns`, or a mean over
  `budget_mean_ms`, or a timeout, or a crash, it is disqualified and passes for the rest of the
  run.
- `StepSeat` (`llm_step`, mode 1): an LLM picks an intent every `act_every` steps.
- `StanceSeat` (`llm_stance`, mode 2): an LLM sets a stance every `every` steps, applied `delay`
  steps after it was asked for; `stance.StanceRule` trades on it.

A **fallback** is a step where the agent's answer could not be used: a timeout, an answer that
is not a valid intent or stance, a bot error. Mode 1 passes and mode 2 keeps its last stance.
`stats()["invalid"]` is true once fallbacks pass `max_fallback_share` of the calls: such a run
is not a result. A model server that cannot be reached raises `BackendDown` and stops the run.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Mapping, Optional

import numpy as np

from cda_rsi.evaluator.opponents import Policy
from cda_rsi import isolation as iso_mod
from cda_rsi.llm_agents import config as cfg_mod
from cda_rsi.llm_agents import intents, prompts, stance as stance_mod, transcript as tr
from cda_rsi.llm_agents import transport as tp
from cda_rsi.llm_agents import view as view_mod
from cda_rsi.llm_agents.backends import BackendDown

KINDS = ("llm_bot", "llm_step", "llm_stance")
MODE_OF = {"llm_bot": "bot", "llm_step": "step", "llm_stance": "stance"}


class SandboxUnsupported(RuntimeError):
    """This platform cannot hold a bot (no POSIX resource limits): run bots in the cloud or,
    once cda_rsi #26 is decided, in Docker."""


class ExternalSeat(Policy):
    kind = "external"

    def __init__(
        self,
        name: str,
        sizes: str = "noise",
        max_position: int = 60,
        max_fallback_share: float = 0.05,
        trace: bool = False,
    ):
        if sizes not in cfg_mod.SIZES:
            raise ValueError(f"sizes must be one of {cfg_mod.SIZES}, got {sizes!r}")
        self.name = name
        self.sizes = sizes
        self.max_position = int(max_position)
        self.max_fallback_share = float(max_fallback_share)
        self.tracker = view_mod.PrintTracker()
        self.trace_on = bool(trace)
        self.trace: List[tuple] = []
        self._rng = np.random.default_rng(0)
        self._caps: Optional[Dict[str, int]] = None
        self._t = 0
        self.counts: Dict[str, int] = {
            "calls": 0,
            "fallbacks": 0,
            "pass": 0,
            "market": 0,
            "limit": 0,
            "cancel": 0,
            "clamped": 0,
            "contracts": 0,
        }

    # -- what the subclasses provide ------------------------------------------------------

    def _reset_agent(self, seed: int) -> None:
        pass

    def _decide(self, view: Dict[str, Any]) -> Dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def close(self) -> None:
        pass

    # -- the policy calls -----------------------------------------------------------------

    def reset(self, seed: int) -> None:
        self._rng = np.random.default_rng(seed)
        self._t = 0
        self._caps = None
        self.tracker.reset()
        self.trace = []
        self._reset_agent(int(seed))

    def _fallback(self) -> None:
        self.counts["fallbacks"] += 1

    def act(self, env, index, obs):
        if self._caps is None:
            self._caps = view_mod.size_caps(env)
        v = view_mod.build(env, index, self.tracker, self._t, self.max_position, self._caps)
        intent = self._decide(v)
        action, info = intents.to_action(
            env, intent, v["position"], self.max_position, self._caps, self.sizes, self._rng
        )
        self.counts[info["applied"]] += 1
        self.counts["contracts"] += int(info["contracts"])
        self.counts["clamped"] += int(bool(info.get("clamped")))
        if self.trace_on:
            side = intents.side_of(intent) if info["applied"] in ("market", "limit") else 0
            self.trace.append((v["position"], v["mid"], side, info["applied"], info["contracts"]))
        self._t += 1
        return action

    def stats(self) -> Dict[str, Any]:
        c = dict(self.counts)
        share = c["fallbacks"] / c["calls"] if c["calls"] else 0.0
        return {
            **c,
            "fallback_share": share,
            "invalid": share > self.max_fallback_share,
            "identity": self.identity(),
        }

    def identity(self) -> Dict[str, Any]:
        return {"name": self.name, "kind": self.kind}


# --- mode 3 -----------------------------------------------------------------------------------


def _limits_preexec(limits: Mapping[str, Any]):
    from cda_rsi.evolve import sandbox

    if not sandbox.limits_supported():
        raise SandboxUnsupported(
            "an LLM-written bot needs POSIX resource limits, which this platform lacks; "
            "run bots in the cloud container (LLM agents plan, safety; cda_rsi #26)"
        )
    return sandbox._limit_fn(dict(limits))


class BotSeat(ExternalSeat):
    kind = "llm_bot"

    def __init__(
        self,
        name: str,
        path: str,
        sha256: str,
        budget_mean_ms: float = 1.0,
        budget_max_ms: float = 50.0,
        max_overruns: int = 10,
        timeout_s: float = 2.0,
        limits: Optional[Mapping[str, Any]] = None,
        transport: Optional[tp.Transport] = None,
        allow_inprocess: bool = False,
        isolation: Optional[Mapping[str, Any]] = None,
        **kw,
    ):
        kw["sizes"] = "noise"  # a bot never picks its sizes (the size tell)
        super().__init__(name, **kw)
        self.path = os.path.abspath(path)
        self.sha256 = sha256
        self.budget_mean_ms = float(budget_mean_ms)
        self.budget_max_ms = float(budget_max_ms)
        self.max_overruns = int(max_overruns)
        self.timeout_s = float(timeout_s)
        self.limits = dict(cfg_mod.DEFAULTS["bot"]["limits"], **(limits or {}))
        self.isolation = iso_mod.settings(isolation)
        if isinstance(transport, tp.InProcess) and not allow_inprocess:
            raise ValueError("a bot runs in-process only in tests (allow_inprocess)")
        self._transport = transport
        self.disqualified: Optional[str] = None
        self.overruns = 0
        self.compute_ms = 0.0
        self.errors: List[str] = []

    def _start(self) -> tp.Transport:
        if self._transport is None:
            argv = tp.child_argv("bot", self.path, self.sha256)
            cwd = os.path.dirname(self.path)
            if self.isolation["backend"] == "process":
                pre = _limits_preexec(self.limits)
                self._transport = tp.Subprocess(argv, env=tp.child_env(), preexec_fn=pre, cwd=cwd)
            else:
                # Walled off (#26): the bot file read-only, nothing writable but a private
                # /tmp, no network; the limits are applied inside, so this runs from Windows.
                why = iso_mod.available(self.isolation)
                if why:
                    raise iso_mod.IsolationUnavailable(why)
                plan = iso_mod.wrap(
                    argv,
                    cfg=self.isolation,
                    cwd=cwd,
                    env=tp.child_env(),
                    ro=[cwd],
                    limits=self.limits,
                )
                self._plan = plan
                self._transport = tp.Subprocess(plan.argv, env=plan.env, cwd=plan.cwd)
            hello = self._transport.request({"op": "hello"}, max(self.timeout_s, 30.0))
            if hello.get("identity", {}).get("bot_sha256") != self.sha256:
                self._disqualify(f"bot refused to load: {hello.get('detail', hello)}")
        return self._transport

    def _disqualify(self, why: str) -> None:
        if self.disqualified is None:
            self.disqualified = why
        if self._transport is not None:
            getattr(self._transport, "kill", self._transport.close)()
            self._transport = None
        plan = getattr(self, "_plan", None)
        if plan is not None:
            plan.kill()  # a container outlives its killed client
            self._plan = None

    def _reset_agent(self, seed):
        if self.disqualified:
            return
        try:
            child = self._start()
            if self.disqualified:
                return
            reply = child.request({"op": "reset", "seed": seed}, max(self.timeout_s, 5))
        except (tp.ChildTimeout, tp.ChildDied) as exc:
            self._disqualify(f"start or reset: {exc}")
            return
        if "error" in reply:
            self._disqualify(f"reset raised: {reply.get('detail')}")

    def _decide(self, v):
        self.counts["calls"] += 1
        if self.disqualified:
            return intents.PASS_INTENT
        try:
            reply = self._transport.request({"op": "act", "view": v}, self.timeout_s)
        except tp.ChildTimeout:
            self._fallback()
            self._disqualify(f"no answer in {self.timeout_s} s")
            return intents.PASS_INTENT
        except tp.ChildDied as exc:
            self._fallback()
            self._disqualify(f"child died: {exc}")
            return intents.PASS_INTENT
        if "error" in reply:
            self._fallback()
            if len(self.errors) < 5:
                self.errors.append(str(reply.get("detail")))
            return intents.PASS_INTENT
        ms = float(reply.get("compute_ms", 0.0))
        self.compute_ms += ms
        n = self.counts["calls"]
        if ms > self.budget_max_ms:
            self.overruns += 1
            self._fallback()
            if self.overruns >= self.max_overruns:
                self._disqualify(f"{self.overruns} steps over {self.budget_max_ms} ms")
            return intents.PASS_INTENT
        if n >= 64 and self.compute_ms / n > self.budget_mean_ms:
            self._disqualify(f"mean {self.compute_ms / n:.3f} ms per step > {self.budget_mean_ms}")
            return intents.PASS_INTENT
        try:
            caps = v["size_caps"]
            return intents.parse_intent(
                reply.get("intent"), v["ticks_max"], max(caps["market"], caps["limit"])
            )
        except intents.InvalidAnswer as exc:
            self._fallback()
            if len(self.errors) < 5:
                self.errors.append(f"invalid intent: {exc}")
            return intents.PASS_INTENT

    def close(self):
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def identity(self):
        return {"name": self.name, "kind": self.kind, "bot_sha256": self.sha256}

    def stats(self):
        out = super().stats()
        n = max(1, self.counts["calls"])
        out.update(
            disqualified=self.disqualified,
            overruns=self.overruns,
            mean_compute_ms=self.compute_ms / n,
            errors=list(self.errors),
        )
        return out


# --- modes 1 and 2 ----------------------------------------------------------------------------


def _seed_of(key: str) -> int:
    return int(key[:8], 16)


class LLMSeat(ExternalSeat):
    """What modes 1 and 2 share: the child, the transcript, one call."""

    mode = "step"

    def __init__(
        self,
        name: str,
        backend: Mapping[str, Any],
        transcript: Optional[str] = None,
        transcript_mode: str = "off",
        model_digest: Optional[str] = None,
        timeout_s: float = 2.0,
        transport: Optional[tp.Transport] = None,
        **kw,
    ):
        super().__init__(name, **kw)
        self.backend_cfg = dict(backend)
        self.timeout_s = float(timeout_s)
        self.transcript = tr.Transcript(
            transcript, transcript_mode, prompts.PROMPT_VERSION, self.mode, model_digest
        )
        self._transport = transport
        self._bound = False
        self.timeouts = 0

    def _child(self) -> tp.Transport:
        if self._transport is None:
            from cda_rsi.llm_agents import backends

            backends.build(self.backend_cfg)  # refuses an API backend before anything starts
            self._transport = tp.Subprocess(
                tp.child_argv("llm", json.dumps(self.backend_cfg)), env=tp.child_env()
            )
        return self._transport

    def _bind(self) -> None:
        if self._bound:
            return
        if self.transcript.mode == "replay":
            if not self.transcript.model_digest:
                raise tr.TranscriptMismatch("a replay transcript must name its model digest")
        else:
            reply = self._child().request({"op": "hello"}, max(self.timeout_s, 30.0))
            if reply.get("error") == "backend_down":
                raise BackendDown(reply.get("detail"))
            digest = reply["identity"]["digest"]
            self.transcript.bind(digest)
            if self.transcript.mode == "off":
                self.transcript.model_digest = digest
        self._bound = True

    def _reset_agent(self, seed):
        self._bind()

    def _call(self, v: Dict[str, Any], extra: Mapping[str, Any] = ()) -> Optional[Any]:
        """The model's parsed JSON answer, or None (a fallback, already counted)."""
        self.counts["calls"] += 1
        q = prompts.ask(self.mode, v, getattr(self, "every", 64), getattr(self, "delay", 8), extra)
        k = self.transcript.key(q["system"], q["prompt"])
        hit = self.transcript.get(k)
        if hit is not None:
            text, fallback = hit["answer"], hit["fallback"]
        else:
            fallback = None
            try:
                reply = self._child().request(
                    {**q, "op": "complete", "seed": _seed_of(k), "view": v}, self.timeout_s
                )
            except tp.ChildTimeout:
                reply = None
            if reply is None:
                text, fallback = None, "timeout"
                self.timeouts += 1
            elif reply.get("error") == "backend_down":
                raise BackendDown(reply.get("detail"))
            elif "error" in reply:
                text, fallback = None, f"error: {reply.get('detail')}"
            else:
                text = reply.get("text")
            self.transcript.put(k, text, fallback)
        if fallback is not None or text is None:
            self._fallback()
            return None
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            self._fallback()
            return None

    def identity(self):
        return {"name": self.name, "kind": self.kind, **self.transcript.identity()}

    def close(self):
        if self._transport is not None:
            self._transport.close()
            self._transport = None


class StepSeat(LLMSeat):
    kind = "llm_step"
    mode = "step"

    def __init__(self, name: str, backend: Mapping[str, Any], act_every: int = 1, **kw):
        super().__init__(name, backend, **kw)
        self.act_every = int(act_every)
        self._last: Dict[str, Any] = dict(intents.PASS_INTENT)

    def _reset_agent(self, seed):
        super()._reset_agent(seed)
        self._last = dict(intents.PASS_INTENT)

    def _decide(self, v):
        if self._t % self.act_every:
            return self._last
        obj = self._call(v)
        intent = intents.PASS_INTENT
        if obj is not None:
            caps = v["size_caps"]
            try:
                intent = intents.parse_intent(
                    obj, v["ticks_max"], max(caps["market"], caps["limit"])
                )
            except intents.InvalidAnswer:
                self._fallback()
        self._last = intent
        return intent


class StanceSeat(LLMSeat):
    kind = "llm_stance"
    mode = "stance"

    def __init__(
        self, name: str, backend: Mapping[str, Any], every: int = 64, delay: int = 8, **kw
    ):
        kw.setdefault("timeout_s", 10.0)
        super().__init__(name, backend, **kw)
        self.every = int(every)
        self.delay = int(delay)
        self.rule = stance_mod.StanceRule()
        self.stance: Dict[str, Any] = dict(stance_mod.DEFAULT_STANCE)
        self._pending: List[tuple] = []
        self.history: List[tuple] = []

    def _reset_agent(self, seed):
        super()._reset_agent(seed)
        self.stance = dict(stance_mod.DEFAULT_STANCE)
        self.stance["max_inventory"] = min(self.stance["max_inventory"], self.max_position)
        self._pending = []
        self.history = []

    def _decide(self, v):
        t = self._t
        if t % self.every == 0:
            obj = self._call(v, {"stance_in_force": self.stance})
            if obj is not None:
                try:
                    new = intents.parse_stance(obj, self.max_position)
                    self._pending.append((t + self.delay, new))
                except intents.InvalidAnswer:
                    self._fallback()
        while self._pending and self._pending[0][0] <= t:
            self.stance = self._pending.pop(0)[1]
            self.history.append((t, dict(self.stance)))
        return self.rule.intent(self.stance, v["position"], t + 1)


# --- building seats from specs ----------------------------------------------------------------


def build(
    spec: Mapping[str, Any],
    role: str,
    settings: Optional[Mapping[str, Any]] = None,
    **overrides,
) -> ExternalSeat:
    """The seat a member or candidate spec names.

    `spec` is `{"name", "kind": "llm_bot" | "llm_step" | "llm_stance", "params": {...}}`; `role`
    is `train` (a curriculum opponent: sizes are always drawn as noise traders' are) or `eval`
    (a candidate in `harness.py`). The mode's `use` setting must allow the role.
    """
    if role not in ("train", "eval"):
        raise ValueError(f"role must be 'train' or 'eval', got {role!r}")
    kind = spec["kind"]
    if kind not in KINDS:
        raise ValueError(f"unknown external seat kind {kind!r}; known: {KINDS}")
    cfg = cfg_mod.merged(settings)
    mode = MODE_OF[kind]
    if not cfg_mod.allows(cfg, mode, role):
        raise PermissionError(
            f"{kind} has use {cfg[mode]['use']!r}: it may not play in role {role!r}"
        )
    params = dict(spec.get("params") or {})
    params.update(overrides)
    name = spec.get("name", kind)
    m = cfg[mode]
    common = {"max_position": int(params.pop("max_position", cfg["max_position"]))}
    if kind == "llm_bot":
        return BotSeat(
            name,
            params.pop("path"),
            params.pop("sha256"),
            budget_mean_ms=m["budget_mean_ms"],
            budget_max_ms=m["budget_max_ms"],
            max_overruns=m["max_overruns"],
            timeout_s=m["timeout_s"],
            limits=m["limits"],
            isolation=m["isolation"],
            **common,
            **params,
        )
    sizes = "noise" if role == "train" else params.pop("sizes", "asked")
    params.pop("sizes", None)
    backend = dict(cfg["backend"], **params.pop("backend", {}))
    backends_ok = {"max_fallback_share": m["max_fallback_share"], "timeout_s": m["timeout_s"]}
    backends_ok.update({k: params.pop(k) for k in list(params) if k in backends_ok})
    if role == "train" and params.get("transcript_mode") == "replay":
        raise ValueError("training records transcripts for audit; it never replays them")
    if kind == "llm_step":
        return StepSeat(
            name,
            backend,
            act_every=int(params.pop("act_every", m["act_every"])),
            sizes=sizes,
            **backends_ok,
            **common,
            **params,
        )
    return StanceSeat(
        name,
        backend,
        every=int(params.pop("every", m["every"])),
        delay=int(params.pop("delay", m["delay"])),
        sizes=sizes,
        **backends_ok,
        **common,
        **params,
    )
