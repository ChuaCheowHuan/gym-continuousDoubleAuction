"""The JAX book fills exactly as gym-CDA's OrderBook does, on the same orders.

Random sequences of limit orders, market orders and cancels go through both
books. After every order the fills must match one for one, in priority order:
price, quantity, the resting order's owner and its order id. At the end both
books must hold the same resting orders.
"""

from __future__ import annotations

import numpy as np
import pytest

jax = pytest.importorskip("jax")
pytest.importorskip("gym_continuousDoubleAuction")

import jax.numpy as jnp  # noqa: E402

from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook  # noqa: E402

from cda_selfplay import book as jb  # noqa: E402

_submit = jax.jit(jb.submit)
_cancel = jax.jit(jb.cancel)


def _gym_resting(ob):
    out = set()
    for side, tree in (("bid", ob.bids), ("ask", ob.asks)):
        for oid, o in tree.order_map.items():
            out.add((side, int(oid), int(o.price), int(o.quantity), int(o.trade_id)))
    return out


def _jax_resting(book):
    out = set()
    qty = np.asarray(book.qty)
    for s, name in ((jb.BID, "bid"), (jb.ASK, "ask")):
        for i in np.nonzero(qty[s] > 0)[0]:
            out.add(
                (
                    name,
                    int(book.oid[s, i]),
                    int(book.price[s, i]),
                    int(qty[s, i]),
                    int(book.owner[s, i]),
                )
            )
    return out


def _jax_fills(fills):
    q = np.asarray(fills.qty)
    idx = np.nonzero(q > 0)[0]
    idx = idx[np.argsort(np.asarray(fills.rank)[idx])]
    return [(int(fills.price[i]), int(q[i]), int(fills.owner[i]), int(fills.oid[i])) for i in idx]


def _gym_fills(trades):
    return [
        (
            int(t["price"]),
            int(t["quantity"]),
            int(t["counter_party"]["ID"]),
            int(t["counter_party"]["order_id"]),
        )
        for t in trades
    ]


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_fills_and_book_match_gym_cda(seed, rule):
    rng = np.random.default_rng(seed)
    ob = OrderBook(matching_rule=rule)
    jrule = jb.FIFO if rule == "fifo" else jb.PRO_RATA
    book = jb.empty(256)
    for step in range(600):
        r = rng.random()
        resting = _gym_resting(ob)
        if r < 0.2 and resting:
            side, oid, *_ = sorted(resting)[rng.integers(len(resting))]
            ob.cancel_order(side, oid)
            book = _cancel(book, oid)
            continue
        kind = jb.MARKET if r < 0.4 else jb.LIMIT
        side = jb.BID if rng.random() < 0.5 else jb.ASK
        price = int(rng.integers(95, 106))
        qty = int(rng.integers(1, 11))
        owner = int(rng.integers(0, 8))
        quote = {
            "type": "market" if kind == jb.MARKET else "limit",
            "side": "bid" if side == jb.BID else "ask",
            "quantity": qty,
            "trade_id": owner,
        }
        if kind == jb.LIMIT:
            quote["price"] = price
        trades, _ = ob.process_order(quote, False, False)
        book, fills, _, _ = _submit(book, side, kind, price, qty, owner, jrule)
        assert sorted(_jax_fills(fills)) == sorted(_gym_fills(trades)), (
            f"{rule} seed {seed}, order {step}"
        )
        if rule == "fifo":
            assert _jax_fills(fills) == _gym_fills(trades), f"seed {seed}, order {step}"
    assert int(book.overflow) == 0
    assert _jax_resting(book) == _gym_resting(ob)


def test_market_remainder_lapses_and_limit_rests():
    book = jb.empty(8)
    book, _, _, oid = _submit(book, jb.ASK, jb.LIMIT, 101, 3, 1)
    assert int(oid) == 1
    book, fills, rem, rested = _submit(book, jb.BID, jb.MARKET, 0, 5, 2)
    assert int(fills.qty.sum()) == 3 and int(rem) == 2 and int(rested) == 0
    assert int(jnp.sum(book.qty)) == 0
    book, fills, rem, rested = _submit(book, jb.BID, jb.LIMIT, 100, 4, 2)
    assert int(fills.qty.sum()) == 0 and int(rested) == 3
    assert int(jnp.sum(book.qty[jb.BID])) == 4
