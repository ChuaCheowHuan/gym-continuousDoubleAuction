"""Interactive Brokers through IB Gateway or TWS (plan §11.3), **paper accounts only**.

    pip install ib_async          # optional dependency: cda-rsi[ibkr]

`IBKRBroker` implements `broker.Broker` with `ib_async`:

- `connect()` connects to the gateway (`host`, `port`: 4002 is IB Gateway's paper port, 7497
  TWS's), reads the managed account and **refuses unless it is a paper account** (IBKR paper
  account ids start with `DU`). There is no switch to turn this off: a real-money step needs a
  new plan and Huan's approval (plan §11.7).
- Reconnects with capped exponential backoff (`ensure_connected`), then the runner reconciles
  open orders (`broker.reconcile`).
- Every request passes a `RateLimiter` (default 5 per second, well under IBKR's limit).
- Orders are limit or market, `DAY`, on the configured `contract` (a dict of `ib_async.Contract`
  fields, e.g. `{"secType": "FUT", "symbol": "MES", "exchange": "CME",
  "lastTradeDateOrContractMonth": "202603", "currency": "USD"}`), in `quantity_unit`s.

Market data is not read from IBKR (no market-data subscription is paid for, plan §11.2): the
agent reads its book from a free source, and this class only routes orders and reads account
state. Credentials stay in IB Gateway; nothing here stores them. This cloud environment cannot
reach IBKR, so this class is tested only against a fake `ib` object.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from cda_rsi.live.broker import (
    Broker,
    BrokerError,
    BrokerFill,
    BrokerOrder,
    NotPaperAccount,
    RateLimiter,
)
from cda_rsi.live.shadow import Intent

PAPER_PREFIX = "DU"
_STATUS = {
    "PendingSubmit": "submitted",
    "PreSubmitted": "submitted",
    "Submitted": "submitted",
    "ApiPending": "submitted",
    "PendingCancel": "submitted",
    "Filled": "filled",
    "Cancelled": "cancelled",
    "ApiCancelled": "cancelled",
    "Inactive": "rejected",
}


def _ib_factory():
    try:
        import ib_async
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise BrokerError("ib_async is not installed: pip install 'cda-rsi[ibkr]'") from exc
    return ib_async


class IBKRBroker(Broker):
    def __init__(
        self,
        contract: Dict[str, Any],
        host: str = "127.0.0.1",
        port: int = 4002,
        client_id: int = 17,
        rate_per_s: float = 5.0,
        max_backoff_s: float = 60.0,
        lib: Optional[Any] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.lib = lib or _ib_factory()
        self.ib = self.lib.IB()
        self.contract_spec = dict(contract)
        self.host, self.port, self.client_id = host, port, client_id
        self.limiter = RateLimiter(rate_per_s, sleep=sleep)
        self.max_backoff_s = max_backoff_s
        self._sleep = sleep
        self._account = ""
        self.contract = None
        self._trades: Dict[str, Any] = {}

    # -- connection ----------------------------------------------------------------------

    def connect(self) -> None:
        self.ib.connect(self.host, self.port, clientId=self.client_id)
        accounts = list(self.ib.managedAccounts())
        if not accounts or not all(a.startswith(PAPER_PREFIX) for a in accounts):
            self.ib.disconnect()
            raise NotPaperAccount(
                f"gateway at {self.host}:{self.port} manages {accounts}: not paper"
            )
        self._account = accounts[0]
        contract = self.lib.Contract(**self.contract_spec)
        qualified = self.ib.qualifyContracts(contract)
        if not qualified:
            raise BrokerError(f"contract {self.contract_spec} did not qualify")
        self.contract = qualified[0]

    def ensure_connected(self, attempts: int = 10) -> None:
        backoff = 1.0
        for _ in range(attempts):
            if self.is_connected():
                return
            try:
                self.connect()
                return
            except NotPaperAccount:
                raise
            except Exception:  # noqa: BLE001 - any connection failure means retry
                self._sleep(backoff)
                backoff = min(self.max_backoff_s, backoff * 2)
        raise BrokerError(f"could not reconnect after {attempts} attempts")

    def disconnect(self) -> None:
        self.ib.disconnect()

    def is_connected(self) -> bool:
        return bool(self.ib.isConnected())

    def account_id(self) -> str:
        return self._account

    # -- orders --------------------------------------------------------------------------

    def place(self, intent: Intent) -> str:
        if not self.is_connected():
            raise BrokerError("not connected")
        self.limiter.wait()
        action = "BUY" if intent.side == "bid" else "SELL"
        if intent.type == "market":
            order = self.lib.MarketOrder(action, intent.qty)
        else:
            order = self.lib.LimitOrder(action, intent.qty, intent.price)
        order.tif = "DAY"
        order.account = self._account
        trade = self.ib.placeOrder(self.contract, order)
        oid = str(trade.order.orderId)
        self._trades[oid] = trade
        return oid

    def cancel(self, order_id: str) -> None:
        trade = self._trades.get(order_id)
        if trade is None:
            for t in self.ib.openTrades():
                if str(t.order.orderId) == order_id:
                    trade = t
        if trade is None:
            return
        self.limiter.wait()
        self.ib.cancelOrder(trade.order)

    def _order(self, t) -> BrokerOrder:
        o = t.order
        side = "bid" if o.action == "BUY" else "ask"
        typ = "market" if o.orderType == "MKT" else "limit"
        price = None if typ == "market" else float(o.lmtPrice)
        status = _STATUS.get(t.orderStatus.status, "submitted")
        return BrokerOrder(
            str(o.orderId),
            side,
            typ,
            price,
            float(o.totalQuantity),
            float(t.orderStatus.filled),
            status,
        )

    def open_orders(self) -> List[BrokerOrder]:
        return [
            self._order(t)
            for t in self.ib.openTrades()
            if _STATUS.get(t.orderStatus.status, "submitted") == "submitted"
        ]

    def position(self) -> float:
        for p in self.ib.positions(self._account):
            if getattr(p.contract, "conId", None) == getattr(self.contract, "conId", object()):
                return float(p.position)
        return 0.0

    def account(self) -> Dict[str, float]:
        out = {}
        for v in self.ib.accountSummary(self._account):
            if v.tag in ("NetLiquidation", "TotalCashValue", "AvailableFunds") and v.currency in (
                "USD",
                "BASE",
                "",
            ):
                out[v.tag] = float(v.value)
        return out

    def fills_since(self, t: float) -> List[BrokerFill]:
        out = []
        for f in self.ib.fills():
            ts = f.time.timestamp() if hasattr(f.time, "timestamp") else float(f.time)
            if ts < t:
                continue
            side = "bid" if f.execution.side in ("BOT", "BUY") else "ask"
            fee = float(getattr(f.commissionReport, "commission", 0.0) or 0.0)
            out.append(
                BrokerFill(
                    ts,
                    str(f.execution.orderId),
                    side,
                    float(f.execution.shares),
                    float(f.execution.price),
                    fee,
                    exec_id=str(getattr(f.execution, "execId", "") or ""),
                )
            )
        return out
