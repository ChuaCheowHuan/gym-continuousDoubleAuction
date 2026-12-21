"""The JAX order book equals gym-CDA's `OrderBook` on the same operations.

Random streams of limit orders, market orders, cancels and modifies go through both books. After
every operation the fills must match one for one, in priority order, with the same order ids, new
book quantities, init-party and time stamps; the book's time and last order id must agree; at the
end both books must hold the same resting orders. Then the specific rules that the streams only
reach by luck: a modify's priority, a cancel's clock, the own-order ranking.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

_process = jax.jit(ob.process_order)
_cancel = jax.jit(ob.cancel_order)
_modify = jax.jit(ob.modify_order)
SIDE = {"bid": ob.BID, "ask": ob.ASK}


def _gym_resting(book):
    out = set()
    for side, tree in (("bid", book.bids), ("ask", book.asks)):
        for oid, o in tree.order_map.items():
            out.add(
                (side, int(oid), int(o.price), int(o.quantity), int(o.timestamp), int(o.trade_id))
            )
    return out


def _jax_resting(book):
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


def _jax_fills(fills, init_owner, side, clock):
    """The fills as gym-CDA's trade records read, in priority order."""
    q = np.asarray(fills.qty)
    idx = np.nonzero(q > 0)[0]
    idx = idx[np.argsort(np.asarray(fills.rank)[idx])]
    init_side = "bid" if side == ob.BID else "ask"
    return [
        (
            int(fills.price[i]),
            int(q[i]),
            int(fills.owner[i]),
            int(fills.oid[i]),
            int(fills.new_qty[i]),
            int(init_owner),
            init_side,
            int(clock),
        )
        for i in idx
    ]


def _gym_fills(trades):
    return [
        (
            int(t["price"]),
            int(t["quantity"]),
            int(t["counter_party"]["ID"]),
            int(t["counter_party"]["order_id"]),
            int(t["counter_party"]["new_book_quantity"] or 0),
            int(t["init_party"]["ID"]),
            t["init_party"]["side"],
            int(t["timestamp"]),
        )
        for t in trades
    ]


def _resting_of(order_in_book):
    return (
        (0, 0)
        if order_in_book is None
        else (
            int(order_in_book["order_id"]),
            int(order_in_book["quantity"]),
        )
    )


def _assert_clocks(gym, book, where):
    assert int(book.clock) == gym.time, f"clock {where}"
    assert int(book.next_oid) == gym.next_order_id, f"order id {where}"


@pytest.mark.parametrize("rule", ["fifo", "pro_rata"])
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_a_random_stream_of_all_four_operations_matches_gym_cda(seed, rule):
    rng = np.random.default_rng(seed)
    gym = OrderBook(matching_rule=rule)
    jrule = ob.FIFO if rule == "fifo" else ob.PRO_RATA
    book = ob.empty(256)
    for step in range(500):
        r = rng.random()
        resting = sorted(_gym_resting(gym))
        where = f"{rule} seed {seed} op {step}"
        if r < 0.15:  # cancel, a live order mostly and a stale id sometimes
            if resting and rng.random() < 0.8:
                side, oid, *_ = resting[rng.integers(len(resting))]
            else:
                side, oid = ("bid", "ask")[rng.integers(2)], int(rng.integers(1, 500))
            gym.cancel_order(side, oid)
            book = _cancel(book, SIDE[side], oid)
        elif r < 0.30:  # modify a live order (or a stale id): price and size both change
            if resting and rng.random() < 0.85:
                side, oid, price, _qty, _ts, owner = resting[rng.integers(len(resting))]
            else:
                side, oid, price, owner = (
                    ("bid", "ask")[rng.integers(2)],
                    int(rng.integers(1, 500)),
                    100,
                    None,
                )
            if rng.random() < 0.5:  # a new price; otherwise the same, so the in-place branch is hit
                price = int(rng.integers(95, 106))
            new_qty = int(rng.integers(1, 13))
            trades, in_book = gym.modify_order(
                oid, {"side": side, "price": price, "quantity": new_qty}
            )
            book, fills, rest = _modify(book, SIDE[side], oid, price, new_qty, jrule)
            if owner is not None:
                assert _gym_fills(trades) == _jax_fills(fills, owner, SIDE[side], book.clock), where
            assert (int(rest[0]), int(rest[1])) == _resting_of(in_book), where
        else:
            kind = ob.MARKET if r < 0.5 else ob.LIMIT
            side = ob.BID if rng.random() < 0.5 else ob.ASK
            price = int(rng.integers(95, 106))
            qty = int(rng.integers(1, 11))
            owner = int(rng.integers(0, 8))
            quote = {
                "type": "market" if kind == ob.MARKET else "limit",
                "side": "bid" if side == ob.BID else "ask",
                "quantity": qty,
                "trade_id": owner,
            }
            if kind == ob.LIMIT:
                quote["price"] = price
            trades, in_book = gym.process_order(quote, False, False)
            book, fills, rest = _process(book, side, kind, price, qty, owner, jrule)
            got = _jax_fills(fills, owner, side, book.clock)
            want = _gym_fills(trades)
            if rule == "fifo":
                assert got == want, where
            else:
                assert sorted(got) == sorted(want), where
            assert (int(rest[0]), int(rest[1])) == _resting_of(in_book), where
        _assert_clocks(gym, book, where)
    assert int(book.overflow) == 0
    assert _jax_resting(book) == _gym_resting(gym)


