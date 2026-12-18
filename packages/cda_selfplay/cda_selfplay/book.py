"""A fixed-size JAX limit order book with gym-CDA's continuous matching, FIFO or pro-rata.

Benchmark code, not the core market. It reproduces gym-CDA's `OrderBook` under
`matching_rule="fifo"` with integer prices (ticks) and integer sizes:

* a limit order first fills against every resting opposite order it crosses,
  best price first and, within a price, oldest first; what is left rests;
* a market order fills the same way with no price limit; what is left lapses;
* a resting order keeps its time when it is partly filled;
* every order, market or limit, takes the next order id, as gym-CDA's does;
* under `PRO_RATA`, as gym-CDA's `matching_rule="pro_rata"`: levels the order sweeps
  through fill completely, and at the level it only partly takes, each resting order
  gets `floor(remaining * its size / level size)` and the leftover contracts go one
  each to the oldest orders of that level.

Each side is a row of `capacity` slots. A slot with quantity 0 is empty. The
whole match is one vectorized pass: the crossing opposite slots are sorted by
(price priority, time), quantities are cumulated in that order, and each slot
fills `clip(remaining - quantity ahead of it, 0, its quantity)`. That is exactly
what gym-CDA's level-by-level loop does, without a loop. A limit order that
finds no free slot to rest in is dropped and counted in `overflow`.
"""

from __future__ import annotations

from typing import NamedTuple

import jax
import jax.numpy as jnp

BID, ASK = 0, 1
LIMIT, MARKET = 0, 1
FIFO, PRO_RATA = 0, 1
_BIG = jnp.int32(2**30)


class Book(NamedTuple):
    price: jax.Array  # int32 [2, C]
    qty: jax.Array  # int32 [2, C]; 0 = empty slot
    time: jax.Array  # int32 [2, C]
    owner: jax.Array  # int32 [2, C]
    oid: jax.Array  # int32 [2, C]
    clock: jax.Array  # int32 scalar, last time stamp used
    next_oid: jax.Array  # int32 scalar, last order id used
    overflow: jax.Array  # int32 scalar, limit remainders dropped for lack of a slot


class Fills(NamedTuple):
    """One order's fills against the opposite side, slot by slot (0 = no fill)."""

    qty: jax.Array  # int32 [C]
    price: jax.Array  # int32 [C]
    owner: jax.Array  # int32 [C]
    oid: jax.Array  # int32 [C]
    rank: jax.Array  # int32 [C], the fill's position in priority order


def empty(capacity: int) -> Book:
    z = jnp.zeros((2, capacity), jnp.int32)
    zero = jnp.int32(0)
    return Book(z, z, z, z, z, zero, zero, zero)


