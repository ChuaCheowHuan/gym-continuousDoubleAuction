"""Settings of the LLM agents: per mode, where it may play (`use`) and how much (`train_share`).

`use` is `eval` (scored as a candidate only), `train` (training opponent only) or `both`.
`train_share` is the share of opponent-seat draws the mode's members take in a curriculum
state (`curriculum.add_members`). Scoring under `eval` is unofficial (`harness.py`) until the
evaluator learns the external seat kind (milestone M6, a re-freeze Huan approves).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, Mapping, Optional

from cda_rsi import isolation

USES = ("eval", "train", "both")
SIZES = ("noise", "asked")

DEFAULTS: Dict[str, Any] = {
    # Mode 1: one intent every `act_every` steps; repeats its last intent in between.
    "step": {
        "use": "both",
        "train_share": 0.02,
        "act_every": 1,
        "timeout_s": 2.0,
        "max_fallback_share": 0.05,
    },
    # Mode 2: a stance every `every` steps, applied `delay` steps after it was asked for.
    "stance": {
        "use": "both",
        "train_share": 0.25,
        "every": 64,
        "delay": 8,
        "timeout_s": 10.0,
        "max_fallback_share": 0.05,
    },
    # Mode 3: Claude-written bots. Per-step compute budget, enforced in the child.
    "bot": {
        "use": "both",
        "train_share": 0.5,
        "budget_mean_ms": 1.0,
        "budget_max_ms": 50.0,
        "max_overruns": 10,
        "timeout_s": 2.0,
        "limits": {"cpu_s": 4 * 3600, "memory_gb": 2.0, "file_mb": 1},
        # OS-level isolation of the bot child (`cda_rsi.isolation`, #26): `process` is the
        # POSIX child alone (refused on Windows); `bwrap`, `wsl` or `docker` wall it off.
        "isolation": copy.deepcopy(isolation.DEFAULTS),
    },
    # Every seat: the hard inventory limit the seat enforces whatever the agent asks.
    "max_position": 60,
    # The model server. Only `ollama` on the loopback is wired. `allow_api` stays false: no
    # API is called without Huan's OK (2026-12-07), and API backends are not wired even then.
    "backend": {
        "kind": "ollama",
        "url": "http://127.0.0.1:11434",
        "model": "",
        "allow_api": False,
        "seed": 0,
    },
}


def merged(over: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """`DEFAULTS` with `over` merged in (dicts recursively), validated."""
    out = copy.deepcopy(DEFAULTS)

    def merge(a: Dict[str, Any], b: Mapping[str, Any], path: str) -> None:
        for k, v in b.items():
            if k not in a:
                raise ValueError(f"llm_agents: unknown setting {path}{k!r}")
            if isinstance(a[k], dict) and isinstance(v, Mapping):
                merge(a[k], v, f"{path}{k}.")
            else:
                a[k] = copy.deepcopy(v)

    merge(out, over or {}, "")
    validate(out)
    return out


def validate(cfg: Mapping[str, Any]) -> None:
    for mode in ("step", "stance", "bot"):
        m = cfg[mode]
        if m["use"] not in USES:
            raise ValueError(f"llm_agents: {mode}.use must be one of {USES}, got {m['use']!r}")
        if not 0.0 <= float(m["train_share"]) <= 1.0:
            raise ValueError(f"llm_agents: {mode}.train_share must be in [0, 1]")
        if float(m["timeout_s"]) <= 0:
            raise ValueError(f"llm_agents: {mode}.timeout_s must be positive")
    if int(cfg["step"]["act_every"]) < 1:
        raise ValueError("llm_agents: step.act_every must be at least 1")
    st = cfg["stance"]
    if int(st["every"]) < 1 or int(st["delay"]) < 0:
        raise ValueError("llm_agents: stance.every must be >= 1 and stance.delay >= 0")
    isolation.settings(cfg["bot"]["isolation"])
    if int(cfg["max_position"]) < 1:
        raise ValueError("llm_agents: max_position must be at least 1")


def allows(cfg: Mapping[str, Any], mode: str, role: str) -> bool:
    """Whether `mode` may play in `role` (`eval` or `train`) under its `use` setting."""
    use = cfg[mode]["use"]
    return use == "both" or use == role
