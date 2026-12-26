"""The JAX order book equals gym-CDA's `OrderBook` on the same operations.

Random streams of limit orders, market orders, cancels and modifies go through the JAX book.
After every operation the fills must match gym-CDA's one for one, in priority order, with the same
order ids, new book quantities, init-party and time stamps; the book's time and last order id must
agree; at the end both books must hold the same resting orders. gym-CDA's answers are stored in
`golden/book_cases.json` (`golden/generate_book.py` (tag `rllib-final`) plays `play_stream` through gym-CDA's book,
storing a digest of each answer). Then the specific rules that the streams only reach by luck: a
modify's priority, a cancel's clock, the own-order ranking, against stored answers too.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

_process = jax.jit(ob.process_order)
_cancel = jax.jit(ob.cancel_order)
_modify = jax.jit(ob.modify_order)
SIDE = {"bid": ob.BID, "ask": ob.ASK}
CASES = "book_cases.json"
STREAMS = [(seed, rule) for rule in ("fifo", "pro_rata") for seed in (0, 1)]
RANKING_SEEDS = (0, 1, 2)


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


class JaxBook:
    """The JAX book behind `play_stream`'s calls; `golden/generate_book.py` (tag `rllib-final`) has gym-CDA's."""

    def __init__(self, rule):
        self.rule = ob.FIFO if rule == "fifo" else ob.PRO_RATA
        self.book = ob.empty(256)

    def resting(self):
        return _jax_resting(self.book)

    def cancel(self, side, oid):
        self.book = _cancel(self.book, SIDE[side], oid)

    def modify(self, side, oid, price, qty, owner):
        self.book, fills, rest = _modify(self.book, SIDE[side], oid, price, qty, self.rule)
        found = [] if owner is None else _jax_fills(fills, owner, SIDE[side], self.book.clock)
        return found, [int(rest[0]), int(rest[1])]

    def process(self, kind, side, price, qty, owner):
        k = ob.MARKET if kind == "market" else ob.LIMIT
        self.book, fills, rest = _process(self.book, SIDE[side], k, price, qty, owner, self.rule)
        return _jax_fills(fills, owner, SIDE[side], self.book.clock), [int(rest[0]), int(rest[1])]

    def clock(self):
        return [int(self.book.clock), int(self.book.next_oid)]


def play_stream(b, seed, rule, ops=500):
    """A seeded stream of all four operations through book `b`: each operation's answer (the
    fills, sorted under pro-rata where only the set is fixed; what rests; the clock), then the
    resting orders. The stream picks its cancels and modifies from `b`'s own resting orders."""
    rng = np.random.default_rng(seed)
    answers = []
    for _ in range(ops):
        r = rng.random()
        resting = sorted(b.resting())
        fills, rest = [], [0, 0]
        if r < 0.15:  # cancel, a live order mostly and a stale id sometimes
            if resting and rng.random() < 0.8:
                side, oid, *_ = resting[rng.integers(len(resting))]
            else:
                side, oid = ("bid", "ask")[rng.integers(2)], int(rng.integers(1, 500))
            b.cancel(side, int(oid))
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
            fills, rest = b.modify(side, int(oid), int(price), new_qty, owner)
        else:
            kind = "market" if r < 0.5 else "limit"
            side = "bid" if rng.random() < 0.5 else "ask"
            price = int(rng.integers(95, 106))
            qty = int(rng.integers(1, 11))
            owner = int(rng.integers(0, 8))
            fills, rest = b.process(kind, side, price, qty, owner)
        if rule != "fifo":
            fills = sorted(fills)
        answers.append(digest([fills, rest, b.clock()]))
    return answers, sorted(b.resting())


@pytest.mark.parametrize("seed, rule", STREAMS)
def test_a_random_stream_of_all_four_operations_matches_gym_cda(seed, rule):
    stored = load(CASES)[f"stream/{rule}/{seed}"]
    b = JaxBook(rule)
    answers, resting = play_stream(b, seed, rule)
    for op, (got, want) in enumerate(zip(answers, stored["answers"])):
        assert got == want, f"{rule} seed {seed}: op {op} differs from gym-CDA's"
    assert len(answers) == len(stored["answers"])
    assert int(b.book.overflow) == 0
    assert [list(r) for r in resting] == stored["resting"]


def _put(book, side, price, qty, owner, rule=ob.FIFO):
    return ob.process_order(book, SIDE[side], ob.LIMIT, price, qty, owner, rule)[0]


def _stored_resting(name):
    return {tuple(r) for r in load(CASES)[name]["resting"]}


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
    book = ob.empty(8)
    for owner in (1, 2):
        book = _put(book, "bid", 100, 5, owner)
    stamp = int(book.time[ob.BID][np.argmax(np.asarray(book.oid[ob.BID]) == 1)])
    book, fills, rest = ob.modify_order(book, ob.BID, 1, 100, 3)
    assert int(fills.qty.sum()) == 0 and (int(rest.oid), int(rest.qty)) == (1, 3)
    assert _jax_resting(book) == _stored_resting("modify_lowers")
    assert int(book.time[ob.BID][np.argmax(np.asarray(book.oid[ob.BID]) == 1)]) == stamp