def submit(book: Book, side, kind, price, qty, owner, rule=FIFO):
    """Process one order under `rule`. Returns (book, fills, remaining, rested_oid or 0)."""
    side = jnp.int32(side)
    opp = 1 - side
    oid = book.next_oid + 1
    t = book.clock + 1

    o_price = book.price[opp]
    o_qty = book.qty[opp]
    o_time = book.time[opp]
    # A buy meets asks at or below its limit; a sell meets bids at or above it.
    crosses = jnp.where(side == BID, o_price <= price, o_price >= price)
    eligible = (o_qty > 0) & ((kind == MARKET) | crosses)
    # Priority: for a buy, lowest ask first; for a sell, highest bid first; then oldest.
    price_key = jnp.where(eligible, jnp.where(side == BID, o_price, -o_price), _BIG)
    # lexsort sorts by the last key first: price priority, then time.
    order = jnp.lexsort((o_time, price_key))
    q_sorted = jnp.where(eligible[order], o_qty[order], 0)
    ahead = jnp.cumsum(q_sorted) - q_sorted
    fifo = jnp.clip(qty - ahead, 0, q_sorted)
    # Pro-rata: group the sorted orders into price levels (time order kept inside each).
    p_sorted = price_key[order]
    n = o_qty.shape[0]
    idx = jnp.arange(n, dtype=jnp.int32)
    new_level = jnp.concatenate([jnp.array([True]), p_sorted[1:] != p_sorted[:-1]])
    level = jnp.cumsum(new_level) - 1
    level_total = jax.ops.segment_sum(q_sorted, level, num_segments=n)[level]
    level_start = jax.ops.segment_min(idx, level, num_segments=n)[level]
    before_level = jax.ops.segment_min(ahead, level, num_segments=n)[level]
    left = jnp.clip(qty - before_level, 0, level_total)
    full = left >= level_total
    floor_share = jnp.where(level_total > 0, (left * q_sorted) // jnp.maximum(level_total, 1), 0)
    residue = left - jax.ops.segment_sum(floor_share, level, num_segments=n)[level]
    extra = ((idx - level_start) < residue).astype(jnp.int32)
    pro = jnp.where(full, q_sorted, jnp.where(q_sorted > 0, floor_share + extra, 0))
    fill_sorted = jnp.where(rule == PRO_RATA, pro, fifo)
    fill = jnp.zeros_like(o_qty).at[order].set(fill_sorted)
    rank = jnp.zeros_like(o_qty).at[order].set(jnp.arange(o_qty.shape[0], dtype=jnp.int32))
    filled = fill.sum()
    remaining = qty - filled

    new_opp_qty = o_qty - fill
    qty_arr = book.qty.at[opp].set(new_opp_qty)
    fills = Fills(fill, o_price, book.owner[opp], book.oid[opp], rank)

    # Rest a limit remainder in the first free slot of its own side.
    own_free = qty_arr[side] == 0
    slot = jnp.argmax(own_free)
    can_rest = (kind == LIMIT) & (remaining > 0) & own_free[slot]
    dropped = (kind == LIMIT) & (remaining > 0) & ~own_free[slot]

    def put(a, v):
        return a.at[side, slot].set(jnp.where(can_rest, v, a[side, slot]))

    new = Book(
        price=put(book.price, jnp.int32(price)),
        qty=put(qty_arr, remaining.astype(jnp.int32)),
        time=put(book.time, t),
        owner=put(book.owner, jnp.int32(owner)),
        oid=put(book.oid, oid),
        clock=t,
        next_oid=oid,
        overflow=book.overflow + dropped.astype(jnp.int32),
    )
    return new, fills, remaining, jnp.where(can_rest, oid, 0)


def cancel(book: Book, oid) -> Book:
    """Remove the resting order with id `oid` from either side (no-op if absent)."""
    hit = (book.oid == oid) & (book.qty > 0)
    return book._replace(qty=jnp.where(hit, 0, book.qty))


def cancel_owner(book: Book, owner) -> Book:
    """Remove every resting order of `owner` (a quote replace)."""
    hit = (book.owner == owner) & (book.qty > 0)
    return book._replace(qty=jnp.where(hit, 0, book.qty))


def best(book: Book):
    """(best bid, best ask), with 0 and a large number when a side is empty."""
    bid = jnp.max(jnp.where(book.qty[BID] > 0, book.price[BID], -_BIG))
    ask = jnp.min(jnp.where(book.qty[ASK] > 0, book.price[ASK], _BIG))
    return bid, ask


def depth(book: Book, levels: int, ref):
    """Size resting at each tick offset 1..levels below (bids) and above (asks) `ref`."""
    offs = jnp.arange(1, levels + 1, dtype=jnp.int32)
    bid_px = ref - offs
    ask_px = ref + offs
    bid = jnp.sum(
        jnp.where(
            (book.price[BID][None, :] == bid_px[:, None]) & (book.qty[BID][None, :] > 0),
            book.qty[BID][None, :],
            0,
        ),
        axis=1,
    )
    ask = jnp.sum(
        jnp.where(
            (book.price[ASK][None, :] == ask_px[:, None]) & (book.qty[ASK][None, :] > 0),
            book.qty[ASK][None, :],
            0,
        ),
        axis=1,
    )
    return bid, ask
