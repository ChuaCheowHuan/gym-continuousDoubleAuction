"""What an agent may answer, and how a seat turns it into a gym-CDA action.

An **intent** (modes 1 and 3, and mode 2's rule):

    {"action": "buy" | "sell" | "pass" | "cancel_buys" | "cancel_sells",
     "order": "market" | "limit",              # default "limit"
     "ticks": 0..ticks_max,                    # limit price code: ticks from the reference
                                               # price, on the passive side (default 0)
     "offset": "passive" | "join" | "aggressive",   # one tick back, at, one tick through
     "size": 1..cap}                           # contracts; used only when sizes are "asked"

A **stance** (mode 2), which `stance.StanceRule` trades on until the next one:

    {"bias": "long" | "short" | "flat", "half_spread": 0..5, "max_inventory": 0..max_position}

Anything else (an unknown key, a wrong type, a value out of range) is invalid, and the seat
counts a fallback. A valid intent is still bounded by the seat (`to_action`):

- **Sizes.** With `sizes: "noise"` (every training opponent, every bot) the seat ignores
  `size` and draws the contracts uniformly from 1 to the cap, as gym-CDA's noise traders do
  (1 to 10 per market order), so no opponent adds a size tell. With `"asked"` (a candidate) the
  agent's `size` is clipped to the cap. The caps are `view.size_caps`.
- **Inventory.** An order that would take `|position|` past `max_position` is cut to the room
  left, or becomes a pass.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Tuple

import numpy as np

from cda_rsi.evaluator import opponents as op
from cda_rsi.evaluator.baselines import contracts_to_size

ACTIONS = ("pass", "buy", "sell", "cancel_buys", "cancel_sells")
ORDERS = ("market", "limit")
OFFSETS = {"passive": op.PASSIVE, "join": op.JOIN, "aggressive": op.AGGRESSIVE}
BIASES = ("long", "short", "flat")
MAX_HALF_SPREAD = 5
MAX_SIZE = 20
PASS_INTENT = {"action": "pass"}


class InvalidAnswer(ValueError):
    """An agent's answer is not a valid intent or stance."""


def intent_schema(ticks_max: int = 20, size_max: int = MAX_SIZE) -> Dict[str, Any]:
    """The JSON schema an LLM's answer is constrained to (Ollama's `format`)."""
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "order": {"type": "string", "enum": list(ORDERS)},
            "ticks": {"type": "integer", "minimum": 0, "maximum": int(ticks_max)},
            "offset": {"type": "string", "enum": list(OFFSETS)},
            "size": {"type": "integer", "minimum": 1, "maximum": int(size_max)},
        },
        "required": ["action"],
        "additionalProperties": False,
    }


def stance_schema(max_inventory: int = 60) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "bias": {"type": "string", "enum": list(BIASES)},
            "half_spread": {"type": "integer", "minimum": 0, "maximum": MAX_HALF_SPREAD},
            "max_inventory": {"type": "integer", "minimum": 0, "maximum": int(max_inventory)},
        },
        "required": ["bias", "half_spread", "max_inventory"],
        "additionalProperties": False,
    }


def _int(obj: Mapping[str, Any], key: str, lo: int, hi: int) -> int:
    v = obj[key]
    if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        else:
            raise InvalidAnswer(f"{key} must be an integer, got {v!r}")
    if not lo <= int(v) <= hi:
        raise InvalidAnswer(f"{key} {v} is outside [{lo}, {hi}]")
    return int(v)


