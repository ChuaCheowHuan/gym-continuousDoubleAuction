"""A fixed-size JAX limit order book that behaves as gym-CDA's `OrderBook` does.

The counterpart of `gym_continuousDoubleAuction/envs/orderbook/orderbook.py`, with gym-CDA's
`order.py`, `orderlist.py` and `ordertree.py` folded into the arrays below: a side is a row of
`capacity` slots, an empty slot has quantity 0, and priority is not a pointer chain but an order
computed from price and time stamp. Prices are integer ticks, quantities integer contracts.

What is reproduced, operation by operation (docs/parity_divergences.md lists what is not):

* `process_order`: the clock advances by one and a new order id is taken, for a market order as
  for a limit order. A limit order first fills every resting opposite order it crosses, best price
  first and oldest first within a price; what is left rests behind the others at its price. A
  market order fills the same way with no limit; what is left lapses. A resting order keeps its
  place and its time stamp when it is partly filled.
* `matching_rule`: `FIFO`, or `PRO_RATA`, under which a level the order only partly takes splits
  the quantity as `floor(remaining x size / level size)` with the leftover contracts one each to
  the oldest orders of that level.
* `cancel_order`: the clock advances by one whether or not the order exists.
* `modify_order`: the clock advances by one. A modify that keeps the price and does not raise the
  size changes the order in place and keeps its place in the queue. Any other modify removes the
  order and processes it again as a limit order under the same id (it may trade, and what is left
  rests at the back of its level); no new id is taken.

Everything is a pure function of the book, so it runs under `jit` and `vmap`.
"""

from __future__ import annotations

from typing import NamedTuple

import jax
import jax.numpy as jnp

BID, ASK = 0, 1
LIMIT, MARKET = 0, 1
FIFO, PRO_RATA = 0, 1
_I = jnp.int32
_BIG = _I(2**30)


class Book(NamedTuple):
    price: jax.Array  # int32 [2, C], in ticks
    qty: jax.Array  # int32 [2, C]; 0 = empty slot
    time: jax.Array  # int32 [2, C], the time stamp that decides priority within a price
    owner: jax.Array  # int32 [2, C], gym-CDA's trade_id
    oid: jax.Array  # int32 [2, C], the order id
    clock: jax.Array  # int32 scalar, the book's time (gym-CDA's `time`)
    next_oid: jax.Array  # int32 scalar, the last order id taken (gym-CDA's `next_order_id`)
    overflow: jax.Array  # int32 scalar, limit remainders dropped for lack of a free slot


class Fills(NamedTuple):
    """One operation's fills against the opposite side, slot by slot (qty 0 = no fill)."""

    qty: jax.Array  # int32 [C]
    price: jax.Array  # int32 [C], the resting order's price
    owner: jax.Array  # int32 [C], the counter party
    oid: jax.Array  # int32 [C], the counter party's order id
    new_qty: jax.Array  # int32 [C], what the resting order still holds (0: it is gone)
    rank: jax.Array  # int32 [C], the fill's position in priority order


class Resting(NamedTuple):
    """What of the order rests in the book afterwards (gym-CDA's `order_in_book`)."""

    oid: jax.Array  # int32 scalar, 0 when nothing rests
    qty: jax.Array  # int32 scalar


def empty(capacity: int) -> Book:
    z = jnp.zeros((2, capacity), _I)
    zero = _I(0)
    return Book(z, z, z, z, z, zero, zero, zero)


