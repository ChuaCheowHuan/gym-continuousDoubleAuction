"""The account as the strategy sees it, rebuilt from the broker.

A strategy and the adapter read a `ShadowBroker`'s fields (cash, position, entry price,
resting orders). On the paper account the truth is the broker's, so `Ledger` keeps those
fields by applying the broker's fills and copying its open orders. Cash is the capital given
to this strategy plus its own trading, not the whole account's cash. The broker's position is
the truth: a difference is reported and adopted.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from cda_rsi.live.broker import Broker, BrokerFill
from cda_rsi.live.shadow import Fill, FillModel, Order, ShadowBroker


class Ledger(ShadowBroker):
    def __init__(self, capital: float):
        super().__init__(capital, FillModel(name="broker"))
        self.open: List[Order] = []
        self._seq: Dict[str, int] = {}
        self._types: Dict[str, str] = {}
        self._seen: set = set()
        self._since = 0.0
        self.position_breaks: List[Dict[str, Any]] = []

    def resting(self, side: str) -> List[Order]:
        return sorted(
            (o for o in self.open if o.side == side and o.type == "limit"),
            key=lambda o: self._seq.get(str(o.id), 0),
        )

    def placed(self, order_id: str, intent) -> None:
        """Record an order just sent, so it is known before the next sync (a reconnect in
        between must not mistake it for a stranger's)."""
        self._seq[str(order_id)] = len(self._seq) + 1
        self._types[str(order_id)] = intent.type
        if intent.type == "limit":
            self.open.append(
                Order(order_id, intent.side, intent.type, intent.price, intent.qty, 0, 0, live=True)  # type: ignore[arg-type]
            )

    def apply(self, f: BrokerFill, mid: Optional[float]) -> Fill:
        signed = f.qty if f.side == "bid" else -f.qty
        self._book_fill(signed, f.price)
        self.cash -= signed * f.price + f.fee
        self.fees += f.fee
        fill = Fill(
            int(f.t * 1e9),
            f.order,  # type: ignore[arg-type]
            f.side,
            f.qty,
            f.price,
            f.fee,
            self._types.get(str(f.order)) == "limit",
            mid,
        )
        self.fills.append(fill)
        return fill

    def sync(self, broker: Broker, mid: Optional[float]) -> List[Fill]:
        """Apply new fills and copy open orders; return the new fills."""
        if mid is not None:
            self.last_mid = mid
        new: List[Fill] = []
        for f in broker.fills_since(self._since):
            # The execution id when the broker gives one: fields alone cannot tell two equal
            # partial fills in one second apart (#28).
            exec_id = getattr(f, "exec_id", "")
            key = ("exec", exec_id) if exec_id else (str(f.order), f.t, f.qty, f.price, f.side)
            if key in self._seen:
                continue
            self._seen.add(key)
            new.append(self.apply(f, mid))
            self._since = max(self._since, f.t)
        self.open = [
            Order(o.id, o.side, o.type, o.price, o.qty, 0, 0, o.filled, live=True)  # type: ignore[arg-type]
            for o in broker.open_orders()
        ]
        actual = broker.position()
        if abs(actual - self.position) > 1e-9:
            self.position_breaks.append({"ledger": self.position, "broker": actual})
            self.position = actual
        self._track_nav()
        return new

    def expected_open(self) -> Dict[str, float]:
        return {str(o.id): o.remaining for o in self.open}
