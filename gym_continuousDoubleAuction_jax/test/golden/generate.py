"""Generate the golden fixtures from gym-CDA, the oracle (docs/parity_plan.md, section 4).

    python gym_continuousDoubleAuction_jax/test/golden/generate.py

Each fixture is the output of gym-CDA's own code on seeded inputs, stored as JSON with every
number a string, so nothing is rounded on the way. The JAX tests check against the stored file,
which needs neither Ray nor the oracle at run time; `test_golden_fixtures.py` also regenerates
each fixture here and compares, so a fixture cannot drift from gym-CDA unnoticed.
Fixtures are only ever regenerated on purpose, with the reason in the commit message.
"""

import json
import random
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RATES = ["0", "0.5", "1", "2.5", "10", "12.3456", "0.0001", "999.9999"]
CASES = 400


def fee_cases():
    """The fee `Account._charge_fee` books for a fill, over seeded fills, rates and roles."""
    from gym_continuousDoubleAuction.envs.account.account import Account

    rng = random.Random(20261221)
    out = []
    for _ in range(CASES):
        price, qty = rng.randint(1, 5000), rng.randint(1, 500)
        taker = rng.choice(RATES)
        maker = rng.choice(["-0.5", "-2.5", *RATES])  # a negative maker rate is a rebate
        if Decimal(maker) + Decimal(taker) < 0:
            maker = "0"
        role = rng.choice(["maker", "taker"])
        account = Account(
            0, cash=Decimal(10**12), maker_fee_bps=Decimal(maker), taker_fee_bps=Decimal(taker)
        )
        account._charge_fee(Decimal(price * qty), role)
        out.append(
            {
                "price": str(price),
                "qty": str(qty),
                "role": role,
                "maker_bps": maker,
                "taker_bps": taker,
                "fee": str(account.fees_paid),
            }
        )
    return out


def orderbook_streams():
    """Seeded streams of limit, market, cancel and modify operations through gym-CDA's book.

    Each operation is stored with what the book answered: the fills (price, quantity, counter
    party, its order id, what it still holds, the init party and its side, the time), what rests
    of the order, and the book's clock and last order id. A stream ends with the resting orders.
    """
    from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook

    def resting(book):
        out = []
        for side, tree in (("bid", book.bids), ("ask", book.asks)):
            for oid, o in tree.order_map.items():
                out.append(
                    [
                        side,
                        int(oid),
                        int(o.price),
                        int(o.quantity),
                        int(o.timestamp),
                        int(o.trade_id),
                    ]
                )
        return sorted(out)

    def fills_of(trades):
        return [
            [
                int(t["price"]),
                int(t["quantity"]),
                int(t["counter_party"]["ID"]),
                int(t["counter_party"]["order_id"]),
                int(t["counter_party"]["new_book_quantity"] or 0),
                int(t["init_party"]["ID"]),
                t["init_party"]["side"],
                int(t["timestamp"]),
            ]
            for t in trades
        ]

    out = []
    for rule in ("fifo", "pro_rata"):
        for seed in (11, 12):
            rng = random.Random(seed)
            book = OrderBook(matching_rule=rule)
            ops = []
            for _ in range(150):
                live = sorted(resting(book))
                r = rng.random()
                if r < 0.15:
                    if live and rng.random() < 0.8:
                        side, oid = rng.choice(live)[:2]
                    else:
                        side, oid = rng.choice(["bid", "ask"]), rng.randint(1, 400)
                    book.cancel_order(side, oid)
                    op = {"op": "cancel", "side": side, "oid": oid}
                    answer = {"fills": [], "rest": [0, 0]}
                elif r < 0.30:
                    if live and rng.random() < 0.85:
                        side, oid, price = rng.choice(live)[:3]
                    else:
                        side, oid, price = rng.choice(["bid", "ask"]), rng.randint(1, 400), 100
                    if rng.random() < 0.5:
                        price = rng.randint(95, 105)
                    qty = rng.randint(1, 12)
                    owner = {o[1]: o[5] for o in live if o[0] == side}.get(oid)
                    trades, in_book = book.modify_order(
                        oid, {"side": side, "price": price, "quantity": qty}
                    )
                    op = {"op": "modify", "side": side, "oid": oid, "price": price, "qty": qty}
                    answer = {
                        "fills": fills_of(trades),
                        "rest": [int(in_book["order_id"]), int(in_book["quantity"])]
                        if in_book
                        else [0, 0],
                    }
                else:
                    kind = "market" if r < 0.5 else "limit"
                    side = rng.choice(["bid", "ask"])
                    price, qty, owner = rng.randint(95, 105), rng.randint(1, 10), rng.randint(0, 7)
                    quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
                    if kind == "limit":
                        quote["price"] = price
                    trades, in_book = book.process_order(quote, False, False)
                    op = {"op": kind, "side": side, "price": price, "qty": qty, "owner": owner}
                    answer = {
                        "fills": fills_of(trades),
                        "rest": [int(in_book["order_id"]), int(in_book["quantity"])]
                        if in_book
                        else [0, 0],
                    }
                answer.update(clock=int(book.time), next_oid=int(book.next_order_id))
                ops.append({**op, **answer})
            out.append({"rule": rule, "seed": seed, "ops": ops, "resting": resting(book)})
    return out


def _render_fees(cases) -> str:
    return json.dumps(cases, indent=1) + "\n"


def _render_streams(streams) -> str:
    """One operation to a line, so a change to a fixture is a readable diff."""
    parts = []
    for s in streams:
        ops = ",\n".join("  " + json.dumps(o, separators=(",", ":")) for o in s["ops"])
        head = json.dumps({"rule": s["rule"], "seed": s["seed"]}, separators=(",", ":"))[:-1]
        tail = json.dumps(s["resting"], separators=(",", ":"))
        parts.append(f'{head},"ops":[\n{ops}\n ],"resting":{tail}}}')
    return "[\n" + ",\n".join(parts) + "\n]\n"


#: fixture file -> (builder, renderer). The test regenerates each and compares to the file.
FIXTURES = {
    "fees.json": (fee_cases, _render_fees),
    "orderbook_streams.json": (orderbook_streams, _render_streams),
}


def main() -> None:
    for name, (build, render) in FIXTURES.items():
        (HERE / name).write_text(render(build()), encoding="utf-8", newline="\n")
        print("wrote", HERE / name)


if __name__ == "__main__":
    main()
