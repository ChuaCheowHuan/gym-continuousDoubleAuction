"""The JAX batch auction equals gym-CDA's `OrderBook.clear_batch`.

A random resting book is built through both books, a batch is opened, a few new orders and
modifies are queued, and the batch is cleared with a reference price and an affordability rule
that turns some owners away. The two must agree on every trade (price, size, init party, counter
party, order ids, what a resting party still holds), on what rests and what lapses, on who sat
out, and on the clock, the last order id and the tick-rule state. Prices inside the auction are
half-ticks in the JAX version, because the reference price is a midpoint.
"""

from decimal import Decimal

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

CAP, QCAP = 32, 16
SIDE = {"bid": ob.BID, "ask": ob.ASK}
_process = jax.jit(ob.process_order)
_queue_order = jax.jit(ob.queue_order)
_queue_modify = jax.jit(ob.queue_modify)


@jax.jit
def _clear(book, batch, ref2, has_ref, rule, budget2):
    def affordable(owner, side, qty, p2, lim2, oid, resting):
        return qty * p2 <= budget2[owner]

    return ob.clear_batch(book, batch, ref2, has_ref, rule, affordable)


@jax.jit
def _clear_free(book, batch, ref2, has_ref, rule):
    return ob.clear_batch(book, batch, ref2, has_ref, rule, None)


def _resting_gym(book):
    out = set()
    for side, tree in (("bid", book.bids), ("ask", book.asks)):
        for oid, o in tree.order_map.items():
            out.add(
                (side, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id))
            )
    return out


def _resting_jax(book):
    out = set()
    qty = np.asarray(book.qty)
    for s, name in ((ob.BID, "bid"), (ob.ASK, "ask")):
        for i in np.nonzero(qty[s] > 0)[0]:
            out.add(
                (
                    name,
                    int(book.oid[s, i]),
                    int(book.price[s, i]),
                    int(qty[s, i]),
                    int(book.time[s, i]),
                    int(book.owner[s, i]),
                )
            )
    return out


def _party_gym(p):
    limit = p.get("limit_price")
    return (
        int(p["ID"]),
        p["side"],
        int(p["order_id"]),
        int(p["new_book_quantity"] or 0),
        bool(p["resting"]),
        int(limit * 2) if limit is not None else 0,
    )


def _party_jax(t, i, buy):
    return (
        int(t.buy_owner[i] if buy else t.sell_owner[i]),
        "bid" if buy else "ask",
        int(t.buy_oid[i] if buy else t.sell_oid[i]),
        int(t.buy_new_qty[i] if buy else t.sell_new_qty[i]),
        bool(t.buy_resting[i] if buy else t.sell_resting[i]),
        int(t.buy_limit2[i] if buy else t.sell_limit2[i]),
    )


def _trades_for(cleared, q):
    """The trades whose result belongs to queued order `q`, as gym-CDA's records read."""
    t = cleared.trades
    out = []
    for i in range(t.qty.shape[0]):
        if int(t.qty[i]) > 0 and int(t.recv[i]) == q:
            buy = _party_jax(t, i, True)
            sell = _party_jax(t, i, False)
            init, counter = (buy, sell) if bool(t.init_is_buy[i]) else (sell, buy)
            out.append((int(t.price2[i]), int(t.qty[i]), init, counter, int(t.time)))
    return out


def _trades_gym(trades):
    return [
        (
            int(Decimal(str(t["price"])) * 2),
            int(t["quantity"]),
            _party_gym(t["init_party"]),
            _party_gym(t["counter_party"]),
            int(t["timestamp"]),
        )
        for t in trades
    ]


