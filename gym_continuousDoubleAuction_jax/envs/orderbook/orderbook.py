"""A fixed-size JAX limit order book that behaves as gym-CDA's `OrderBook` does.

The counterpart of `deprecated/gym_continuousDoubleAuction/envs/orderbook/orderbook.py`, with gym-CDA's
`order.py`, `orderlist.py` and `ordertree.py` folded into the arrays below: a side is a row of
`capacity` slots, an empty slot has quantity 0, and priority is not a pointer chain but an order
computed from price and time stamp. Prices are integer ticks, quantities integer contracts.

What is reproduced, operation by operation (docs/33_divergence_register.md lists what is not):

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
    batch_sign: jax.Array  # int32 scalar, direction of the last batch price move (0 before any)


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
    return Book(z, z, z, z, z, zero, zero, zero, zero)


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


# ---------------------------------------------------------------------------------------------
# Batch clearing (gym-CDA's `begin_batch` / `clear_batch`)
#
# While a batch is open, a new market or limit order is queued instead of matched. `clear_batch`
# then runs one call auction over the queue and the resting book at a single price. Inside the
# auction prices are in HALF-TICKS (twice the tick count, `price2`): the auction's candidate
# prices include the reference price, a book midpoint, so the clearing price can be a half tick.
# ---------------------------------------------------------------------------------------------


class Batch(NamedTuple):
    """The orders queued since the batch opened, in arrival order (gym-CDA's `pending`)."""

    side: jax.Array  # int32 [Q]
    kind: jax.Array  # int32 [Q]
    price: jax.Array  # int32 [Q], in ticks (unused for a market order)
    qty: jax.Array  # int32 [Q]
    owner: jax.Array  # int32 [Q]
    oid: jax.Array  # int32 [Q]
    time: jax.Array  # int32 [Q], the time stamp the order was queued with
    live: jax.Array  # bool [Q]
    n: jax.Array  # int32 scalar, how many are queued
    dropped: jax.Array  # int32 scalar, orders refused because the queue was full


class Trades(NamedTuple):
    """The trades of one clearing, in the order gym-CDA's pairing makes them (qty 0 = unused)."""

    price2: jax.Array  # int32 [T], the clearing price in half-ticks
    qty: jax.Array  # int32 [T]
    buy_owner: jax.Array  # int32 [T]
    buy_oid: jax.Array  # int32 [T], the buyer's order id
    buy_resting: jax.Array  # bool [T], whether the buyer's order was on the book
    buy_new_qty: jax.Array  # int32 [T], what a resting buyer still holds (0: gone)
    buy_limit2: jax.Array  # int32 [T], a resting buyer's limit in half-ticks (else 0)
    sell_owner: jax.Array
    sell_oid: jax.Array
    sell_resting: jax.Array
    sell_new_qty: jax.Array
    sell_limit2: jax.Array
    init_is_buy: jax.Array  # bool [T], whether the buyer is the init party
    recv: jax.Array  # int32 [T], the queued order whose result carries the trade (-1: none)
    time: jax.Array  # int32 scalar, the time stamp of every trade of this clearing


class Cleared(NamedTuple):
    trades: Trades
    price2: jax.Array  # int32 scalar, the clearing price in half-ticks (0 if nothing crossed)
    volume: jax.Array  # int32 scalar, the executable volume
    rest_oid: jax.Array  # int32 [Q], the queued order's id if what is left of it rests, else 0
    rest_qty: jax.Array  # int32 [Q]
    unaffordable: jax.Array  # bool [Q], queued orders that sat out because they could not pay
    filled: jax.Array  # int32 [Q], how much of each queued order traded


def empty_batch(capacity: int) -> Batch:
    z = jnp.zeros((capacity,), _I)
    return Batch(z, z, z, z, z, z, z, jnp.zeros((capacity,), bool), _I(0), _I(0))


def _enqueue(batch: Batch, side, kind, price, qty, owner, oid, t, valid) -> Batch:
    slot = batch.n
    room = valid & (slot < batch.live.shape[0])
    s = jnp.minimum(slot, batch.live.shape[0] - 1)

    def put(a, v):
        return a.at[s].set(jnp.where(room, v, a[s]))

    return batch._replace(
        side=put(batch.side, side),
        kind=put(batch.kind, kind),
        price=put(batch.price, price),
        qty=put(batch.qty, qty),
        owner=put(batch.owner, owner),
        oid=put(batch.oid, oid),
        time=put(batch.time, t),
        live=batch.live.at[s].set(jnp.where(room, True, batch.live[s])),
        n=batch.n + room.astype(_I),
        dropped=batch.dropped + (valid & ~room).astype(_I),
    )


def queue_order(book: Book, batch: Batch, side, kind, price, qty, owner):
    """A new market or limit order while a batch is open: it takes the clock and the next id."""
    side, kind, price, qty, owner = (jnp.asarray(x, _I) for x in (side, kind, price, qty, owner))
    valid = qty > 0
    oid, t = book.next_oid + 1, book.clock + 1
    batch = _enqueue(batch, side, kind, price, qty, owner, oid, t, valid)
    book = book._replace(
        clock=jnp.where(valid, t, book.clock), next_oid=jnp.where(valid, oid, book.next_oid)
    )
    return book, batch


def queue_modify(book: Book, batch: Batch, side, oid, price, qty):
    """A modify while a batch is open: in place as in the sequential book, or the order leaves
    the book and re-enters the queue under the same id and the new time."""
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
    new_qty = jnp.where(in_place, qty, jnp.where(reprocess, 0, orig_qty))
    book = book._replace(clock=t, qty=book.qty.at[side, slot].set(new_qty))
    batch = _enqueue(batch, side, LIMIT, price, qty, owner, oid, t, reprocess)
    return book, batch


def _alloc(mask, ts, qty, quantity, rule):
    """gym-CDA's `allocate` over the orders in `mask`, in time order: each one's fill."""
    n = mask.shape[0]
    order = jnp.argsort(jnp.where(mask, ts, _BIG), stable=True)
    q = jnp.where(mask, qty, 0)[order]
    total = q.sum(dtype=_I)
    ahead = jnp.cumsum(q, dtype=_I) - q
    fifo = jnp.clip(quantity - ahead, 0, q)
    floors = (q * quantity) // jnp.maximum(total, 1)
    residue = quantity - floors.sum(dtype=_I)
    rank = jnp.arange(n, dtype=_I)
    pro = floors + ((rank < residue) & (q > 0)).astype(_I)
    part = jnp.where(rule == PRO_RATA, pro, fifo)
    fills = jnp.where(quantity >= total, q, part)
    return jnp.zeros((n,), _I).at[order].set(fills.astype(_I))


def clear_batch(book: Book, batch: Batch, reference2, has_reference, rule=FIFO, affordable=None):
    """Clear the queued orders against the book at one uniform price. Returns (book, Cleared).

    gym-CDA's `OrderBook.clear_batch`: the price maximises executable volume, then minimises
    the leftover imbalance, then lies nearest `reference2` (the reference price in half-ticks,
    used when `has_reference`), then is the lowest. Everything strictly better fills in full and
    the marginal price level is rationed, resting orders first, under `rule`. A leftover limit
    order rests at its own limit; a leftover market order lapses.

    `affordable(owner, side, qty, price2, limit2, oid, resting)` is asked, for the orders that
    would trade at the clearing price, whether each owner can pay; it returns a bool array over
    the same length. An order that cannot sits out and the auction runs again without it.
    """
    C, Q = book.qty.shape[1], batch.live.shape[0]
    M = 2 * C + Q
    reference2 = jnp.asarray(reference2, _I)
    has_reference = jnp.asarray(has_reference, bool)

    # One list of everything that can take part: bid slots, ask slots, then the queue.
    side = jnp.concatenate([jnp.zeros(C, _I), jnp.ones(C, _I), batch.side])
    price = jnp.concatenate([book.price[BID], book.price[ASK], batch.price])
    qty = jnp.concatenate([book.qty[BID], book.qty[ASK], batch.qty])
    owner = jnp.concatenate([book.owner[BID], book.owner[ASK], batch.owner])
    oid = jnp.concatenate([book.oid[BID], book.oid[ASK], batch.oid])
    ts = jnp.concatenate([book.time[BID], book.time[ASK], batch.time])
    resting = jnp.concatenate([jnp.ones(2 * C, bool), jnp.zeros(Q, bool)])
    valid = jnp.concatenate([book.qty[BID] > 0, book.qty[ASK] > 0, batch.live])
    market = jnp.concatenate([jnp.zeros(2 * C, bool), batch.kind == MARKET])
    lim2 = 2 * price
    idx = jnp.arange(M, dtype=_I)

    def auction(out):
        part = valid & ~out
        cand = jnp.concatenate([lim2, reference2[None]])
        cand_ok = jnp.concatenate(
            [valid & (resting | ~market) & (resting | ~out), has_reference[None]]
        )
        buy = part & (side == BID)
        sell = part & (side == ASK)
        d = jnp.sum(
            jnp.where(buy[None, :] & (market[None, :] | (lim2[None, :] >= cand[:, None])), qty, 0),
            axis=1,
            dtype=_I,
        )
        s = jnp.sum(
            jnp.where(sell[None, :] & (market[None, :] | (lim2[None, :] <= cand[:, None])), qty, 0),
            axis=1,
            dtype=_I,
        )
        ex = jnp.minimum(d, s)
        dist = jnp.where(has_reference, jnp.abs(cand - reference2), 0)
        order = jnp.lexsort((cand, dist, jnp.abs(d - s), -ex, ~cand_ok))
        k = order[0]
        return cand[k].astype(_I), jnp.where(cand_ok.any(), ex[k], 0).astype(_I)

    def round_(state):
        out, _, _, _ = state
        p2, vol = auction(out)
        part = valid & ~out
        if affordable is None:
            new_out = jnp.zeros_like(out)
        else:
            q_buy = part & ~resting & (side == BID) & (market | (lim2 >= p2))
            q_sell = part & ~resting & (side == ASK) & (market | (lim2 <= p2))
            r_ask = part & resting & (side == ASK) & (lim2 <= p2)
            check = q_buy | q_sell | r_ask
            ok = affordable(owner, side, qty, p2, jnp.where(resting, lim2, 0), oid, resting)
            new_out = check & ~ok & (vol > 0)
        done = ~new_out.any()
        return out | new_out, p2, vol, done

    out, p2, vol, _ = jax.lax.while_loop(
        lambda s: ~s[3], round_, (jnp.zeros(M, bool), _I(0), _I(0), jnp.zeros((), bool))
    )
    disturbed = out.any()
    part = valid & ~out
    traded = vol > 0

    # --- allocation, one side at a time -----------------------------------------------------
    def side_fills(is_buy):
        mine = part & (side == (BID if is_buy else ASK))
        better = jnp.where(is_buy, lim2 > p2, lim2 < p2)
        strict = mine & (market | better)
        marg = mine & ~market & (lim2 == p2)
        key = jnp.where(market, -_BIG, jnp.where(is_buy, -lim2, lim2))
        key = jnp.where(strict, key, _BIG)
        sorder = jnp.lexsort((idx, ts, key))
        sq = jnp.where(strict, qty, 0)[sorder]
        sfill = jnp.clip(vol - (jnp.cumsum(sq, dtype=_I) - sq), 0, sq)
        strict_fill = jnp.zeros(M, _I).at[sorder].set(sfill.astype(_I))
        srank = jnp.zeros(M, _I).at[sorder].set(idx)
        left1 = vol - strict_fill.sum(dtype=_I)
        r_fill = _alloc(marg & resting, ts, qty, left1, rule)
        left2 = left1 - r_fill.sum(dtype=_I)
        b_fill = _alloc(marg & ~resting, ts, qty, left2, rule)
        fill = strict_fill + r_fill + b_fill
        group = jnp.where(strict, 0, jnp.where(marg & resting, 1, 2))
        sub = jnp.where(strict, srank, ts)
        return fill, group, sub

    bfill, bgroup, bsub = side_fills(True)
    sfill, sgroup, ssub = side_fills(False)
    bfill, sfill = jnp.where(traded, bfill, 0), jnp.where(traded, sfill, 0)

    # --- pairing the two fill lists into trades ---------------------------------------------
    def listed(fill, group, sub):
        g = jnp.where(fill > 0, group, 3)
        order = jnp.lexsort((idx, sub, g))
        return order, jnp.cumsum(fill[order], dtype=_I)

    border, bc = listed(bfill, bgroup, bsub)
    sorder_, sc = listed(sfill, sgroup, ssub)
    T = 2 * M
    bp = jnp.sort(jnp.concatenate([jnp.zeros(1, _I), bc, sc]))[: T + 1]
    lo, hi = bp[:-1], bp[1:]
    tqty = hi - lo
    bi = jnp.minimum(jnp.searchsorted(bc, lo, side="right"), M - 1)
    si = jnp.minimum(jnp.searchsorted(sc, lo, side="right"), M - 1)
    b = border[bi]
    s = sorder_[si]
    live_t = traded & (tqty > 0)
    b_start = bc[bi] - bfill[b]
    s_start = sc[si] - sfill[s]
    b_new = jnp.where(resting[b], jnp.maximum(qty[b] - (hi - b_start), 0), 0)
    s_new = jnp.where(resting[s], jnp.maximum(qty[s] - (hi - s_start), 0), 0)

    diff = p2 - reference2
    sign = jnp.where(has_reference, (diff > 0).astype(_I) - (diff < 0).astype(_I), 0)
    new_sign = jnp.where(sign != 0, sign, book.batch_sign)
    init_is_buy = jnp.where(
        resting[s] & ~resting[b], True, jnp.where(resting[b] & ~resting[s], False, new_sign >= 0)
    )
    recv_idx = jnp.where(init_is_buy, b, s) - 2 * C
    recv = jnp.where(live_t & (recv_idx >= 0), recv_idx, -1)
    clock = jnp.where(traded, book.clock + 1, book.clock)

    def z(a, v=0):
        return jnp.where(live_t, a, v)

    trades = Trades(
        price2=z(jnp.full((T,), p2, _I)),
        qty=z(tqty),
        buy_owner=z(owner[b]),
        buy_oid=z(oid[b]),
        buy_resting=live_t & resting[b],
        buy_new_qty=z(b_new),
        buy_limit2=z(jnp.where(resting[b], lim2[b], 0)),
        sell_owner=z(owner[s]),
        sell_oid=z(oid[s]),
        sell_resting=live_t & resting[s],
        sell_new_qty=z(s_new),
        sell_limit2=z(jnp.where(resting[s], lim2[s], 0)),
        init_is_buy=live_t & init_is_buy,
        recv=recv,
        time=clock,
    )

    # --- apply the fills to the resting book ------------------------------------------------
    fill_all = bfill + sfill
    rest_fill = fill_all[: 2 * C].reshape(2, C)
    book = book._replace(
        qty=book.qty - rest_fill,
        clock=clock,
        batch_sign=jnp.where(traded, new_sign, book.batch_sign),
    )

    # --- leftover limit orders rest at their own limit, in queue order ----------------------
    q_filled = fill_all[2 * C :]
    q_part = ~out[2 * C :] & batch.live
    left = jnp.where(q_part, batch.qty - q_filled, 0)

    def rest_one(bk, x):
        sd, kd, pr, ql, ow, od, tm, lf = x
        bid_p, ask_p = best(bk)
        nb = (bk.qty[BID] > 0).any()
        na = (bk.qty[ASK] > 0).any()
        cross = jnp.where(sd == BID, na & (pr >= ask_p), nb & (pr <= bid_p))
        skip = disturbed & cross
        kind = jnp.where(skip, MARKET, kd)
        bk2, rest = _rest(bk, bk.qty, sd, kind, pr, lf, ow, od, tm)
        return bk2, rest

    book, rested = jax.lax.scan(
        rest_one,
        book,
        (batch.side, batch.kind, batch.price, batch.qty, batch.owner, batch.oid, batch.time, left),
    )
    cleared = Cleared(
        trades=trades,
        price2=jnp.where(traded, p2, 0),
        volume=vol,
        rest_oid=rested.oid,
        rest_qty=rested.qty,
        unaffordable=out[2 * C :] & batch.live,
        filled=q_filled,
    )
    return book, cleared