def parse_intent(obj: Any, ticks_max: int = 20, size_max: int = MAX_SIZE) -> Dict[str, Any]:
    """A normalised intent, or `InvalidAnswer`."""
    if not isinstance(obj, Mapping):
        raise InvalidAnswer(f"an intent is an object, got {type(obj).__name__}")
    extra = set(obj) - {"action", "order", "ticks", "offset", "size"}
    if extra:
        raise InvalidAnswer(f"unknown keys {sorted(extra)}")
    action = obj.get("action")
    if action not in ACTIONS:
        raise InvalidAnswer(f"action must be one of {ACTIONS}, got {action!r}")
    out: Dict[str, Any] = {"action": action}
    if action in ("buy", "sell"):
        order = obj.get("order", "limit")
        if order not in ORDERS:
            raise InvalidAnswer(f"order must be one of {ORDERS}, got {order!r}")
        offset = obj.get("offset", "join")
        if offset not in OFFSETS:
            raise InvalidAnswer(f"offset must be one of {tuple(OFFSETS)}, got {offset!r}")
        out.update(
            order=order,
            ticks=_int(obj, "ticks", 0, int(ticks_max)) if "ticks" in obj else 0,
            offset=offset,
            size=_int(obj, "size", 1, int(size_max)) if "size" in obj else None,
        )
    return out


def parse_stance(obj: Any, max_inventory: int = 60) -> Dict[str, Any]:
    if not isinstance(obj, Mapping):
        raise InvalidAnswer(f"a stance is an object, got {type(obj).__name__}")
    keys = {"bias", "half_spread", "max_inventory"}
    if set(obj) != keys:
        raise InvalidAnswer(f"a stance has exactly the keys {sorted(keys)}, got {sorted(obj)}")
    if obj["bias"] not in BIASES:
        raise InvalidAnswer(f"bias must be one of {BIASES}, got {obj['bias']!r}")
    return {
        "bias": obj["bias"],
        "half_spread": _int(obj, "half_spread", 0, MAX_HALF_SPREAD),
        "max_inventory": _int(obj, "max_inventory", 0, int(max_inventory)),
    }


def to_action(
    env,
    intent: Mapping[str, Any],
    position: int,
    max_position: int,
    caps: Mapping[str, int],
    sizes: str,
    rng: np.random.Generator,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The gym-CDA action for a parsed intent, and what was applied (`{"applied": ..., ...}`).

    The size is drawn (or clipped) first, then cut to the inventory room, so a draw never
    depends on the position and two seats with one seed draw the same sizes.
    """
    act = intent["action"]
    if act == "pass":
        return op.action(op.PASS), {"applied": "pass", "contracts": 0}
    if act == "cancel_buys":
        return op.action(op.BUY_CANCEL), {"applied": "cancel", "contracts": 0}
    if act == "cancel_sells":
        return op.action(op.SELL_CANCEL), {"applied": "cancel", "contracts": 0}
    order = intent.get("order", "limit")
    cap = int(caps[order])
    if sizes == "noise":
        contracts = int(rng.integers(1, cap + 1))
    elif sizes == "asked":
        contracts = int(np.clip(intent.get("size") or 1, 1, cap))
    else:
        raise ValueError(f"sizes must be 'noise' or 'asked', got {sizes!r}")
    buy = act == "buy"
    room = max_position - position if buy else max_position + position
    if room < 1:
        return op.action(op.PASS), {"applied": "pass", "contracts": 0, "clamped": True}
    clamped = contracts > room
    contracts = min(contracts, room)
    if order == "market":
        category = op.BUY_MARKET if buy else op.SELL_MARKET
        a = op.action(category, size=contracts_to_size(env, contracts, "market"))
    else:
        category = op.BUY_LIMIT if buy else op.SELL_LIMIT
        a = op.action(
            category,
            price=int(intent.get("ticks", 0)),
            offset=OFFSETS[intent.get("offset", "join")],
            size=contracts_to_size(env, contracts, "limit"),
        )
    return a, {"applied": order, "contracts": contracts, "clamped": clamped}


def side_of(intent: Optional[Mapping[str, Any]]) -> int:
    """+1 for a buy, -1 for a sell, 0 otherwise."""
    if not intent:
        return 0
    return {"buy": 1, "sell": -1}.get(intent.get("action"), 0)
