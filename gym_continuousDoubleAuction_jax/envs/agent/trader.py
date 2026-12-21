"""What a trader may do: order approval, self-match prevention, and the cash checks.

The counterpart of gym-CDA's `envs/agent/trader.py`, the part that reads the book and the
account and decides. The functions are pure: each takes the `Book` and the `Accounts`, the index
`me` of the trader, and returns a decision or the changed arrays. Money is `int64` units
(`envs/account/money.py`); a price is `price2`, twice the tick count, so that a batch's midpoint
price is exact. An order id of 0 means none.

In 2b-i, which is this file: the own-order ranking, which order a limit, modify or cancel
replaces, the exposure, opening-size, sweep-cost, cover-loss, maker-fee and closing-escrow terms
of the cash check, `order_approved`, `can_pay_at_clearing` (the batch auction's affordability
rule), `prevent_self_match` and `cancel_all_orders`. Placing an order end to end, and settling a
batch, are 2b-ii.
"""

import jax
import jax.numpy as jnp

from ..account import money
from ..orderbook import orderbook as ob

_L = jnp.int64
UNIT = money.UNIT
HALF = money.UNIT // 2
#: Order types. LIMIT and MARKET are the book's; a trader may also modify or cancel.
LIMIT, MARKET, MODIFY, CANCEL = 0, 1, 2, 3
_BIG = jnp.int32(2**30)


def _mine(book, side, me):
    return (book.owner[side] == me) & (book.qty[side] > 0)


def own_from_touch(book, side, me):
    """(slots, valid): `me`'s orders on `side`, best price first and oldest first, then padding."""
    slots, count = ob.own_priority(book, side, me)
    return slots, jnp.arange(slots.shape[0]) < count


def get_order_id(book, me, side, otype, price, slot, allow_multiple):
    """The resting order a limit, modify or cancel by `me` is aimed at: (slot index, oid, found).

    gym-CDA's `_get_order_ID`. A modify or cancel with `slot` k > 0 is the k-th own order from the
    touch (clamped to the deepest); cancel with slot 0 is the one nearest the touch; modify with
    slot 0 is the oldest. A limit order replaces the order at its price, unless the trader allows
    several orders at one price.
    """
    side, otype, slot = (jnp.asarray(x, jnp.int32) for x in (side, otype, slot))
    mine = _mine(book, side, me)
    count = mine.sum()
    ranked, _ = own_from_touch(book, side, me)
    pick_k = ranked[jnp.clip(jnp.minimum(slot, count) - 1, 0, ranked.shape[0] - 1)]
    pick_touch = ranked[0]
    oldest = jnp.argmin(jnp.where(mine, book.time[side], _BIG))
    at_price = mine & (book.price[side] == price)
    pick_price = jnp.argmax(at_price)
    is_mc = (otype == MODIFY) | (otype == CANCEL)
    idx = jnp.where(
        is_mc,
        jnp.where(slot > 0, pick_k, jnp.where(otype == CANCEL, pick_touch, oldest)),
        pick_price,
    )
    found = (count > 0) & jnp.where(
        is_mc, True, ~jnp.asarray(allow_multiple, bool) & at_price.any()
    )
    return idx, jnp.where(found, book.oid[side, idx], 0), found


def replaced_order(book, me, otype, side, price, slot, allow_multiple):
    """(oid, price, qty) of the order a limit, modify or cancel replaces; oid 0 when none."""
    types_ok = (otype == LIMIT) | (otype == MODIFY) | (otype == CANCEL)
    idx, oid, found = get_order_id(book, me, side, otype, price, slot, allow_multiple)
    found = found & types_ok
    return (
        jnp.where(found, oid, 0),
        jnp.where(found, book.price[side, idx], 0).astype(_L),
        jnp.where(found, book.qty[side, idx], 0).astype(_L),
    )


def resting_exposure(book, side, me, exclude_oid):
    """Contracts `me` has resting on `side`, less the order `exclude_oid`."""
    mine = _mine(book, side, me) & (book.oid[side] != exclude_oid)
    return jnp.sum(jnp.where(mine, book.qty[side], 0), dtype=_L)


def opening_size(book, accs, me, side, size, exclude_oid):
    """(opening, closable): how much of an order opens a position and how much closes one."""
    net = accs.net_position[me]
    adds = ((side == ob.BID) & (net >= 0)) | ((side == ob.ASK) & (net <= 0))
    resting = resting_exposure(book, side, me, exclude_oid)
    closable = jnp.maximum(0, jnp.abs(net) - resting)
    size = jnp.asarray(size, _L)
    return (
        jnp.where(adds, size, jnp.maximum(0, size - closable)),
        jnp.where(adds, 0, closable),
    )


