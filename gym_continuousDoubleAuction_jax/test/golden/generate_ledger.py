"""Generate the ledger fixtures from gym-CDA, the reference (issue #548).

    python gym_continuousDoubleAuction_jax/test/golden/generate_ledger.py

`account_runs.json`: for each run in `test_account.RUNS` a real gym-CDA book produces fills, and
each fill, escrow, release and mark is booked to a gym-CDA `Account` per owner. Stored per step:
the event (what the JAX ledger must book: a release, a mark, or the fills and what rests) and a
digest of every exact account field after it; every `CHECKPOINT` steps and at the end, the
bounded fields (`entry_vwap`, `realised_pnl`) too.

`ledger_cases.json`: small cases by name. The fee a half-tick fill pays; the cash a self-fill
returns; two trades booked in queue order and the other way round; which fee schedules gym-CDA
refuses. Regenerate only on purpose, with the reason in the commit message.
"""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST = HERE.parent
ROOT = HERE.parents[2]
for path in (TEST, ROOT, ROOT / "deprecated"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import numpy as np  # noqa: E402

from frozen import digest, render_cases  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.account import money  # noqa: E402

from gym_continuousDoubleAuction.envs.account.account import Account, validate_fee_rates  # noqa: E402
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook  # noqa: E402


def _module(name):
    spec = importlib.util.spec_from_file_location(name[:-3], TEST / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _round_units(x):
    return int((Decimal(x) * money.UNIT).to_integral_value(rounding="ROUND_HALF_EVEN"))


def _account_run(t, seed, maker, taker, rule):
    """One run of `test_account`: the events, and gym-CDA's accounts after each."""
    rng = np.random.default_rng(seed)
    book = OrderBook(matching_rule=rule)
    accs = [
        Account(
            i, cash=Decimal(t.START), maker_fee_bps=Decimal(maker), taker_fee_bps=Decimal(taker)
        )
        for i in range(t.OWNERS)
    ]

    def exact():
        return [
            [int(getattr(g, f)) if f in t.INTS else money.to_units(getattr(g, f)) for f in t.EXACT]
            for g in accs
        ]

    def bounded():
        return [[_round_units(g.entry_vwap), _round_units(g.realised_pnl)] for g in accs]

    steps = []
    for step in range(t.STEPS):
        r = rng.random()
        resting = [
            (side, oid, o)
            for side, tree in (("bid", book.bids), ("ask", book.asks))
            for oid, o in tree.order_map.items()
        ]
        if r < 0.15 and resting:  # a cancel: the escrow goes back to cash
            side, oid, order = resting[int(rng.integers(len(resting)))]
            owner = int(order.trade_id)
            accs[owner].cancel_cash_transfer(order)
            event = ["cancel", owner, int(order.price), int(order.quantity)]
            book.cancel_order(side, oid)
        elif r < 0.25:  # everyone is marked at one price
            price2 = int(rng.integers(196, 206))
            for g in accs:
                g.mark_to_mkt(g.ID, Decimal(price2) / 2)
                g.update_peak()
            restart = bool(rng.random() < 0.5)
            if restart:  # the step ends: the per-step counters restart
                for g in accs:
                    g.clear_step_counters()
            event = ["mark", price2, restart]
        else:
            kind = "market" if r < 0.45 else "limit"
            side = "bid" if rng.random() < 0.5 else "ask"
            owner = int(rng.integers(0, t.OWNERS))
            qty, price = int(rng.integers(1, 9)), int(rng.integers(97, 104))
            quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
            if kind == "limit":
                quote["price"] = price
            trades, in_book = book.process_order(quote, False, False)
            fills = []
            for tr in trades:  # the initiator first, then the resting party, as Trader does
                for party, is_counter in (("init_party", False), ("counter_party", True)):
                    accs[tr[party]["ID"]].process_acc(tr, party)
                    fills.append(
                        [
                            int(tr[party]["ID"]),
                            0 if tr[party]["side"] == "bid" else 1,
                            int(tr["quantity"]),
                            int(tr["price"]) * 2,
                            is_counter,
                        ]
                    )
            rest = None
            if in_book:  # what rests is escrowed
                accs[owner].order_in_book_passive_party(in_book)
                rest = [owner, int(in_book["price"]), int(in_book["quantity"])]
            event = ["trade", fills, rest]
        entry = {"e": event, "d": digest(exact())}
        if step % t.CHECKPOINT == t.CHECKPOINT - 1:
            entry["a"] = bounded()
        steps.append(entry)
    return {"steps": steps, "end": {"exact": exact(), "bounded": bounded()}}


def account_runs():
    t = _module("test_account.py")
    return {key: _account_run(t, *args) for key, args in t.RUNS.items()}


def _half_tick_fees():
    """The fee a taker pays for 3 contracts at a half-tick price, as gym-CDA books it."""
    t = _module("test_account.py")
    out = {}
    for price2 in t.HALF_TICK_PRICES:
        for rate in t.HALF_TICK_RATES:
            g = Account(
                0, cash=Decimal(t.START), maker_fee_bps=Decimal(0), taker_fee_bps=Decimal(rate)
            )
            g.process_acc(
                {"quantity": 3, "price": Decimal(price2) / 2, "init_party": {"side": "bid"}},
                "init_party",
            )
            out[f"{price2}/{rate}"] = str(g.fees_paid)
    return out


def _self_trade():
    g = Account(0, cash=Decimal(1000), maker_fee_bps=Decimal(0), taker_fee_bps=Decimal(0))
    g.cash -= 300
    g.cash_on_hold += 300
    g.init_is_counter_cash_transfer(Decimal(300))
    return [money.to_units(g.cash), money.to_units(g.cash_on_hold)]


def _settlement_order():
    b = _module("test_batch_flow.py")

    def trade(price, qty, init, counter):
        def party(owner, side, resting):
            return {
                "ID": owner,
                "side": side,
                "order_id": None,
                "new_book_quantity": None,
                "resting": resting,
                "limit_price": None,
            }

        return {
            "price": Decimal(price),
            "quantity": qty,
            "init_party": party(*init),
            "counter_party": party(*counter),
        }

    trade_a, trade_b = (trade(*x) for x in b.SETTLEMENT_TRADES)

    def book(order):
        g = [
            Account(i, cash=Decimal(10_000), maker_fee_bps=Decimal(0), taker_fee_bps=Decimal(0))
            for i in range(3)
        ]
        for tr in order:
            g[tr["init_party"]["ID"]].process_acc(tr, "init_party")
            g[tr["counter_party"]["ID"]].process_acc(tr, "counter_party")
        return [
            [
                int(getattr(a, f)) if f == "net_position" else money.to_units(getattr(a, f))
                for f in b.SETTLEMENT_FIELDS
            ]
            for a in g
        ]

    return {"queue_order": book((trade_b, trade_a)), "paired_order": book((trade_a, trade_b))}


def _fee_refusals():
    """Whether gym-CDA's `validate_fee_rates` refuses each pair of `test_money.FEE_PAIRS`."""
    m = _module("test_money.py")

    def as_gym(v):  # gym-CDA takes numbers, not strings: give it the same value as a number
        try:
            return Decimal(v) if isinstance(v, str) else v
        except Exception:
            return v

    out = {}
    for maker, taker in m.FEE_PAIRS:
        try:
            validate_fee_rates(as_gym(maker), as_gym(taker))
            refused = False
        except (ValueError, TypeError):
            refused = True
        out[repr((maker, taker))] = refused
    return out


def ledger_cases():
    return {
        "half_tick_fees": _half_tick_fees(),
        "self_trade": _self_trade(),
        "settlement_order": _settlement_order(),
        "fee_refusals": _fee_refusals(),
    }


FIXTURES = {
    "account_runs.json": (account_runs, render_cases),
    "ledger_cases.json": (ledger_cases, render_cases),
}


def main() -> None:
    for name, (build, render) in FIXTURES.items():
        (HERE / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
