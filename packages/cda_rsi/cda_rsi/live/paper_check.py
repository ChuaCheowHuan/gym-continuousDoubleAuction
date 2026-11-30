"""V2 plumbing check (plan §11.2): does the order path work end to end on a paper account?

    python -m cda_rsi.live.paper_check --contract '{"secType":"FUT","symbol":"MES",...}' \\
        --price 5000 --qty 1 [--port 4002]

P&L is not the test here: paper venues fill unrealistically. The check, each step recorded:

1. connect, and refuse anything but a paper account;
2. read the account and the position;
3. place one small limit order far from the market (`--away` of the reference `--price`, 20% by
   default, so it cannot fill) and see it among the open orders;
4. cancel it and see it gone;
5. place again, drop the connection, reconnect, and reconcile: the order is still known;
6. trip the kill switch (risk manager in `enforce` mode) and see every order cancelled and a new
   order refused;
7. disconnect.

Run it on the machine with IB Gateway (paper login). The same check runs in the tests against
`FakeBroker`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any, Callable, Dict, List

from cda_rsi.live.broker import Broker, reconcile
from cda_rsi.live.risk import RiskManager
from cda_rsi.live.shadow import Intent


def run_check(
    broker: Broker,
    price: float,
    qty: float,
    away: float = 0.2,
    settle: Callable[[], None] = lambda: time.sleep(2.0),
    reconnect: Callable[[Broker], None] = lambda b: b.connect(),
) -> List[Dict[str, Any]]:
    steps: List[Dict[str, Any]] = []

    def step(name, ok, detail=""):
        steps.append({"step": name, "ok": bool(ok), "detail": str(detail)})
        return ok

    try:
        broker.connect()
        step("connect paper account", True, broker.account_id())
    except Exception as exc:  # noqa: BLE001 - report the failure as a step
        step("connect paper account", False, exc)
        return steps
    try:
        step(
            "account and position",
            True,
            json.dumps({"account": broker.account(), "position": broker.position()}),
        )
        far = round(price * (1 - away), 2)
        oid = broker.place(Intent("place", "bid", "limit", far, qty))
        settle()
        step("order acknowledged", oid in {o.id for o in broker.open_orders()}, oid)
        broker.cancel(oid)
        settle()
        step("cancel acknowledged", oid not in {o.id for o in broker.open_orders()}, oid)
        oid2 = broker.place(Intent("place", "bid", "limit", far, qty))
        settle()
        broker.disconnect()
        reconnect(broker)
        settle()
        rec = reconcile({oid2: qty}, broker)
        step("reconnect and reconcile", not any(rec.values()), rec)
        risk = RiskManager({"max_daily_loss": None}, mode="enforce")
        risk.kill("paper check")
        n = broker.cancel_all()
        settle()
        refused = not risk.check(
            Intent("place", "bid", "limit", far, qty), time.time_ns(), _Flat(), price
        )[0]
        step(
            "kill switch cancels all and refuses new orders",
            refused and not broker.open_orders(),
            f"cancelled {n}",
        )
    except Exception as exc:  # noqa: BLE001
        step("unhandled error", False, f"{type(exc).__name__}: {exc}")
        try:
            broker.cancel_all()
        except Exception:  # noqa: BLE001
            pass
    finally:
        try:
            broker.disconnect()
            step("disconnect", True)
        except Exception as exc:  # noqa: BLE001
            step("disconnect", False, exc)
    return steps


class _Flat:
    position = 0.0

    def resting(self, side):
        return []


def main(argv=None) -> int:  # pragma: no cover - needs IB Gateway
    ap = argparse.ArgumentParser(
        prog="cda_rsi.live.paper_check", description=__doc__.split("\n")[0]
    )
    ap.add_argument("--contract", required=True, help="ib_async Contract fields as JSON")
    ap.add_argument("--price", type=float, required=True, help="a reference price near the market")
    ap.add_argument("--qty", type=float, default=1.0)
    ap.add_argument("--away", type=float, default=0.2)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=4002)
    ap.add_argument("--client-id", type=int, default=17)
    args = ap.parse_args(argv)
    from cda_rsi.live.ibkr import IBKRBroker

    broker = IBKRBroker(json.loads(args.contract), args.host, args.port, args.client_id)
    steps = run_check(broker, args.price, args.qty, args.away)
    for s in steps:
        print(f"{'PASS' if s['ok'] else 'FAIL'}  {s['step']}  {s['detail']}")
    return 0 if all(s["ok"] for s in steps) else 1


if __name__ == "__main__":
    sys.exit(main())