def sweep_cost(book, me, side, size, skip):
    """(cost, filled): what sweeping `size` contracts off the opposite side costs, not counting
    the first `skip` contracts swept, leaving out `me`'s own orders. Units; gym-CDA's `_sweep_cost`."""
    opp = 1 - side
    price, qty = book.price[opp], book.qty[opp]
    eligible = (qty > 0) & (book.owner[opp] != me)
    key = jnp.where(eligible, jnp.where(side == ob.BID, price, -price), _BIG)
    order = jnp.lexsort((book.time[opp], key))
    q = jnp.where(eligible[order], qty[order], 0).astype(_L)
    ahead = jnp.cumsum(q) - q
    take = jnp.clip(jnp.asarray(size, _L) - ahead, 0, q)
    beyond = jnp.clip(ahead + take - skip, 0, take)
    cost = jnp.sum(beyond * price[order].astype(_L)) * UNIT
    return cost, jnp.sum(take)


def loss_on_cover(book, accs, me, side, size, price2, market):
    """The loss a buy that covers the whole short position realises, which cash must absorb."""
    pos = accs.net_position[me]
    applies = (side == ob.BID) & (pos < 0) & (jnp.asarray(size) >= -pos)
    lots = -pos
    swept, filled = sweep_cost(book, me, ob.BID, lots, 0)
    cost = jnp.where(market, swept, lots * price2 * HALF)
    short_of_book = market & (filled < lots)
    loss = jnp.maximum(0, cost - 2 * accs.cost_basis[me])
    return jnp.where(applies & ~short_of_book, loss, 0)


def resting_cover_loss(book, accs, me, exclude_oid):
    """The loss `me`'s resting bids would realise if they filled and covered a short."""
    pos = accs.net_position[me]
    lots = -pos
    bids = _mine(book, ob.BID, me) & (book.oid[ob.BID] != exclude_oid)
    total = jnp.sum(jnp.where(bids, book.qty[ob.BID], 0), dtype=_L)
    worst = jnp.max(jnp.where(bids, book.price[ob.BID], 0)).astype(_L)
    loss = jnp.maximum(0, lots * worst * UNIT - 2 * accs.cost_basis[me])
    return jnp.where((pos < 0) & (total >= lots), loss, 0)


def resting_maker_fees(book, accs, me, exclude_oid):
    """The maker fee `me`'s resting orders will owe if they all fill (a rebate owes nothing)."""
    rate = jnp.maximum(accs.maker_rate[me], 0)
    owed = jnp.asarray(0, _L)
    for side in (ob.BID, ob.ASK):
        mine = _mine(book, side, me) & (book.oid[side] != exclude_oid)
        owed += jnp.sum(jnp.where(mine, book.price[side].astype(_L) * book.qty[side].astype(_L), 0))
    return owed * rate


def closing_escrow(book, accs, me, exclude_oid):
    """What `me`'s resting orders that would close the position have reserved, up to its size."""
    pos = accs.net_position[me]
    side = jnp.where(pos > 0, ob.ASK, ob.BID)
    slots, valid = own_from_touch(book, side, me)
    keep = valid & (book.oid[side][slots] != exclude_oid)
    q = jnp.where(keep, book.qty[side][slots], 0).astype(_L)
    ahead = jnp.cumsum(q) - q
    covered = jnp.clip(jnp.abs(pos) - ahead, 0, q)
    value = jnp.sum(covered * book.price[side][slots].astype(_L)) * UNIT
    return jnp.where(pos == 0, 0, value)


def max_fee_rate(accs, me):
    """The largest fee rate, in rate units; 0 if neither is positive."""
    return jnp.maximum(jnp.maximum(accs.maker_rate[me], accs.taker_rate[me]), 0)


def _plus_fee(x, rate):
    """`x` plus `x x rate / UNIT`, the fee rounded up, so the check never under-reserves by a unit."""
    whole, rem = x // UNIT, x % UNIT
    return x + whole * rate + (rem * rate + UNIT - 1) // UNIT


def can_act(accs, me, liquidation_steps_left=0):
    """A trader can act while its NAV is positive and no liquidation is under way."""
    return (accs.nav[me] > 0) & (liquidation_steps_left == 0)