def _gym_book(rule="fifo"):
    return OrderBook(matching_rule=rule)


def _put(gym, book, side, price, qty, owner, rule=ob.FIFO):
    """The same limit order into both books."""
    gym.process_order(
        {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": owner},
        False,
        False,
    )
    return ob.process_order(book, SIDE[side], ob.LIMIT, price, qty, owner, rule)[0]


def test_a_market_order_that_outruns_the_book_lapses():
    book = ob.process_order(ob.empty(8), ob.ASK, ob.LIMIT, 101, 3, 1)[0]
    book, fills, rest = ob.process_order(book, ob.BID, ob.MARKET, 0, 5, 2)
    assert int(fills.qty.sum()) == 3 and int(rest.oid) == 0 and int(jnp.sum(book.qty)) == 0


def test_a_limit_order_rests_behind_the_orders_already_at_its_price():
    book = ob.empty(8)
    for owner in (1, 2):
        book = ob.process_order(book, ob.BID, ob.LIMIT, 100, 4, owner)[0]
    book, fills, _ = ob.process_order(book, ob.ASK, ob.MARKET, 0, 5, 9)
    assert [int(fills.owner[i]) for i in np.argsort(np.asarray(fills.rank)) if fills.qty[i]] == [
        1,
        2,
    ]
    assert sorted(int(q) for q in fills.qty if q) == [1, 4]


def test_a_modify_that_lowers_the_size_keeps_its_place_and_time_stamp():
    gym, book = _gym_book(), ob.empty(8)
    for owner in (1, 2):
        book = _put(gym, book, "bid", 100, 5, owner)
    stamp = int(book.time[ob.BID][np.argmax(np.asarray(book.oid[ob.BID]) == 1)])
    book, fills, rest = ob.modify_order(book, ob.BID, 1, 100, 3)
    gym.modify_order(1, {"side": "bid", "price": 100, "quantity": 3})
    assert int(fills.qty.sum()) == 0 and (int(rest.oid), int(rest.qty)) == (1, 3)
    assert _jax_resting(book) == _gym_resting(gym)
    assert int(book.time[ob.BID][np.argmax(np.asarray(book.oid[ob.BID]) == 1)]) == stamp


def test_a_modify_that_raises_the_size_goes_to_the_back():
    gym, book = _gym_book(), ob.empty(8)
    for owner in (1, 2):
        book = _put(gym, book, "bid", 100, 5, owner)
    book, _, rest = ob.modify_order(book, ob.BID, 1, 100, 8)
    gym.modify_order(1, {"side": "bid", "price": 100, "quantity": 8})
    assert (int(rest.oid), int(rest.qty)) == (1, 8)
    assert _jax_resting(book) == _gym_resting(gym)
    slots, count = ob.own_priority(book, ob.BID, 2)
    assert int(book.oid[ob.BID][slots[0]]) == 2  # owner 2's order is now ahead of order 1


def test_a_modify_across_the_spread_trades_and_keeps_its_order_id():
    gym, book = _gym_book(), ob.empty(8)
    book = _put(gym, book, "ask", 102, 4, 7)
    book = _put(gym, book, "bid", 100, 6, 1)
    before = int(book.next_oid)
    trades, in_book = gym.modify_order(2, {"side": "bid", "price": 102, "quantity": 6})
    book, fills, rest = ob.modify_order(book, ob.BID, 2, 102, 6)
    assert _gym_fills(trades) == _jax_fills(fills, 1, ob.BID, book.clock)
    assert (int(rest.oid), int(rest.qty)) == _resting_of(in_book) == (2, 2)
    assert int(book.next_oid) == before  # a modify takes no new id
    assert _jax_resting(book) == _gym_resting(gym)


def test_a_cancel_of_a_missing_order_still_advances_the_clock():
    gym, book = _gym_book(), ob.empty(8)
    gym.cancel_order("bid", 99)
    book = ob.cancel_order(book, ob.BID, 99)
    assert int(book.clock) == gym.time == 1 and int(book.next_oid) == gym.next_order_id == 0


def test_a_modify_of_a_missing_order_advances_the_clock_and_does_nothing_else():
    gym, book = _gym_book(), ob.empty(8)
    trades, in_book = gym.modify_order(5, {"side": "ask", "price": 100, "quantity": 2})
    book, fills, rest = ob.modify_order(book, ob.ASK, 5, 100, 2)
    assert trades == [] and in_book is None
    assert int(fills.qty.sum()) == 0 and int(rest.oid) == 0
    assert int(book.clock) == gym.time == 1 and not int(jnp.sum(book.qty))


def test_a_full_side_drops_the_remainder_and_counts_it():
    book = ob.empty(2)
    for owner in range(3):
        book = ob.process_order(book, ob.BID, ob.LIMIT, 100 - owner, 1, owner)[0]
    assert int(book.overflow) == 1 and int(jnp.sum(book.qty[ob.BID])) == 2


def test_a_quantity_of_zero_changes_nothing_where_gym_cda_raises():
    with pytest.raises(ValueError):
        _gym_book().process_order(
            {"type": "limit", "side": "bid", "price": 100, "quantity": 0, "trade_id": 1},
            False,
            False,
        )
    book = ob.empty(4)
    same, fills, rest = ob.process_order(book, ob.BID, ob.LIMIT, 100, 0, 1)
    assert all(bool(jnp.array_equal(a, b)) for a, b in zip(same, book))
    assert int(fills.qty.sum()) == 0 and int(rest.oid) == 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_own_order_ranking_is_the_order_gym_cda_lists_them_in(seed):
    rng = np.random.default_rng(seed)
    gym, book = _gym_book(), ob.empty(64)
    for _ in range(60):
        side = ("bid", "ask")[rng.integers(2)]
        price = int(rng.integers(90, 100)) if side == "bid" else int(rng.integers(101, 111))
        book = _put(gym, book, side, price, int(rng.integers(1, 6)), int(rng.integers(0, 3)))
    for side, tree in (("bid", gym.bids), ("ask", gym.asks)):
        for owner in range(3):
            if side == "bid":  # best price first: the highest bid, oldest first within a level
                levels = [tree.price_map[p] for p in sorted(tree.price_map, reverse=True)]
            else:
                levels = [tree.price_map[p] for p in sorted(tree.price_map)]
            want = [o.order_id for ol in levels for o in ol if o.trade_id == owner]
            slots, count = ob.own_priority(book, SIDE[side], owner)
            got = [int(book.oid[SIDE[side]][s]) for s in np.asarray(slots)[: int(count)]]
            assert got == want, (side, owner)


def test_the_book_runs_under_jit_and_vmap():
    books = jax.vmap(lambda _: ob.empty(8))(jnp.arange(4))
    step = jax.vmap(lambda b, p: ob.process_order(b, ob.BID, ob.LIMIT, p, 2, 1)[0])
    out = step(books, jnp.array([100, 101, 102, 103]))
    assert out.qty.shape == (4, 2, 8) and [int(x) for x in out.clock] == [1, 1, 1, 1]
    assert int(out.price[2, ob.BID].max()) == 102
