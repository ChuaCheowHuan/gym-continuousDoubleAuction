"""The `Broker` interface over a `ShadowBroker`, so the service runs on a recording (a dry run)
with the same code path it uses on the paper account. Fills follow the shadow fill model."""

from __future__ import annotations

from typing import Dict, List, Optional

from cda_rsi.live.book import L2Book, MarketEvent
from cda_rsi.live.broker import Broker, BrokerError, BrokerFill, BrokerOrder
from cda_rsi.live.shadow import FillModel, Intent, ShadowBroker


class SimBroker(Broker):
    def __init__(self, capital: float, model: Optional[FillModel] = None, account: str = "DU-SIM"):
        self.sb = ShadowBroker(capital, model or FillModel())
        self.account_no = account
        self.connected = False
        self.t_ns = 0
        self.book: Optional[L2Book] = None
        self._cancelled: Dict[int, BrokerOrder] = {}

    def on_event(self, ev: MarketEvent) -> None:
        self.t_ns = ev.t_ns
        if ev.kind == "book" and ev.book is not None:
            self.book = ev.book
        self.sb.on_event(ev)

    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def is_connected(self) -> bool:
        return self.connected

    def account_id(self) -> str:
        return self.account_no

    def _need(self) -> None:
        if not self.connected:
            raise BrokerError("not connected")

    def place(self, intent: Intent) -> str:
        self._need()
        if self.book is None:
            raise BrokerError("no book yet")
        oid = self.sb.submit(intent, self.t_ns, self.book)
        if oid is None:
            raise BrokerError("rejected")
        return str(oid)

    def cancel(self, order_id: str) -> None:
        self._need()
        oid = int(order_id)
        if oid in self.sb.orders:
            live_at = self.t_ns + int(self.sb.model.latency_ms * 1e6)
            self.sb.pending.append((live_at, "cancel", oid))

    def open_orders(self) -> List[BrokerOrder]:
        self._need()
        return [
            BrokerOrder(str(o.id), o.side, o.type, o.price, o.qty, o.filled)
            for o in self.sb.orders.values()
        ]

    def position(self) -> float:
        return self.sb.position

    def account(self) -> Dict[str, float]:
        return {"cash": self.sb.cash, "position": self.sb.position}

    def fills_since(self, t: float) -> List[BrokerFill]:
        return [
            BrokerFill(f.t_ns / 1e9, str(f.order), f.side, f.qty, f.price, f.fee, exec_id=f"S{k}")
            for k, f in enumerate(self.sb.fills)
            if f.t_ns / 1e9 >= t
        ]