def _match(book: Book, side, kind, price, qty, rule):
    """Fill `qty` against the opposite side. Returns (qty array after fills, Fills, remaining)."""
    opp = 1 - side
    o_price, o_qty, o_time = book.price[opp], book.qty[opp], book.time[opp]
    crosses = jnp.where(side == BID, o_price <= price, o_price >= price)
    eligible = (o_qty > 0) & ((kind == MARKET) | crosses)
    # For a buy the lowest ask first, for a sell the highest bid first, then the oldest.
    price_key = jnp.where(eligible, jnp.where(side == BID, o_price, -o_price), _BIG)
    order = jnp.lexsort((o_time, price_key))
    q_sorted = jnp.where(eligible[order], o_qty[order], 0)
    ahead = jnp.cumsum(q_sorted) - q_sorted
    fifo = jnp.clip(qty - ahead, 0, q_sorted)
    # Pro rata: group the sorted orders into levels (time order is kept inside each).
    p_sorted = price_key[order]
    n = o_qty.shape[0]
    idx = jnp.arange(n, dtype=_I)
    new_level = jnp.concatenate([jnp.array([True]), p_sorted[1:] != p_sorted[:-1]])
    level = jnp.cumsum(new_level) - 1
    level_total = jax.ops.segment_sum(q_sorted, level, num_segments=n)[level]
    level_start = jax.ops.segment_min(idx, level, num_segments=n)[level]
    before_level = jax.ops.segment_min(ahead, level, num_segments=n)[level]
    left = jnp.clip(qty - before_level, 0, level_total)
    full = left >= level_total
    floor_share = jnp.where(level_total > 0, (left * q_sorted) // jnp.maximum(level_total, 1), 0)
    residue = left - jax.ops.segment_sum(floor_share, level, num_segments=n)[level]
    extra = ((idx - level_start) < residue).astype(_I)
    pro = jnp.where(full, q_sorted, jnp.where(q_sorted > 0, floor_share + extra, 0))
    fill_sorted = jnp.where(rule == PRO_RATA, pro, fifo)
    fill = jnp.zeros_like(o_qty).at[order].set(fill_sorted.astype(_I))
    rank = jnp.zeros_like(o_qty).at[order].set(idx)
    new_opp = o_qty - fill
    fills = Fills(fill, o_price, book.owner[opp], book.oid[opp], new_opp, rank)
    return book.qty.at[opp].set(new_opp), fills, qty - fill.sum()


def _rest(book: Book, qty_arr, side, kind, price, remaining, owner, oid, t):
    """Rest what is left of a limit order in the first free slot of its own side."""
    own_free = qty_arr[side] == 0
    slot = jnp.argmax(own_free)
    wants = (kind == LIMIT) & (remaining > 0)
    can_rest = wants & own_free[slot]

    def put(a, v):
        return a.at[side, slot].set(jnp.where(can_rest, v, a[side, slot]))

    new = book._replace(
        price=put(book.price, price.astype(_I)),
        qty=put(qty_arr, remaining.astype(_I)),
        time=put(book.time, t),
        owner=put(book.owner, owner.astype(_I)),
        oid=put(book.oid, oid),
        overflow=book.overflow + (wants & ~own_free[slot]).astype(_I),
    )
    return new, Resting(
        jnp.where(can_rest, oid, _I(0)), jnp.where(can_rest, remaining, 0).astype(_I)
    )


def _no_fills(book: Book) -> Fills:
    z = jnp.zeros_like(book.qty[0])
    return Fills(z, z, z, z, z, z)


def process_order(book: Book, side, kind, price, qty, owner, rule=FIFO):
    """Process one market or limit order. Returns (book, fills, resting).

    A quantity of 0 or less changes nothing, not even the clock; gym-CDA raises `ValueError`
    there, which a jitted function cannot (register entry 8).
    """
    side, kind, price, qty, owner = (jnp.asarray(x, _I) for x in (side, kind, price, qty, owner))
    valid = qty > 0
    oid = book.next_oid + 1
    t = book.clock + 1
    qty_arr, fills, remaining = _match(book, side, kind, price, qty, rule)
    stamped = book._replace(clock=t, next_oid=oid)
    new, resting = _rest(stamped, qty_arr, side, kind, price, remaining, owner, oid, t)
    new = new._replace(qty=new.qty)
    keep = jax.tree.map(lambda a, b: jnp.where(valid, a, b), new, book)
    fills = jax.tree.map(lambda a: jnp.where(valid, a, jnp.zeros_like(a)), fills)
    return keep, fills, Resting(jnp.where(valid, resting.oid, 0), jnp.where(valid, resting.qty, 0))


def cancel_order(book: Book, side, oid) -> Book:
    """Remove the resting order `oid` from `side`. The clock advances whether or not it exists."""
    side, oid = jnp.asarray(side, _I), jnp.asarray(oid, _I)
    hit = (book.oid[side] == oid) & (book.qty[side] > 0)
    qty = book.qty.at[side].set(jnp.where(hit, 0, book.qty[side]))
    return book._replace(qty=qty, clock=book.clock + 1)


def modify_order(book: Book, side, oid, price, qty, rule=FIFO):
    """Change a resting order's price and size. Returns (book, fills, resting).

    A modify that keeps the price and does not raise the size is applied in place and keeps the
    order's place in the queue and its time stamp. Any other is a removal and a new limit order
    under the same id and the new time, so it can trade and goes to the back of its level.
    """
    side, price, qty, oid = (jnp.asarray(x, _I) for x in (side, price, qty, oid))
    t = book.clock + 1
    hit = (book.oid[side] == oid) & (book.qty[side] > 0)
    found = hit.any()
    slot = jnp.argmax(hit)
    orig_price, orig_qty = book.price[side, slot], book.qty[side, slot]
    owner = book.owner[side, slot]
    valid = found & (qty > 0)
    in_place = valid & (price == orig_price) & (qty <= orig_qty)
    reprocess = valid & ~in_place

    ticked = book._replace(clock=t)
    # In place: only the size changes.
    placed = ticked._replace(qty=ticked.qty.at[side, slot].set(jnp.where(in_place, qty, orig_qty)))
    # Reprocess: take the order out, then match and rest it again under the same id and time.
    removed = ticked.qty.at[side, slot].set(jnp.where(reprocess, 0, ticked.qty[side, slot]))
    gone = ticked._replace(qty=removed)
    qty_arr, fills, remaining = _match(gone, side, LIMIT, price, qty, rule)
    again, resting = _rest(gone, qty_arr, side, LIMIT, price, remaining, owner, oid, t)

    out = jax.tree.map(
        lambda a, b, c: jnp.where(reprocess, a, jnp.where(in_place, b, c)), again, placed, ticked
    )
    fills = jax.tree.map(lambda a: jnp.where(reprocess, a, jnp.zeros_like(a)), fills)
    resting = Resting(
        jnp.where(reprocess, resting.oid, jnp.where(in_place, oid, 0)),
        jnp.where(reprocess, resting.qty, jnp.where(in_place, qty, 0)).astype(_I),
    )
    return out, fills, resting


def best(book: Book):
    """(best bid, best ask); a side that is empty gives -BIG for bids and BIG for asks."""
    bid = jnp.max(jnp.where(book.qty[BID] > 0, book.price[BID], -_BIG))
    ask = jnp.min(jnp.where(book.qty[ASK] > 0, book.price[ASK], _BIG))
    return bid, ask


def volume(book: Book, side):
    """The total resting size on `side` (gym-CDA's tree `volume`)."""
    return jnp.sum(book.qty[side])


def own_priority(book: Book, side, owner):
    """`owner`'s resting orders on `side` in priority order: best price first, oldest first.

    Returns (slots, count): the first `count` entries of `slots` are the owner's orders, the
    order gym-CDA's `order_slot` counts them in.
    """
    mine = (book.owner[side] == owner) & (book.qty[side] > 0)
    key = jnp.where(mine, jnp.where(side == BID, -book.price[side], book.price[side]), _BIG)
    return jnp.lexsort((book.time[side], key)), mine.sum()
