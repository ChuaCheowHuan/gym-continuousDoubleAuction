"""The public view an external seat sends its agent: one seat's reading of the market.

The view is a plain JSON-able dict of numbers. It is built in the seat's own process from
public parts of the env only: the book, the tape of prints, the tick, the mark, the clock, the
size settings, the action space's price codes and the seat's own trader. Never `env.exogenous`
(the hidden fundamental), `info`, or another trader's account, so an LLM or a bot stands where
an RL candidate stands. cda_rsi's `tests/test_llm_agents.py` builds it through an env proxy that
raises on anything else.

Prices are in ticks from the mid, so a bot reads the same numbers at a price of 10 or 100:

- `bids` / `asks`: up to `LEVELS` levels, best first, `[ticks away from the mid, contracts]`;
- `prints`: the newest `PRINTS` prints by other traders and by the seat, newest first,
  `[signed contracts (+ buyer-initiated), ticks from mid now, age in steps, own (1/0)]`. Fills of
  one aggressing order are one print, as an exchange's aggregated-trade feed groups them;
- `orders`: the seat's own resting orders, `[side (+1 bid, -1 ask), ticks from mid, contracts]`;
- `position`, `cash`, `step`, `steps_left`, `mid`, `tick`, `spread_ticks`, `max_position`,
  `ticks_max` (the largest price code an intent may name) and `size_caps`.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Optional

from cda_rsi.evaluator.baselines import mid_of, size_to_contracts

LEVELS = 10
PRINTS = 16
#: Background noise traders send at most 10 contracts per market order (gym-CDA
#: `exogenous.noise_traders.max_size`); limit orders may be `limit_size_multiple` (2) times that.
NOISE_MARKET_MAX = 10
NOISE_LIMIT_MAX = 20


def size_caps(env) -> Dict[str, int]:
    """The most contracts a seat's market and limit order can carry, never above the noise
    traders' sizes (the size tell: no seat may be told apart by its order sizes)."""
    return {
        "market": max(1, min(NOISE_MARKET_MAX, size_to_contracts(env, 1.0, "market"))),
        "limit": max(1, min(NOISE_LIMIT_MAX, size_to_contracts(env, 1.0, "limit"))),
    }


def ticks_max(env, index: int) -> int:
    agent = env.possible_agents[index]
    return int(env.action_spaces[agent]["price"].n) - 1


class PrintTracker:
    """The tape read since the last step, grouped by aggressing order, with each print's step."""

    def __init__(self, keep: int = PRINTS):
        self.keep = int(keep)
        self.reset()

    def reset(self) -> None:
        self._tape_id: Optional[int] = None
        self._cursor = 0
        self.prints: Deque[Dict[str, Any]] = deque(maxlen=self.keep)

    def update(self, tape, own_id, step: int) -> None:
        if id(tape) != self._tape_id or len(tape) < self._cursor:
            self._tape_id, self._cursor = id(tape), 0
        last_key = None
        new: List[Dict[str, Any]] = []
        for i in range(self._cursor, len(tape)):
            rec = tape[i]
            init = rec.get("init_party") or {}
            who = init.get("ID")
            sign = 1 if init.get("side") == "bid" else -1
            qty = int(rec.get("quantity", 0) or 0)
            key = (who, sign)
            if new and key == last_key:
                new[-1]["qty"] += sign * qty
                new[-1]["price"] = float(rec.get("price", new[-1]["price"]))
            else:
                new.append(
                    {
                        "qty": sign * qty,
                        "price": float(rec.get("price", 0.0)),
                        "step": step,
                        "own": int(who == own_id),
                    }
                )
            last_key = key
        self._cursor = len(tape)
        self.prints.extend(new)


def _levels(tree, best_first: List, mid: float, tick: float, sign: int) -> List[List[float]]:
    out = []
    for price in best_first[:LEVELS]:
        vol = int(tree.get_price_list(price).volume)
        out.append([round(sign * (float(price) - mid) / tick, 3), vol])
    return out


def _own_orders(lob, own_id, mid: float, tick: float) -> List[List[float]]:
    out = []
    for side, tree in ((1, lob.bids), (-1, lob.asks)):
        for price in tree.prices:
            for order in tree.get_price_list(price):
                if order.trade_id == own_id:
                    out.append([side, round((float(price) - mid) / tick, 3), int(order.quantity)])
    out.sort(key=lambda o: (o[0], -o[0] * o[1]))
    return out


def build(
    env, index: int, tracker: PrintTracker, step: int, max_position: int, caps=None
) -> Dict[str, Any]:
    """The seat's view at `step` (its own count of steps since reset)."""
    own = env.traders[index]
    lob = env.LOB
    tick = float(env.min_tick)
    tracker.update(lob.tape, own.ID, step)
    mid = mid_of(env)
    bid, ask = lob.get_best_bid(), lob.get_best_ask()
    horizon = max(1, int(env.episode_horizon))
    prints = [
        [p["qty"], round((p["price"] - mid) / tick, 3), step - p["step"], p["own"]]
        for p in reversed(tracker.prints)
    ]
    return {
        "step": int(step),
        "steps_left": max(0, horizon - int(env.t_step)),
        "tick": tick,
        "mid": mid,
        "spread_ticks": (float(ask) - float(bid)) / tick
        if bid is not None and ask is not None
        else None,
        "bids": _levels(lob.bids, list(reversed(lob.bids.prices)), mid, tick, -1),
        "asks": _levels(lob.asks, list(lob.asks.prices), mid, tick, 1),
        "prints": prints,
        "orders": _own_orders(lob, own.ID, mid, tick),
        "position": int(own.acc.net_position),
        "cash": float(own.acc.cash),
        "max_position": int(max_position),
        "ticks_max": ticks_max(env, index),
        "size_caps": dict(caps or size_caps(env)),
    }