def order_approved(
    book,
    accs,
    me,
    otype,
    side,
    size,
    price2,
    market,
    slot,
    allow_multiple,
    last_price2,
    liquidation_steps_left=0,
):
    """Whether `me` may place the order: gym-CDA's `Trader._order_approved`, the cash check.

    `last_price2` is the last tape print in half-ticks (0 for an empty tape, which gym-CDA
    estimates at one tick). The check reserves the notional of the part that opens a position, the
    fee at the larger rate, the fees on resting orders, the loss a cover would realise, and the
    loss resting bids would, against cash plus what a replaced order and the closing orders hold.
    """
    otype = jnp.asarray(otype, jnp.int32)
    size = jnp.asarray(size, _L)
    price2 = jnp.asarray(price2, _L)
    rep_oid, rep_price, rep_qty = replaced_order(
        book, me, otype, side, price2 // 2, slot, allow_multiple
    )
    released = rep_price * rep_qty * UNIT
    opening, _ = opening_size(book, accs, me, side, size, rep_oid)
    loss = loss_on_cover(book, accs, me, side, size, price2, market)
    swept, filled = sweep_cost(book, me, side, size, size - opening)
    est = jnp.where(last_price2 > 0, last_price2, 2).astype(_L) * HALF
    market_val = jnp.where(filled == 0, opening * est, swept)
    order_val = jnp.where(opening <= 0, 0, jnp.where(market, market_val, opening * price2 * HALF))
    order_val = _plus_fee(order_val, max_fee_rate(accs, me))
    order_val += resting_maker_fees(book, accs, me, rep_oid) + loss
    order_val += jnp.where(opening > 0, resting_cover_loss(book, accs, me, rep_oid), 0)
    closing = closing_escrow(book, accs, me, rep_oid)
    pays = accs.cash[me] + released + closing >= order_val
    needs_nothing = (opening <= 0) & (loss == 0)
    return can_act(accs, me, liquidation_steps_left) & ((otype == CANCEL) | needs_nothing | pays)


def can_pay_at_clearing(book, accs, me, side, size, price2, limit2, resting_oid, resting):
    """Whether `me` can pay for a batch fill of `size` at `price2`: gym-CDA's
    `can_pay_at_clearing`, the batch auction's affordability rule. `resting` says the order is on
    the book (then `limit2` is its limit and `resting_oid` its id); a resting bid never pays more
    than its limit, so it always can."""
    size = jnp.asarray(size, _L)
    price2 = jnp.asarray(price2, _L)
    exclude = jnp.where(resting, resting_oid, 0)
    opening, _ = opening_size(book, accs, me, side, size, exclude)
    loss = jnp.where(
        resting, 0, loss_on_cover(book, accs, me, side, size, price2, jnp.asarray(False))
    )
    over = jnp.maximum(price2 - jnp.asarray(limit2, _L), 0)
    need = opening * jnp.where(resting, over, price2) * HALF
    need = _plus_fee(need, max_fee_rate(accs, me))
    need += loss + resting_maker_fees(book, accs, me, 0)
    need += jnp.where(opening > 0, resting_cover_loss(book, accs, me, exclude), 0)
    funds = accs.cash[me] + closing_escrow(book, accs, me, exclude)
    free = (resting & (side == ob.BID)) | ((opening <= 0) & (loss == 0))
    return free | (funds >= need)


def make_affordable(book, accs):
    """The affordability callback `orderbook.clear_batch` asks, over the book and accounts."""

    def affordable(owner, side, qty, price2, limit2, oid, resting):
        return jax.vmap(
            lambda o, s, q, lim, i, r: can_pay_at_clearing(book, accs, o, s, q, price2, lim, i, r)
        )(owner, side, qty, limit2, oid, resting)

    return affordable


def _cancel_own(book, accs, me, mask):
    """Cancel the orders in `mask` (a bool [2, C] over the book), one clock tick each, returning
    their reserve to cash."""
    n = mask.sum().astype(jnp.int32)
    value = jnp.sum(jnp.where(mask, book.price.astype(_L) * book.qty.astype(_L), 0)) * UNIT
    book = book._replace(qty=jnp.where(mask, 0, book.qty), clock=book.clock + n)
    accs = accs._replace(
        cash=accs.cash.at[me].add(value), cash_on_hold=accs.cash_on_hold.at[me].add(-value)
    )
    return book, accs, n


def prevent_self_match(book, accs, me, otype, side, price2, market):
    """Cancel `me`'s own orders on the other side that the new order would cross (gym-CDA's
    `_prevent_self_match`). Returns (book, accs, how many)."""
    contra = 1 - side
    px = book.price[contra].astype(_L) * 2
    limit = jnp.asarray(price2, _L)
    crosses = market | jnp.where(side == ob.BID, px <= limit, px >= limit)
    applies = (otype == LIMIT) | (otype == MARKET) | (otype == MODIFY)
    mask = jnp.zeros(book.qty.shape, bool).at[contra].set(_mine(book, contra, me) & crosses)
    return _cancel_own(book, accs, me, mask & applies)


def cancel_all_orders(book, accs, me):
    """Cancel every resting order of `me` (gym-CDA's `cancel_all_orders`)."""
    mask = _mine(book, ob.BID, me)[None, :] & jnp.array([[True], [False]])
    mask = mask | (_mine(book, ob.ASK, me)[None, :] & jnp.array([[False], [True]]))
    return _cancel_own(book, accs, me, mask)
