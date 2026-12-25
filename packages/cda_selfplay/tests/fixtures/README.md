# Frozen reference outputs of gym-CDA's RLlib order book and ledger

`test_jax_book.py` and `test_accounting_vs_envs.py` check `cda_selfplay`'s JAX book and money
against an implementation this package did not write: gym-CDA's RLlib `OrderBook`, `Trader` and
`Account` (`deprecated/gym_continuousDoubleAuction/envs/`). That package is being removed (#547),
so its outputs are frozen here instead of imported (#549, 2026-12-25).

| File | What it holds |
|---|---|
| `book_reference.json` | Six cases (`fifo` and `pro_rata`, seeds 0 to 2) of 600 seeded orders each: every order (limit, market, or a cancel of a resting order), the fills gym-CDA's `OrderBook.process_order` made for it, in priority order (price, quantity, resting owner, resting order id), and the resting orders at the end |
| `accounting_reference.json` | Five cases of the market-style order stream that `test_accounting_vs_envs.stream` makes, each seat's fee rates (drawn by `cda_selfplay.market.reset` and passed to gym-CDA as Decimals), and, after every round with each account marked at that round's price, each seat's net position, fees paid and `NAV - init_nav` |

The generator also asserted, for the accounting cases, that gym-CDA refused no order and that its
ledger conserved money (`sum(NAV) + fees == starting cash`) after every round.

The tests fail loudly if a fixture goes stale: the accounting test checks that `reset` still draws
the frozen fee rates and that `stream` still makes the frozen mark prices.

## How they were made

On master `efc4c53`, which still had `deprecated/`, from the repository root, with the script
below saved as `freeze_reference.py` beside this file (it overwrites both JSON files):

```
PYTHONPATH="deprecated:packages/cda_selfplay:packages/cda_selfplay/tests" JAX_PLATFORMS=cpu \
    python packages/cda_selfplay/tests/fixtures/freeze_reference.py
```

The tests at that commit (`git show efc4c53:packages/cda_selfplay/tests/test_jax_book.py`, and
the same for `test_accounting_vs_envs.py`) ran both implementations side by side, and passed
against the same reference package. To remake the fixtures after the package is gone, check out
a commit that has it.

```python
from __future__ import annotations

import json
import os
from decimal import Decimal

import numpy as np

from gym_continuousDoubleAuction.envs.agent.trader import Trader
from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook

import test_accounting_vs_envs as acc

HERE = os.path.dirname(os.path.abspath(__file__))
CASH = Decimal(10**12)  # far more than any seat can spend, so no order is refused for cash


def _resting(ob):
    out = set()
    for side, tree in (("bid", ob.bids), ("ask", ob.asks)):
        for oid, o in tree.order_map.items():
            out.add((side, int(oid), int(o.price), int(o.quantity), int(o.trade_id)))
    return out


def book_case(seed: int, rule: str) -> dict:
    rng = np.random.default_rng(seed)
    ob = OrderBook(matching_rule=rule)
    orders, fills = [], []
    for _ in range(600):
        r = rng.random()
        resting = _resting(ob)
        if r < 0.2 and resting:
            side, oid, *_ = sorted(resting)[rng.integers(len(resting))]
            ob.cancel_order(side, oid)
            orders.append(["cancel", side, oid])
            fills.append([])
            continue
        kind = "market" if r < 0.4 else "limit"
        side = "bid" if rng.random() < 0.5 else "ask"
        price = int(rng.integers(95, 106))
        qty = int(rng.integers(1, 11))
        owner = int(rng.integers(0, 8))
        quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
        if kind == "limit":
            quote["price"] = price
        trades, _ = ob.process_order(quote, False, False)
        orders.append([kind, side, price, qty, owner])
        fills.append(
            [
                [
                    int(t["price"]),
                    int(t["quantity"]),
                    int(t["counter_party"]["ID"]),
                    int(t["counter_party"]["order_id"]),
                ]
                for t in trades
            ]
        )
    return {"orders": orders, "fills": fills, "resting": sorted(list(x) for x in _resting(ob))}


def accounting_case(seed, pro_rata, maker_bps, taker_bps, rounds) -> dict:
    cfg, _, _, rates = acc.market(seed, pro_rata, maker_bps, taker_bps)
    lob = OrderBook(matching_rule="pro_rata" if pro_rata else "fifo")
    traders = [
        Trader(i, cash=CASH, maker_fee_bps=Decimal(m), taker_fee_bps=Decimal(t))
        for i, (m, t) in enumerate(rates)
    ]
    out = []
    for ref, turns in acc.stream(seed, cfg.n_seats, cfg.start_price, rounds):
        for seat, delta, quotes in turns:
            tr = traders[seat]
            for side in ("bid", "ask"):
                tr.place_order("cancel", side, 0, 0, lob, traders)
            if delta:
                side = "bid" if delta > 0 else "ask"
                tr.place_order("market", side, abs(delta), -1.0, lob, traders)
            for name, qty, px in quotes:
                if qty:
                    tr.place_order("limit", name, qty, px, lob, traders)
        assert all(t.acc.num_rejected_step == 0 for t in traders), "gym-CDA refused an order"
        for t in traders:
            t.acc.mark_to_mkt(t.ID, Decimal(ref))
        nav = sum(t.acc.nav for t in traders)
        assert nav + sum(t.acc.fees_paid for t in traders) == sum(t.acc.init_nav for t in traders)
        out.append(
            {
                "ref": ref,
                "pos": [int(t.acc.net_position) for t in traders],
                "fees": [str(t.acc.fees_paid) for t in traders],
                "pnl": [str(t.acc.nav - t.acc.init_nav) for t in traders],
            }
        )
    return {"fee_rates": rates, "rounds": out}


def main() -> None:
    book = {
        "source": "gym-CDA RLlib OrderBook at efc4c53",
        "cases": {
            f"{rule}_seed{seed}": book_case(seed, rule)
            for rule in ("fifo", "pro_rata")
            for seed in (0, 1, 2)
        },
    }
    money = {
        "source": "gym-CDA RLlib Trader and Account at efc4c53",
        "cases": {acc.case_key(*c): accounting_case(*c) for c in acc.CASES},
    }
    for name, data in (("book_reference.json", book), ("accounting_reference.json", money)):
        with open(os.path.join(HERE, name), "w") as fh:
            json.dump(data, fh, separators=(",", ":"))
            fh.write("\n")


if __name__ == "__main__":
    main()
```
