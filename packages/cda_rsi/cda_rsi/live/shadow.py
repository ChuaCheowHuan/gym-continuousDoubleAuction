"""The shadow broker and its fill model (plan §11.3, §11.4).

A shadow agent's orders never reach a venue. The `ShadowBroker` keeps its cash, position and
resting orders in the instrument's real units and fills them with a `FillModel` against the book
and the trades that actually print afterwards:

- An order reaches the book `latency_ms` after the decision that sent it.
- A **marketable** order (a market order, or a limit that crosses on arrival) walks the book as
  it is on arrival, up to its limit, and pays the taker fee.
- A **resting** limit order fills only from trade prints:
  - a print *through* its price (a sell below a resting bid) fills it, up to the print's size;
  - a print *at* its price first uses up the visible size that was ahead of it when it arrived
    (`queue_ahead`), and only the rest fills it. Conservative: the queue is the whole visible
    size at that price, and only prints shrink it. Optimistic: the queue starts empty, and a
    book that trades through the order's price fills it even without a print.
  Passive fills pay the maker fee.

Every result is reported under both models (plan §11.4); a strategy that is profitable only
under the optimistic one does not count.

The broker also logs conduct events (`cda_rsi.conduct` format, with order ids) and every fill
with the mid at that time, for markouts.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from cda_rsi.live.book import L2Book, MarketEvent


@dataclass
class Intent:
    """What a strategy asks for. `slot` picks among its own resting orders on `side` (oldest
    first) for cancel and modify; `slot` -1 cancels all on that side."""

    kind: str  # 'place' | 'cancel' | 'modify' | 'none'
    side: str = "bid"
    type: str = "limit"  # 'limit' | 'market'
    price: Optional[float] = None
    qty: float = 0.0
    slot: int = 0
    tag: str = ""


@dataclass
class Order:
    id: int
    side: str
    type: str
    price: Optional[float]
    qty: float
    t_sent_ns: int
    t_live_ns: int
    filled: float = 0.0
    queue_ahead: float = 0.0
    live: bool = False

    @property
    def remaining(self) -> float:
        return self.qty - self.filled


@dataclass
class FillModel:
    conservative: bool = True
    latency_ms: float = 50.0
    taker_fee: float = 0.001  # fraction of notional
    maker_fee: float = 0.0
    name: str = ""

    def __post_init__(self):
        if not self.name:
            self.name = "conservative" if self.conservative else "optimistic"


def fill_models(latency_ms: float = 50.0, taker_fee: float = 0.001, maker_fee: float = 0.0):
    return [
        FillModel(True, latency_ms, taker_fee, maker_fee),
        FillModel(False, latency_ms, taker_fee, maker_fee),
    ]


@dataclass
class Fill:
    t_ns: int
    order: int
    side: str
    qty: float
    price: float
    fee: float
    passive: bool
    mid: Optional[float]


class ShadowBroker:
    def __init__(self, capital: float, model: FillModel, allow_short: bool = True):
        self.capital = float(capital)
        self.model = model
        self.allow_short = allow_short
        self.cash = float(capital)
        self.position = 0.0
        self.entry_vwap = 0.0
        self.realised = 0.0
        self.fees = 0.0
        self.max_nav = float(capital)
        self.orders: Dict[int, Order] = {}
        self.pending: List[tuple] = []  # (t_effective, 'cancel'/'modify', payload)
        self.events: List[Dict[str, Any]] = []
        self.fills: List[Fill] = []
        self.rejected = 0
        self._ids = itertools.count(1)
        self.last_mid: Optional[float] = None

    # -- state ---------------------------------------------------------------------------

    def resting(self, side: str) -> List[Order]:
        return sorted(
            (o for o in self.orders.values() if o.side == side and o.type == "limit"),
            key=lambda o: o.id,
        )

    def cash_on_hold(self) -> float:
        return sum(o.remaining * (o.price or 0.0) for o in self.resting("bid"))

    def nav(self, mid: Optional[float] = None) -> float:
        m = self.last_mid if mid is None else mid
        return self.cash + self.position * (m or 0.0)

    def _seconds(self, t_ns: int) -> float:
        return t_ns / 1e9

    # -- orders --------------------------------------------------------------------------

    def submit(self, intent: Intent, t_ns: int, book: L2Book) -> Optional[int]:
        """Accept an intent at decision time `t_ns`; it acts after the latency."""
        if intent.kind == "none":
            return None
        live_at = t_ns + int(self.model.latency_ms * 1e6)
        t = self._seconds(t_ns)
        if intent.kind == "place":
            if intent.qty <= 0 or (intent.type == "limit" and not intent.price):
                self.rejected += 1
                return None
            if intent.side == "bid" and intent.type == "limit":
                if intent.qty * intent.price > self.cash - self.cash_on_hold() + 1e-12:
                    self.rejected += 1
                    return None
            if intent.side == "ask" and not self.allow_short and intent.qty > self.position + 1e-12:
                self.rejected += 1
                return None
            oid = next(self._ids)
            self.orders[oid] = Order(
                oid, intent.side, intent.type, intent.price, intent.qty, t_ns, live_at
            )
            marketable = intent.type == "market" or self._crosses(intent.side, intent.price, book)
            self.events.append(
                {
                    "t": t,
                    "kind": "place",
                    "side": intent.side,
                    "order": oid,
                    "marketable": marketable,
                    "qty": intent.qty,
                    "price": intent.price,
                }
            )
            return oid
        targets = self.resting(intent.side)
        if intent.kind == "cancel":
            chosen = targets if intent.slot < 0 else targets[intent.slot : intent.slot + 1]
            for o in chosen:
                self.pending.append((live_at, "cancel", o.id))
                self.events.append({"t": t, "kind": "cancel", "side": o.side, "order": o.id})
            return chosen[0].id if chosen else None
        if intent.kind == "modify":
            chosen = targets[intent.slot : intent.slot + 1] if intent.slot >= 0 else []
            if not chosen or intent.price is None:
                return None
            self.pending.append((live_at, "modify", (chosen[0].id, intent.price, intent.qty)))
            self.events.append(
                {"t": t, "kind": "modify", "side": chosen[0].side, "order": chosen[0].id}
            )
            return chosen[0].id
        raise ValueError(f"unknown intent kind {intent.kind!r}")

    @staticmethod
    def _crosses(side: str, price: Optional[float], book: L2Book) -> bool:
        if price is None:
            return True
        if side == "bid":
            a = book.best_ask()
            return a is not None and price >= a
        b = book.best_bid()
        return b is not None and price <= b

    # -- the market ----------------------------------------------------------------------

    def on_event(self, ev: MarketEvent) -> List[Fill]:
        """Advance to `ev`: apply due cancels and modifies, bring orders live, fill."""
        new: List[Fill] = []
        if ev.kind == "book" and ev.book is not None:
            m = ev.book.mid()
            if m is not None:
                self.last_mid = m
        due = [p for p in self.pending if p[0] <= ev.t_ns]
        self.pending = [p for p in self.pending if p[0] > ev.t_ns]
        for _t, what, payload in due:
            if what == "cancel":
                self.orders.pop(payload, None)
            else:
                oid, price, qty = payload
                o = self.orders.get(oid)
                if o is not None:
                    # A modify loses queue priority, as on most venues.
                    o.price, o.qty, o.filled, o.live = price, max(qty, o.filled), o.filled, False
                    o.t_live_ns = ev.t_ns
        for o in sorted(self.orders.values(), key=lambda o: o.id):
            if not o.live and o.t_live_ns <= ev.t_ns and ev.kind == "book" and ev.book is not None:
                new += self._arrive(o, ev)
        if ev.kind == "trade":
            new += self._on_trade(ev)
        elif ev.kind == "book" and ev.book is not None and not self.model.conservative:
            new += self._through_book(ev)
        if ev.kind == "book" and ev.book is not None:
            # Visible size that left the queue ahead is credited only optimistically.
            if not self.model.conservative:
                for o in self.orders.values():
                    if o.live and o.type == "limit":
                        o.queue_ahead = min(o.queue_ahead, ev.book.size_at(o.side, o.price))
        self._track_nav()
        return new

    def _arrive(self, o: Order, ev: MarketEvent) -> List[Fill]:
        book = ev.book
        out: List[Fill] = []
        if o.type == "market" or self._crosses(o.side, o.price, book):
            levels = book.levels("ask" if o.side == "bid" else "bid", 1000)
            for px, sz in levels:
                if o.remaining <= 0:
                    break
                if o.type == "limit" and (
                    (o.side == "bid" and px > o.price) or (o.side == "ask" and px < o.price)
                ):
                    break
                out.append(self._fill(o, min(sz, o.remaining), px, ev.t_ns, passive=False))
            if o.type == "market" or o.remaining <= 1e-12:
                self.orders.pop(o.id, None)
                return out
        o.live = True
        o.queue_ahead = book.size_at(o.side, o.price) if self.model.conservative else 0.0
        return out

    def _on_trade(self, ev: MarketEvent) -> List[Fill]:
        out: List[Fill] = []
        left = ev.size
        for o in sorted(self.orders.values(), key=lambda o: o.id):
            if not o.live or o.type != "limit" or left <= 0:
                continue
            hits = (o.side == "bid" and ev.aggressor == "sell" and ev.price <= o.price) or (
                o.side == "ask" and ev.aggressor == "buy" and ev.price >= o.price
            )
            if not hits:
                continue
            through = ev.price < o.price if o.side == "bid" else ev.price > o.price
            avail = left
            if not through:
                used = min(o.queue_ahead, avail)
                o.queue_ahead -= used
                avail -= used
            q = min(avail, o.remaining)
            if q > 0:
                out.append(self._fill(o, q, o.price, ev.t_ns, passive=True))
                left -= q
            if o.remaining <= 1e-12:
                self.orders.pop(o.id, None)
        return out

    def _through_book(self, ev: MarketEvent) -> List[Fill]:
        out: List[Fill] = []
        b, a = ev.book.best_bid(), ev.book.best_ask()
        for o in sorted(self.orders.values(), key=lambda o: o.id):
            if not o.live or o.type != "limit":
                continue
            if (o.side == "bid" and a is not None and a < o.price) or (
                o.side == "ask" and b is not None and b > o.price
            ):
                out.append(self._fill(o, o.remaining, o.price, ev.t_ns, passive=True))
                self.orders.pop(o.id, None)
        return out

    def _fill(self, o: Order, qty: float, price: float, t_ns: int, passive: bool) -> Fill:
        fee = qty * price * (self.model.maker_fee if passive else self.model.taker_fee)
        signed = qty if o.side == "bid" else -qty
        self._book_fill(signed, price)
        self.cash -= signed * price + fee
        self.fees += fee
        o.filled += qty
        f = Fill(t_ns, o.id, o.side, qty, price, fee, passive, self.last_mid)
        self.fills.append(f)
        self.events.append(
            {
                "t": self._seconds(t_ns),
                "kind": "fill",
                "side": o.side,
                "order": o.id,
                "qty": qty,
                "partial": o.remaining > 1e-12,
            }
        )
        return f

    def _book_fill(self, signed: float, price: float) -> None:
        pos = self.position
        if pos == 0 or (pos > 0) == (signed > 0):
            new = pos + signed
            self.entry_vwap = (abs(pos) * self.entry_vwap + abs(signed) * price) / abs(new)
            self.position = new
            return
        closing = min(abs(signed), abs(pos))
        self.realised += closing * (price - self.entry_vwap) * (1 if pos > 0 else -1)
        new = pos + signed
        if abs(new) < 1e-12:
            self.position, self.entry_vwap = 0.0, 0.0
        elif (new > 0) != (pos > 0):
            self.position, self.entry_vwap = new, price
        else:
            self.position = new

    def _track_nav(self) -> None:
        if self.last_mid is not None:
            self.max_nav = max(self.max_nav, self.nav())

    def liquidation_value(self, book: L2Book, haircut: float = 0.0) -> float:
        """NAV with the position closed against `book` (walking levels); what it cannot absorb
        is valued at the deepest visible price moved by `haircut` (as the evaluator does)."""
        if self.position == 0:
            return self.cash
        side = "bid" if self.position > 0 else "ask"
        left, value, last = abs(self.position), 0.0, None
        for px, sz in book.levels(side, 10000):
            q = min(sz, left)
            value += q * px
            left -= q
            last = px
            if left <= 0:
                break
        if left > 0:
            ref = last if last is not None else (self.last_mid or 0.0)
            value += left * ref * ((1 - haircut) if side == "bid" else (1 + haircut))
        fee = value * self.model.taker_fee
        return self.cash + (value - fee if self.position > 0 else -value - fee)
