"""What decides in a live window: a frozen agent through the adapter, or a baseline.

Every strategy has one call, `decide(t_ns, book, broker) -> [Intent]`, made on the runner's
decision clock. Baselines (plan §11.1) run on the same feed and fill model as the agents, and an
agent is judged by its margin over them:

- `DoNothing`: zero P&L, the floor;
- `AvellanedaStoikov`: the textbook inventory-aware market maker (Avellaneda and Stoikov 2008),
  quoting around a reservation price with the optimal spread, volatility estimated from mids;
- `OFIRule`: trades in the direction of order-flow imbalance at the touch (Cont, Kukanov and
  Stoikov 2014), with an inventory cap;
- `TWAP`: buys (or sells) a target quantity evenly over a horizon, for execution tasks.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any, Callable, List, Optional

from cda_rsi.live.book import L2Book
from cda_rsi.live.shadow import Intent


class Strategy:
    name = "strategy"

    def decide(self, t_ns: int, book: L2Book, broker) -> List[Intent]:  # pragma: no cover
        raise NotImplementedError


class DoNothing(Strategy):
    name = "do_nothing"

    def decide(self, t_ns, book, broker):
        return []


class AgentStrategy(Strategy):
    """A gym-CDA policy: `act_fn(obs) -> action dict`, through a `MirrorAdapter`.

    With `overlay` (a φ dict or an `execution.overlay.Overlay`), the action passes through the
    Phase 5c overlay before it is decoded, as it does in the evaluator's seat (plan §7.1.5)."""

    def __init__(self, name: str, adapter, act_fn: Callable[[Any], dict], overlay=None):
        self.name = name
        self.adapter = adapter
        self.act_fn = act_fn
        self.last_obs = None  # for the Phase 7 drift monitor
        self.overlay = None
        if overlay is not None:
            from cda_rsi.execution.overlay import Overlay

            self.overlay = overlay if isinstance(overlay, Overlay) else Overlay(overlay)

    def decide(self, t_ns, book, broker):
        mid = book.mid()
        if mid is None:
            return []
        obs = self.adapter.observe(book, broker)
        self.last_obs = obs
        act = self.act_fn(obs)
        if self.overlay is not None:
            from cda_rsi.execution.overlay import view_from_broker

            view = view_from_broker(self.adapter.env, broker, self.adapter.inst, mid)
            act = self.overlay.apply(act, view)
        intent = self.adapter.decode(act)
        return [] if intent.kind == "none" else [intent]


def module_act_fn(checkpoint: str, module_id: str, deterministic: bool = False):
    """The act function of a trained gym-CDA module (as the evaluator seats it)."""
    from gym_continuousDoubleAuction.train.evaluate import act
    from gym_continuousDoubleAuction.train.probe.features import load_module

    module = load_module(checkpoint, module_id)
    return lambda obs: act(module, obs, deterministic, True, clip=False)


def _round_tick(p: float, tick: float, down: bool) -> float:
    n = p / tick
    return round((math.floor(n + 1e-9) if down else math.ceil(n - 1e-9)) * tick, 12)