def _scenario(seed, rule, with_budget):
    rng = np.random.default_rng(seed)
    gym = OrderBook(matching_rule=rule)
    jrule = ob.FIFO if rule == "fifo" else ob.PRO_RATA
    book = ob.empty(CAP)
    log = {"book": [], "queue": []}
    for _ in range(int(rng.integers(4, 22))):  # a resting book, built through both
        side = "bid" if rng.random() < 0.5 else "ask"
        price = int(rng.integers(96, 105))
        qty, owner = int(rng.integers(1, 9)), int(rng.integers(0, 6))
        gym.process_order(
            {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": owner},
            False,
            False,
        )
        book = _process(book, SIDE[side], ob.LIMIT, price, qty, owner, jrule)[0]
        log["book"].append([side, price, qty, owner])
    gym.begin_batch()
    batch = ob.empty_batch(QCAP)
    queued = []
    for _ in range(int(rng.integers(2, 12))):
        live = sorted(_resting_gym(gym))
        if live and rng.random() < 0.2:  # a modify while the batch is open
            side, oid, price, qty, _ts, _owner = live[int(rng.integers(len(live)))]
            new_price = int(rng.integers(97, 104)) if rng.random() < 0.6 else price
            new_qty = int(rng.integers(1, 10))
            pending_before = len(gym.pending)
            gym.modify_order(oid, {"side": side, "price": new_price, "quantity": new_qty})
            book, batch = _queue_modify(book, batch, SIDE[side], oid, new_price, new_qty)
            log["queue"].append(["modify", side, oid, new_price, new_qty])
            if len(gym.pending) > pending_before:
                queued.append(gym.pending[-1])
            continue
        kind = "market" if rng.random() < 0.25 else "limit"
        side = "bid" if rng.random() < 0.5 else "ask"
        price, qty, owner = (
            int(rng.integers(95, 106)),
            int(rng.integers(1, 11)),
            int(rng.integers(0, 6)),
        )
        quote = {"type": kind, "side": side, "quantity": qty, "trade_id": owner}
        if kind == "limit":
            quote["price"] = price
        gym.process_order(quote, False, False)
        queued.append(gym.pending[-1])
        log["queue"].append([kind, side, price, qty, owner])
        book, batch = _queue_order(
            book, batch, SIDE[side], ob.MARKET if kind == "market" else ob.LIMIT, price, qty, owner
        )
    ref2 = int(rng.integers(194, 210)) if rng.random() < 0.8 else None
    budget = {o: int(rng.integers(150, 1500)) if with_budget else 10**9 for o in range(6)}
    return gym, book, batch, queued, ref2, budget, jrule, log


def _compare(seed, rule, with_budget):
    gym, book, batch, queued, ref2, budget, jrule, _log = _scenario(seed, rule, with_budget)
    where = f"{rule} seed {seed} budget {with_budget}"
    ref = None if ref2 is None else Decimal(ref2) / 2
    afford = (
        (lambda tid, side, qty, price, limit, oid: Decimal(qty) * price <= budget[tid])
        if with_budget
        else None
    )
    cleared_gym = gym.clear_batch(reference_price=ref, affordable=afford)
    if with_budget:
        budget2 = jnp.array([2 * budget[o] for o in range(6)], jnp.int32)
        book, cleared = _clear(book, batch, ref2 or 0, ref2 is not None, jrule, budget2)
    else:
        book, cleared = _clear_free(book, batch, ref2 or 0, ref2 is not None, jrule)

    assert len(cleared_gym) == len(queued) == int(batch.n), where
    gym_unaff = {q["order_id"] for q in gym.batch_unaffordable}
    jax_unaff = {int(batch.oid[i]) for i in range(int(batch.n)) if bool(cleared.unaffordable[i])}
    assert jax_unaff == gym_unaff, where
    for q, (_tid, trades, in_book) in enumerate(cleared_gym):
        want = _trades_gym(trades)
        got = _trades_for(cleared, q)
        if rule == "fifo":
            assert got == want, (where, q)
        else:
            assert sorted(got) == sorted(want), (where, q)
        rest = (int(cleared.rest_oid[q]), int(cleared.rest_qty[q]))
        wanted_rest = (
            (0, 0) if in_book is None else (int(in_book["order_id"]), int(in_book["quantity"]))
        )
        assert rest == wanted_rest, (where, q)
    assert (int(book.clock), int(book.next_oid)) == (gym.time, gym.next_order_id), where
    assert int(book.batch_sign) == (gym.last_batch_sign or 0), where
    assert int(book.overflow) == 0
    assert _resting_jax(book) == _resting_gym(gym), where
    return sum(1 for _, trades, _ in cleared_gym if trades), bool(gym_unaff)


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("with_budget", [False, True], ids=["free", "budgeted"])
def test_random_batches_clear_as_gym_cda_does(rule, with_budget):
    traded = turned_away = 0
    for seed in range(60):
        n, away = _compare(seed, rule, with_budget)
        traded += n
        turned_away += away
    assert traded > 40, "too few batches traded for the comparison to mean anything"
    if with_budget:
        assert turned_away > 5, "the affordability rule never turned anyone away"