def test_a_modify_that_raises_the_size_goes_to_the_back():
    book = ob.empty(8)
    for owner in (1, 2):
        book = _put(book, "bid", 100, 5, owner)
    book, _, rest = ob.modify_order(book, ob.BID, 1, 100, 8)
    assert (int(rest.oid), int(rest.qty)) == (1, 8)
    assert _jax_resting(book) == _stored_resting("modify_raises")
    slots, count = ob.own_priority(book, ob.BID, 2)
    assert int(book.oid[ob.BID][slots[0]]) == 2  # owner 2's order is now ahead of order 1


def test_a_modify_across_the_spread_trades_and_keeps_its_order_id():
    stored = load(CASES)["modify_across"]
    book = ob.empty(8)
    book = _put(book, "ask", 102, 4, 7)
    book = _put(book, "bid", 100, 6, 1)
    before = int(book.next_oid)
    book, fills, rest = ob.modify_order(book, ob.BID, 2, 102, 6)
    assert [list(f) for f in _jax_fills(fills, 1, ob.BID, book.clock)] == stored["fills"]
    assert [int(rest.oid), int(rest.qty)] == stored["rest"] == [2, 2]
    assert int(book.next_oid) == before  # a modify takes no new id
    assert _jax_resting(book) == _stored_resting("modify_across")


def test_a_cancel_of_a_missing_order_still_advances_the_clock():
    book = ob.cancel_order(ob.empty(8), ob.BID, 99)
    assert [int(book.clock), int(book.next_oid)] == load(CASES)["cancel_missing"] == [1, 0]


def test_a_modify_of_a_missing_order_advances_the_clock_and_does_nothing_else():
    stored = load(CASES)["modify_missing"]
    assert stored == {"trades": 0, "rested": False, "clock": 1}
    book, fills, rest = ob.modify_order(ob.empty(8), ob.ASK, 5, 100, 2)
    assert int(fills.qty.sum()) == 0 and int(rest.oid) == 0
    assert int(book.clock) == stored["clock"] and not int(jnp.sum(book.qty))


def test_a_full_side_drops_the_remainder_and_counts_it():
    book = ob.empty(2)
    for owner in range(3):
        book = ob.process_order(book, ob.BID, ob.LIMIT, 100 - owner, 1, owner)[0]
    assert int(book.overflow) == 1 and int(jnp.sum(book.qty[ob.BID])) == 2


def test_a_quantity_of_zero_changes_nothing_where_gym_cda_raises():
    assert load(CASES)["zero_quantity_raises"] is True  # gym-CDA raises ValueError
    book = ob.empty(4)
    same, fills, rest = ob.process_order(book, ob.BID, ob.LIMIT, 100, 0, 1)
    assert all(bool(jnp.array_equal(a, b)) for a, b in zip(same, book))
    assert int(fills.qty.sum()) == 0 and int(rest.oid) == 0


def ranking_orders(seed):
    """The 60 seeded limit orders of the own-order ranking test: (side, price, qty, owner)."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(60):
        side = ("bid", "ask")[rng.integers(2)]
        price = int(rng.integers(90, 100)) if side == "bid" else int(rng.integers(101, 111))
        out.append((side, price, int(rng.integers(1, 6)), int(rng.integers(0, 3))))
    return out


@pytest.mark.parametrize("seed", RANKING_SEEDS)
def test_the_own_order_ranking_is_the_order_gym_cda_lists_them_in(seed):
    """gym-CDA lists an owner's orders best price first, oldest first within a level."""
    stored = load(CASES)[f"ranking/{seed}"]
    book = ob.empty(64)
    for order in ranking_orders(seed):
        book = _put(book, *order)
    for side in ("bid", "ask"):
        for owner in range(3):
            slots, count = ob.own_priority(book, SIDE[side], owner)
            got = [int(book.oid[SIDE[side]][s]) for s in np.asarray(slots)[: int(count)]]
            assert got == stored[f"{side}/{owner}"], (side, owner)


def test_the_book_runs_under_jit_and_vmap():
    books = jax.vmap(lambda _: ob.empty(8))(jnp.arange(4))
    step = jax.vmap(lambda b, p: ob.process_order(b, ob.BID, ob.LIMIT, p, 2, 1)[0])
    out = step(books, jnp.array([100, 101, 102, 103]))
    assert out.qty.shape == (4, 2, 8) and [int(x) for x in out.clock] == [1, 1, 1, 1]
    assert int(out.price[2, ob.BID].max()) == 102
