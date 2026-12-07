"""The prompts of modes 1 and 2: a fixed system prompt and a compact table of the view.

The system prompt is the same on every call of a run, so a model server can keep it cached and
re-read only the table. `PROMPT_VERSION` is part of every transcript key: change any text here
and bump it, or a replay would answer new prompts with old answers.

The prompts describe the market a seat sees and nothing it does not: no hidden value, no
background trader types, no order sizes of other traders beyond what the tape shows.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Mapping

from cda_rsi.llm_agents import intents

PROMPT_VERSION = "llm-agents-v1"

_COMMON = """You trade one futures-like contract in a simulated limit order book against other
traders. Prices are in ticks relative to the current mid price. Each step you see the book
(10 levels a side), the newest prints on the tape and your own account. Your position is
valued at what the book would pay for it at the end, so a position the book cannot absorb is
worth less than its mark. Your inventory is limited to +-{max_position} contracts.
"""

STEP_SYSTEM = (
    _COMMON
    + """
Answer with ONE order as a JSON object and nothing else:
  {{"action": "buy"|"sell"|"pass"|"cancel_buys"|"cancel_sells",
   "order": "market"|"limit", "ticks": 0..{ticks_max}, "offset": "passive"|"join"|"aggressive",
   "size": 1..{size_max}}}
"ticks" places a limit order that many ticks from the reference price on your own side
(0 = at the touch); "offset" moves it one tick back (passive) or one tick through
(aggressive). A market order trades at once against the book. "pass" does nothing.
"""
)

STANCE_SYSTEM = (
    _COMMON
    + """
A fast market-making rule trades for you every step. Every {every} steps you set its stance,
which takes effect {delay} steps later. Answer with ONE JSON object and nothing else:
  {{"bias": "long"|"short"|"flat", "half_spread": 0..{max_half_spread},
   "max_inventory": 0..{max_position}}}
"bias" leans the rule's inventory target; "half_spread" is how many ticks from the reference
it quotes; "max_inventory" is the width of its inventory band.
"""
)


def step_system(view: Mapping[str, Any]) -> str:
    caps = view["size_caps"]
    return STEP_SYSTEM.format(
        max_position=view["max_position"],
        ticks_max=view["ticks_max"],
        size_max=max(caps["market"], caps["limit"]),
    )


def stance_system(view: Mapping[str, Any], every: int, delay: int) -> str:
    return STANCE_SYSTEM.format(
        max_position=view["max_position"],
        every=every,
        delay=delay,
        max_half_spread=intents.MAX_HALF_SPREAD,
    )


def _fmt(x: Any) -> str:
    if x is None:
        return "-"
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x)


def render(view: Mapping[str, Any], extra: Mapping[str, Any] = ()) -> str:
    """The view as a short text table (about 500 tokens with a full book and tape)."""
    lines = [
        f"step {view['step']}  steps_left {view['steps_left']}  mid {_fmt(view['mid'])}  "
        f"tick {_fmt(view['tick'])}  spread_ticks {_fmt(view['spread_ticks'])}",
        f"position {view['position']}  max_position {view['max_position']}",
    ]
    for k, v in dict(extra).items():
        lines.append(f"{k} {json.dumps(v, sort_keys=True)}")
    lines.append("book (ticks from mid: size)")
    bids = " ".join(f"-{_fmt(t)}:{s}" for t, s in view["bids"]) or "empty"
    asks = " ".join(f"+{_fmt(t)}:{s}" for t, s in view["asks"]) or "empty"
    lines += [f"  bids {bids}", f"  asks {asks}"]
    lines.append("prints, newest first (signed size, ticks from mid, age, mine)")
    prints = " ".join(f"{q:+d},{_fmt(d)},{a},{o}" for q, d, a, o in view["prints"])
    lines.append("  " + (prints or "none"))
    orders = " ".join(f"{'bid' if s > 0 else 'ask'}@{_fmt(d)}x{q}" for s, d, q in view["orders"])
    lines.append(f"my orders {orders or 'none'}")
    return "\n".join(lines)


def ask(
    mode: str,
    view: Mapping[str, Any],
    every: int = 64,
    delay: int = 8,
    extra: Mapping[str, Any] = (),
) -> Dict[str, Any]:
    """`{"system", "prompt", "schema"}` of one call; `extra` adds lines (mode 2: the stance in
    force)."""
    if mode == "step":
        caps = view["size_caps"]
        return {
            "system": step_system(view),
            "prompt": render(view, extra),
            "schema": intents.intent_schema(view["ticks_max"], max(caps["market"], caps["limit"])),
        }
    if mode == "stance":
        return {
            "system": stance_system(view, every, delay),
            "prompt": render(view, extra),
            "schema": intents.stance_schema(view["max_position"]),
        }
    raise ValueError(f"unknown mode {mode!r}")
