"""The broker interface for stages that send orders (V2 paper, P7), and a fake for tests.

A `Broker` places and cancels orders and reports orders, position and account. Implementations:
`ibkr.IBKRBroker` (IB Gateway / TWS through `ib_async`, paper accounts only) and `FakeBroker`
(in memory, with scripted fills, rejects and disconnects).

`RateLimiter` spaces requests (IBKR allows about 50 messages a second; the default here is far
below). `reconcile` compares what the runner believes is resting with what the broker reports,
so a missed status message after a reconnect shows up as a difference, not as a silent error.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from cda_rsi.live.shadow import Intent


class BrokerError(RuntimeError):
    pass


class NotPaperAccount(BrokerError):
    """Refused: the account is not a paper account. Nothing in this plan trades real money."""


@dataclass
class BrokerOrder:
    id: str
    side: str
    type: str
    price: Optional[float]
    qty: float
    filled: float = 0.0
    status: str = "submitted"  # submitted | filled | cancelled | rejected


@dataclass
class BrokerFill:
    t: float
    order: str
    side: str
    qty: float
    price: float
    fee: float = 0.0
    #: The broker's id for this execution (IBKR's `execId`). Two partial fills of one order at
    #: one price in one second differ only here (#28).
    exec_id: str = ""


class Broker:
    paper_only = True

    def connect(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def disconnect(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def is_connected(self) -> bool:  # pragma: no cover
        raise NotImplementedError

    def account_id(self) -> str:  # pragma: no cover
        raise NotImplementedError

    def place(self, intent: Intent) -> str:  # pragma: no cover
        raise NotImplementedError

    def cancel(self, order_id: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def open_orders(self) -> List[BrokerOrder]:  # pragma: no cover
        raise NotImplementedError

    def position(self) -> float:  # pragma: no cover
        raise NotImplementedError

    def account(self) -> Dict[str, float]:  # pragma: no cover
        raise NotImplementedError

    def fills_since(self, t: float) -> List[BrokerFill]:  # pragma: no cover
        raise NotImplementedError

    def cancel_all(self) -> int:
        n = 0
        for o in self.open_orders():
            self.cancel(o.id)
            n += 1
        return n


class RateLimiter:
    def __init__(
        self, per_second: float, clock: Callable[[], float] = time.monotonic, sleep=time.sleep
    ):
        self.gap = 1.0 / per_second
        self.clock, self.sleep = clock, sleep
        self.last = -1e18

    def wait(self) -> None:
        now = self.clock()
        if now - self.last < self.gap:
            self.sleep(self.gap - (now - self.last))
            now = self.clock()
        self.last = now


def reconcile(expected: Dict[str, float], broker: Broker) -> Dict[str, Any]:
    """`expected` {order id: remaining qty} against the broker's open orders."""
    actual = {o.id: o.qty - o.filled for o in broker.open_orders()}
    return {
        "missing_at_broker": sorted(set(expected) - set(actual)),
        "unknown_at_broker": sorted(set(actual) - set(expected)),
        "qty_mismatch": sorted(
            k for k in set(expected) & set(actual) if abs(expected[k] - actual[k]) > 1e-9
        ),
    }


@dataclass
class FakeBroker(Broker):
    """In memory. `fill(order_id, qty, price)` fills; `drop()` disconnects; `reject_next`
    rejects the next order. Account ids starting 'DU' are paper, as at IBKR."""

    account_no: str = "DU0000000"
    cash: float = 100_000.0
    taker_fee: float = 0.0
    connected: bool = False
    reject_next: int = 0
    orders: Dict[str, BrokerOrder] = field(default_factory=dict)
    fills: List[BrokerFill] = field(default_factory=list)
    pos: float = 0.0
    calls: List[str] = field(default_factory=list)
    _ids: Any = field(default_factory=lambda: itertools.count(1))
    clock: Callable[[], float] = time.time

    def connect(self):
        self.calls.append("connect")
        if not self.account_no.startswith("DU"):
            raise NotPaperAccount(self.account_no)
        self.connected = True

    def disconnect(self):
        self.calls.append("disconnect")
        self.connected = False

    def drop(self):
        self.connected = False

    def is_connected(self):
        return self.connected

    def _need(self):
        if not self.connected:
            raise BrokerError("not connected")

    def account_id(self):
        return self.account_no

    def place(self, intent):
        self._need()
        self.calls.append(f"place {intent.side} {intent.type} {intent.qty}@{intent.price}")
        oid = str(next(self._ids))
        o = BrokerOrder(oid, intent.side, intent.type, intent.price, intent.qty)
        if self.reject_next:
            self.reject_next -= 1
            o.status = "rejected"
        self.orders[oid] = o
        return oid

    def cancel(self, order_id):
        self._need()
        self.calls.append(f"cancel {order_id}")
        o = self.orders.get(order_id)
        if o is not None and o.status == "submitted":
            o.status = "cancelled"

    def open_orders(self):
        self._need()
        return [o for o in self.orders.values() if o.status == "submitted"]

    def position(self):
        self._need()
        return self.pos

    def account(self):
        return {"cash": self.cash, "position": self.pos}

    def fill(self, order_id: str, qty: float, price: float) -> None:
        o = self.orders[order_id]
        q = min(qty, o.qty - o.filled)
        o.filled += q
        signed = q if o.side == "bid" else -q
        fee = q * price * self.taker_fee
        self.pos += signed
        self.cash -= signed * price + fee
        self.fills.append(
            BrokerFill(
                self.clock(), order_id, o.side, q, price, fee, exec_id=f"F{len(self.fills) + 1}"
            )
        )
        if o.filled >= o.qty - 1e-12:
            o.status = "filled"

    def fills_since(self, t):
        return [f for f in self.fills if f.t >= t]