class AvellanedaStoikov(Strategy):
    name = "avellaneda_stoikov"

    def __init__(
        self,
        qty: float,
        tick: float,
        gamma: float = 0.1,
        k: float = 1.5,
        horizon_s: float = 3600.0,
        window: int = 100,
        max_position: Optional[float] = None,
        requote_ticks: int = 1,
    ):
        self.qty, self.tick, self.gamma, self.k = qty, tick, gamma, k
        self.horizon_s, self.max_position = horizon_s, max_position
        self.requote = requote_ticks * tick
        self.mids: deque = deque(maxlen=window)
        self.quotes = (None, None)

    def _sigma(self) -> float:
        if len(self.mids) < 3:
            return 0.0
        d = [b - a for a, b in zip(self.mids, list(self.mids)[1:])]
        mu = sum(d) / len(d)
        return math.sqrt(sum((x - mu) ** 2 for x in d) / (len(d) - 1))

    def decide(self, t_ns, book, broker):
        mid = book.mid()
        if mid is None:
            return []
        self.mids.append(mid)
        s2 = self._sigma() ** 2
        q = broker.position / self.qty if self.qty else 0.0
        T = self.horizon_s
        reservation = mid - q * self.gamma * s2 * T
        spread = (
            self.gamma * s2 * T + (2 / self.gamma) * math.log(1 + self.gamma / self.k) * self.tick
        )
        bid = _round_tick(reservation - spread / 2, self.tick, down=True)
        ask = _round_tick(reservation + spread / 2, self.tick, down=False)
        bid = min(bid, _round_tick(mid - self.tick / 2, self.tick, down=True))
        ask = max(ask, _round_tick(mid + self.tick / 2, self.tick, down=False))
        old_b, old_a = self.quotes
        out: List[Intent] = []
        for side, new, old in (("bid", bid, old_b), ("ask", ask, old_a)):
            capped = self.max_position is not None and (
                (side == "bid" and broker.position >= self.max_position)
                or (side == "ask" and broker.position <= -self.max_position)
            )
            resting = broker.resting(side)
            if capped:
                if resting:
                    out.append(Intent("cancel", side, slot=-1, tag="cap"))
                continue
            if resting and old is not None and abs(new - old) < self.requote:
                continue
            if resting:
                out.append(Intent("cancel", side, slot=-1))
            out.append(Intent("place", side, "limit", new, self.qty))
        self.quotes = (bid, ask)
        return out


class OFIRule(Strategy):
    name = "ofi"

    def __init__(self, qty: float, threshold: float, window: int = 20, max_position: float = 0.0):
        self.qty, self.threshold, self.max_position = qty, threshold, max_position
        self.window: deque = deque(maxlen=window)
        self.prev = None

    @staticmethod
    def flow(prev, cur) -> float:
        """Cont-Kukanov-Stoikov order-flow imbalance between two touches (bp, bq, ap, aq)."""
        pbp, pbq, pap, paq = prev
        bp, bq, ap, aq = cur
        e = 0.0
        e += bq if bp >= pbp else 0.0
        e -= pbq if bp <= pbp else 0.0
        e -= aq if ap <= pap else 0.0
        e += paq if ap >= pap else 0.0
        return e

    def decide(self, t_ns, book, broker):
        b, a = book.best_bid(), book.best_ask()
        if b is None or a is None:
            return []
        cur = (b, book.size_at("bid", b), a, book.size_at("ask", a))
        if self.prev is not None:
            self.window.append(self.flow(self.prev, cur))
        self.prev = cur
        ofi = sum(self.window)
        if ofi > self.threshold and broker.position + self.qty <= self.max_position:
            return [Intent("place", "bid", "market", None, self.qty)]
        if ofi < -self.threshold and broker.position - self.qty >= -self.max_position:
            return [Intent("place", "ask", "market", None, self.qty)]
        return []


class TWAP(Strategy):
    name = "twap"

    def __init__(
        self, target_qty: float, horizon_s: float, slices: int, start_ns: Optional[int] = None
    ):
        self.target, self.horizon_ns, self.slices = target_qty, horizon_s * 1e9, slices
        self.start = start_ns
        self.done = 0

    def decide(self, t_ns, book, broker):
        if self.start is None:
            self.start = t_ns
        due = min(self.slices, int((t_ns - self.start) / self.horizon_ns * self.slices) + 1)
        if due <= self.done:
            return []
        n = due - self.done
        self.done = due
        q = abs(self.target) / self.slices * n
        return [Intent("place", "bid" if self.target > 0 else "ask", "market", None, q)]


def baselines(tick: float, qty: float, max_position: float) -> List[Strategy]:
    return [
        DoNothing(),
        AvellanedaStoikov(qty, tick, max_position=max_position),
        OFIRule(qty, threshold=5 * qty, max_position=max_position),
    ]
