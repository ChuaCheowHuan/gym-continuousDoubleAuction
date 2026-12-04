"""What a public-information strategy may read: the book, the tape, the clock, its own account.

`PublicView` is the only way the public rules (`rules.LargePrint`, `rules.Predictor`) touch
the env. It reads `env.LOB` (bids, asks and the tape of prints), `env.min_tick`, the mark and last price, the step
counter and horizon, the order-size settings and the seat's own trader. Nothing else: not
`env.exogenous`, not `info`, not another trader's account. `tests/test_baseline.py` plays the
rules through an env proxy that raises on any other attribute.

Prints are grouped by aggressing order, the way an exchange's aggregated-trade feed groups the
fills of one taker order (Binance `aggTrade`): one market order that fills against three resting
orders is one print of the summed size. The grouping key is the initiator's trader id, which is
also how a seat recognises, and skips, its own prints.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: Rolling windows, in steps, of the flow features (the plan's 1, 4 and 16).
WINDOWS: Tuple[int, ...] = (1, 4, 16)
#: Background noise orders are at most `noise_traders.max_size` (10) contracts; informed ones
#: are larger (gym-CDA docs/31), up to the volume at the touch.
LARGE = 10
#: Book levels per side in the depth imbalance.
DEPTH = 5


def mid_of(env) -> float:
    """The L1 midpoint, else the env's mark (last trade, then a lone quote), else its anchor."""
    bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
    if bid is not None and ask is not None:
        return (float(bid) + float(ask)) / 2.0
    mark = env.mark_price()
    return float(mark) if mark is not None else float(env.last_price)


def contracts_to_size(env, contracts: int, order_type: str = "market") -> float:
    """The `size` action that gym-CDA turns into `contracts` (clipped to what it can produce).

    gym-CDA: contracts = rint(size * mul) + min_size, size in [0, 1], mul = (max - min) / 2.
    """
    mul = float(env.mkt_size_mul if order_type == "market" else env.limit_size_mul)
    if mul <= 0:
        return 0.0
    return float(np.clip((int(contracts) - int(env.min_size)) / mul, 0.0, 1.0))


def size_to_contracts(env, size: float, order_type: str = "market") -> int:
    mul = float(env.mkt_size_mul if order_type == "market" else env.limit_size_mul)
    return int(np.rint(float(np.clip(size, 0.0, 1.0)) * mul)) + int(env.min_size)


def prints_since(tape, start: int, own_id: Optional[int]) -> List[Tuple[int, float]]:
    """`(trader id, signed size)` per aggressing order in `tape[start:]`, own prints dropped.

    Fills from the same initiator in a row are one order: a seat sends one action per step and
    a background trader one order, so within a step that is exact.
    """
    out: List[Tuple[int, float]] = []
    last_key = None
    for i in range(start, len(tape)):
        rec = tape[i]
        init = rec.get("init_party") or {}
        who = init.get("ID")
        sign = 1.0 if init.get("side") == "bid" else -1.0
        qty = float(rec.get("quantity", 0) or 0)
        key = (who, sign)
        if out and key == last_key:
            out[-1] = (out[-1][0], out[-1][1] + sign * qty)
        else:
            out.append((who, sign * qty))
        last_key = key
    if own_id is not None:
        out = [p for p in out if p[0] != own_id]
    return out


class Tape:
    """Per-step flow from the tape: signed volume of all prints and of large prints."""

    def __init__(self, large: float = LARGE, keep: int = max(WINDOWS)):
        self.large = float(large)
        self.keep = int(keep)
        self.reset()

    def reset(self) -> None:
        self._tape_id: Optional[int] = None
        self._cursor = 0
        self.steps: Deque[Tuple[float, float]] = deque(maxlen=self.keep)
        self.cum_all = 0.0
        self.cum_large = 0.0

    def update(self, tape, own_id: Optional[int]) -> Tuple[float, float]:
        """Read the prints since the last call; return this step's (signed all, signed large)."""
        if id(tape) != self._tape_id or len(tape) < self._cursor:
            self._tape_id, self._cursor = id(tape), 0
        prints = prints_since(tape, self._cursor, own_id)
        self._cursor = len(tape)
        signed_all = sum(q for _, q in prints)
        signed_large = sum(q for _, q in prints if abs(q) > self.large)
        self.steps.append((signed_all, signed_large))
        self.cum_all += signed_all
        self.cum_large += signed_large
        return signed_all, signed_large

    def window(self, n: int, large: bool) -> float:
        k = 1 if large else 0
        return float(sum(s[k] for s in list(self.steps)[-n:]))


class PublicView:
    """One seat's public reading of the env, updated once per step by `observe`."""

    FEATURES: Tuple[str, ...] = (
        *(f"large_{w}" for w in WINDOWS),
        *(f"flow_{w}" for w in WINDOWS),
        "large_cum",
        "flow_cum",
        "touch_imbalance",
        "depth_imbalance",
        "spread_ticks",
        "mid_move_ticks",
        "time_left",
    )

    def __init__(self, large: float = LARGE):
        self.tape = Tape(large)
        self.reset()

    def reset(self) -> None:
        self.tape.reset()
        self.first_mid: Optional[float] = None
        self.last: Dict[str, Any] = {}

    def observe(self, env, index: int) -> Dict[str, Any]:
        """Read the book and the prints since the last call; return the step's public state."""
        own = env.traders[index]
        lob = env.LOB
        tick = float(env.min_tick)
        self.tape.update(lob.tape, own.ID)
        bid, ask = lob.get_best_bid(), lob.get_best_ask()
        mid = mid_of(env)
        if self.first_mid is None:
            self.first_mid = mid

        def vols(tree, prices: Sequence) -> List[float]:
            return [float(tree.get_price_list(p).volume) for p in prices[:DEPTH]]

        bids = vols(lob.bids, list(reversed(lob.bids.prices)))
        asks = vols(lob.asks, list(lob.asks.prices))

        def imb(a: float, b: float) -> float:
            return (a - b) / (a + b) if a + b > 0 else 0.0

        horizon = max(1, int(env.episode_horizon))
        feats = {
            **{f"large_{w}": self.tape.window(w, True) for w in WINDOWS},
            **{f"flow_{w}": self.tape.window(w, False) for w in WINDOWS},
            "large_cum": self.tape.cum_large,
            "flow_cum": self.tape.cum_all,
            "touch_imbalance": imb(bids[0] if bids else 0.0, asks[0] if asks else 0.0),
            "depth_imbalance": imb(sum(bids), sum(asks)),
            "spread_ticks": (float(ask) - float(bid)) / tick
            if bid is not None and ask is not None
            else 0.0,
            "mid_move_ticks": (mid - self.first_mid) / tick,
            "time_left": max(0, horizon - int(env.t_step)) / horizon,
        }
        self.last = {
            "features": feats,
            "mid": mid,
            "bid": None if bid is None else float(bid),
            "ask": None if ask is None else float(ask),
            "tick": tick,
            "position": int(own.acc.net_position),
            "steps_left": max(0, horizon - int(env.t_step)),
        }
        return self.last

    def vector(self) -> np.ndarray:
        f = self.last["features"]
        return np.array([f[k] for k in self.FEATURES], dtype=np.float64)
