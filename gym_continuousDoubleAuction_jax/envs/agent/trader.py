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
#: The part of a notional an account does not post, and the part it does (issue #512: all of it is
#: posted when the account is fully funded, its `margin_units` UNIT).
borrowed = money.borrowed


def posted(value, margin_units):
    return value - money.borrowed(value, margin_units)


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
    cb = accs.cost_basis[me]
    # what the short is worth to its holder is `2 x basis - cost`, less the borrowed part (#512)
    loss = jnp.maximum(0, cost - 2 * cb + borrowed(cb, accs.margin_units[me]))
    return jnp.where(applies & ~short_of_book, loss, 0)


def resting_cover_loss(book, accs, me, exclude_oid):
    """The loss `me`'s resting bids would realise if they filled and covered a short."""
    pos = accs.net_position[me]
    lots = -pos
    bids = _mine(book, ob.BID, me) & (book.oid[ob.BID] != exclude_oid)
    total = jnp.sum(jnp.where(bids, book.qty[ob.BID], 0), dtype=_L)
    worst = jnp.max(jnp.where(bids, book.price[ob.BID], 0)).astype(_L)
    cb = accs.cost_basis[me]
    loss = jnp.maximum(0, lots * worst * UNIT - 2 * cb + borrowed(cb, accs.margin_units[me]))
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
    value = posted(
        jnp.sum(covered * book.price[side][slots].astype(_L)) * UNIT, accs.margin_units[me]
    )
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


def within_position_limit(book, accs, me, side, size, exclude_oid):
    """Whether `me` stays inside its `position_limit` (issue #592) if this order and everything it
    already rests on the side fill, less the order `exclude_oid` it replaces. True with no limit."""
    limit = accs.position_limit[me]
    net = accs.net_position[me]
    held = jnp.where(side == ob.BID, net, -net)  # the position in the order's own direction
    after = held + resting_exposure(book, side, me, exclude_oid) + jnp.asarray(size, _L)
    return (limit == 0) | (after <= limit)


def within_order_limit(book, accs, me, otype, side, replaced_oid):
    """Whether the order leaves `me` with at most its `max_resting_orders` on the side. Only a limit
    order that replaces none can add one. It is refused at the limit even if it would trade in full.
    True with no limit."""
    limit = accs.max_resting_orders[me]
    adds_one = (otype == LIMIT) & (replaced_oid == 0)
    return (limit == 0) | ~adds_one | (jnp.sum(_mine(book, side, me)) < limit)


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
    A trader with a `position_limit` or `max_resting_orders` must also stay inside it; a cancel
    always may.
    """
    otype = jnp.asarray(otype, jnp.int32)
    size = jnp.asarray(size, _L)
    price2 = jnp.asarray(price2, _L)
    rep_oid, rep_price, rep_qty = replaced_order(
        book, me, otype, side, price2 // 2, slot, allow_multiple
    )
    mu = accs.margin_units[me]
    released = posted(rep_price * rep_qty * UNIT, mu)
    opening, _ = opening_size(book, accs, me, side, size, rep_oid)
    loss = loss_on_cover(book, accs, me, side, size, price2, market)
    swept, filled = sweep_cost(book, me, side, size, size - opening)
    est = jnp.where(last_price2 > 0, last_price2, 2).astype(_L) * HALF
    market_val = jnp.where(filled == 0, opening * est, swept)
    order_val = jnp.where(opening <= 0, 0, jnp.where(market, market_val, opening * price2 * HALF))
    # the margin on the opening part (all of it when fully funded), and the fee on its whole notional
    order_val = posted(order_val, mu) + (_plus_fee(order_val, max_fee_rate(accs, me)) - order_val)
    order_val += resting_maker_fees(book, accs, me, rep_oid) + loss
    order_val += jnp.where(opening > 0, resting_cover_loss(book, accs, me, rep_oid), 0)
    closing = closing_escrow(book, accs, me, rep_oid)
    pays = accs.cash[me] + released + closing >= order_val
    needs_nothing = (opening <= 0) & (loss == 0)
    fits = within_position_limit(book, accs, me, side, size, rep_oid)
    fits &= within_order_limit(book, accs, me, otype, side, rep_oid)
    return can_act(accs, me, liquidation_steps_left) & (
        (otype == CANCEL) | (fits & (needs_nothing | pays))
    )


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
    need = posted(need, accs.margin_units[me]) + (_plus_fee(need, max_fee_rate(accs, me)) - need)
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
    notional = jnp.sum(jnp.where(mask, book.price.astype(_L) * book.qty.astype(_L), 0)) * UNIT
    value = posted(notional, accs.margin_units[me])  # what the orders posted returns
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


# ---------------------------------------------------------------------------------------------
# Placing an order end to end (gym-CDA's `Trader.place_order`) and settling its trades
# ---------------------------------------------------------------------------------------------

from ..account import account as ja  # noqa: E402  (kept beside its first use)


def _process_fills(accs, fills, me, side):
    """Book the fills of an order `me` placed on `side`, in priority order: the resting party
    first, then `me`, as gym-CDA's `_process_trades` does. A fill against `me`'s own resting order
    only returns its reserve."""
    order = jnp.argsort(jnp.where(fills.qty > 0, fills.rank, _BIG), stable=True)
    opposite = 1 - side

    def body(accs, i):
        q = fills.qty[i].astype(_L)
        price2 = fills.price[i].astype(_L) * 2
        counter = fills.owner[i]

        def book(accs):
            accs = ja.book_trade(accs, counter, opposite, q, price2, 1, ja.MAKER)
            return ja.book_trade(accs, me, side, q, price2, 0, ja.TAKER)

        def own(accs):
            return ja.self_trade(accs, me, q * price2 * HALF)

        def fill(accs):
            return jax.lax.cond(counter == me, own, book, accs)

        return jax.lax.cond(q > 0, fill, lambda a: a, accs), None

    return jax.lax.scan(body, accs, order)[0]


def place_order(
    book,
    accs,
    me,
    otype,
    side,
    size,
    price,
    slot,
    allow_multiple,
    last_price2,
    rule=ob.FIFO,
    liquidation_steps_left=0,
):
    """`me` places an order: gym-CDA's `Trader.place_order`. Returns (book, accs, fills, resting).

    A modify with nothing to modify counts as unmatched; an order the cash check refuses counts as
    rejected and changes nothing else. Otherwise the trader's own crossing orders on the other side
    are cancelled, then the order is placed (a market order matches; a limit order matches, or
    replaces the order at its price, or rests; a modify replaces the order it is aimed at; a cancel
    removes it, or every order on the side for slot 0), its fills are booked for both parties, and
    what is left resting is escrowed. `price` is in ticks, `last_price2` the last print in
    half-ticks (0 if none).
    """
    otype, side, size, price, slot = (
        jnp.asarray(x, jnp.int32) for x in (otype, side, size, price, slot)
    )
    market = otype == MARKET
    price2 = price.astype(_L) * 2
    rep_oid, _, _ = replaced_order(book, me, otype, side, price, slot, allow_multiple)
    acts = can_act(accs, me, liquidation_steps_left)
    nothing_to_modify = (otype == MODIFY) & acts & (rep_oid == 0)
    approved = order_approved(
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
        liquidation_steps_left,
    )
    zero_fills, no_rest = ob._no_fills(book), ob.Resting(jnp.int32(0), jnp.int32(0))

    def refuse(_):
        bump = (jnp.arange(accs.cash.shape[0]) == me).astype(_L)
        refused = accs._replace(
            num_unmatched_step=accs.num_unmatched_step + bump * nothing_to_modify,
            num_rejected_step=accs.num_rejected_step + bump * (~nothing_to_modify),
        )
        return book, refused, zero_fills, no_rest

    def place(_):
        b, a, _n = prevent_self_match(book, accs, me, otype, side, price2, market)
        a = a._replace(
            order_step_placed=a.order_step_placed.at[me].set(
                jnp.where((otype == LIMIT) | market, 1, a.order_step_placed[me])
            )
        )

        def replace(args):
            b, a, idx = args
            a = ja.release(a, me, b.price[side, idx], b.qty[side, idx])
            b, fills, rest = ob.modify_order(b, side, b.oid[side, idx], price, size, rule)
            return b, a, fills, rest

        def fresh(args):
            b, a, _idx = args
            b, fills, rest = ob.process_order(b, side, otype, price, size, me, rule)
            return b, a, fills, rest

        def unmatched(a):
            return a._replace(num_unmatched_step=a.num_unmatched_step.at[me].add(1))

        def limit(args):
            b, a = args
            idx, _oid, found = get_order_id(b, me, side, LIMIT, price, slot, allow_multiple)
            return jax.lax.cond(found, replace, fresh, (b, a, idx))

        def market_(args):
            b, a = args
            return fresh((b, a, 0))

        def modify(args):
            b, a = args
            idx, _oid, found = get_order_id(b, me, side, MODIFY, price, slot, allow_multiple)

            def miss(args):
                b, a, _idx = args
                return b, unmatched(a), zero_fills, no_rest

            return jax.lax.cond(found, replace, miss, (b, a, idx))

        def cancel(args):
            b, a = args
            idx, _oid, found = get_order_id(b, me, side, CANCEL, price, slot, allow_multiple)
            mine = _mine(b, side, me)
            sides = jnp.arange(2)[:, None] == side
            all_own = sides & mine[None, :]
            one = sides & (jnp.arange(b.qty.shape[1])[None, :] == idx) & found
            mask = jnp.where(slot == 0, all_own, one)
            b2, a2, n = _cancel_own(b, a, me, mask)
            a2 = jax.lax.cond(n == 0, unmatched, lambda x: x, a2)
            return b2, a2, zero_fills, no_rest

        b, a, fills, rest = jax.lax.switch(otype, [limit, market_, modify, cancel], (b, a))
        a = _process_fills(a, fills, me, side)
        a = jax.lax.cond(rest.oid > 0, lambda x: ja.escrow(x, me, price, rest.qty), lambda x: x, a)
        # A remainder that found its side full was dropped by the book (issue #521). It is a
        # rejection the agent sees, not a placed order: nothing rests and nothing is escrowed, and
        # the order counts as placed only if part of it traded.
        dropped = b.overflow > book.overflow
        traded = jnp.sum(fills.qty) > 0
        a = a._replace(
            num_rejected_step=a.num_rejected_step.at[me].add(dropped.astype(_L)),
            order_step_placed=a.order_step_placed.at[me].set(
                jnp.where(dropped & ~traded, accs.order_step_placed[me], a.order_step_placed[me])
            ),
        )
        return b, a, fills, rest

    return jax.lax.cond(nothing_to_modify | ~approved, refuse, place, None)


def place_order_batched(
    book,
    accs,
    batch,
    me,
    otype,
    side,
    size,
    price,
    slot,
    allow_multiple,
    last_price2,
    liquidation_steps_left=0,
):
    """`place_order` while a batch is open. Returns (book, accs, batch).

    The same checks and the same self-match prevention; then a market or limit order is queued
    (a limit that replaces a resting order releases its reserve and re-enters the queue, or is
    changed in place if it keeps its price and does not raise its size), and a cancel acts on the
    book at once. Nothing trades until `clear_batch`, so there are no fills to book here.
    """
    otype, side, size, price, slot = (
        jnp.asarray(x, jnp.int32) for x in (otype, side, size, price, slot)
    )
    market = otype == MARKET
    price2 = price.astype(_L) * 2
    rep_oid, _, _ = replaced_order(book, me, otype, side, price, slot, allow_multiple)
    acts = can_act(accs, me, liquidation_steps_left)
    nothing_to_modify = (otype == MODIFY) & acts & (rep_oid == 0)
    approved = order_approved(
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
        liquidation_steps_left,
    )

    def refuse(_):
        bump = (jnp.arange(accs.cash.shape[0]) == me).astype(_L)
        refused = accs._replace(
            num_unmatched_step=accs.num_unmatched_step + bump * nothing_to_modify,
            num_rejected_step=accs.num_rejected_step + bump * (~nothing_to_modify),
        )
        return book, refused, batch

    def place(_):
        b, a, _n = prevent_self_match(book, accs, me, otype, side, price2, market)
        a = a._replace(
            order_step_placed=a.order_step_placed.at[me].set(
                jnp.where((otype == LIMIT) | market, 1, a.order_step_placed[me])
            )
        )

        def replace(args):
            b, a, q, idx = args
            a = ja.release(a, me, b.price[side, idx], b.qty[side, idx])
            oid = b.oid[side, idx]
            in_place = (price == b.price[side, idx]) & (size <= b.qty[side, idx])
            b, q = ob.queue_modify(b, q, side, oid, price, size)
            a = jax.lax.cond(in_place, lambda x: ja.escrow(x, me, price, size), lambda x: x, a)
            return b, a, q

        def fresh(args):
            b, a, q, _idx = args
            b, q = ob.queue_order(b, q, side, otype, price, size, me)
            return b, a, q

        def unmatched(a):
            return a._replace(num_unmatched_step=a.num_unmatched_step.at[me].add(1))

        def limit(args):
            b, a, q = args
            idx, _oid, found = get_order_id(b, me, side, LIMIT, price, slot, allow_multiple)
            return jax.lax.cond(found, replace, fresh, (b, a, q, idx))

        def market_(args):
            b, a, q = args
            return fresh((b, a, q, 0))

        def modify(args):
            b, a, q = args
            idx, _oid, found = get_order_id(b, me, side, MODIFY, price, slot, allow_multiple)

            def miss(args):
                b, a, q, _idx = args
                return b, unmatched(a), q

            return jax.lax.cond(found, replace, miss, (b, a, q, idx))

        def cancel(args):
            b, a, q = args
            idx, _oid, found = get_order_id(b, me, side, CANCEL, price, slot, allow_multiple)
            mine = _mine(b, side, me)
            sides = jnp.arange(2)[:, None] == side
            one = sides & (jnp.arange(b.qty.shape[1])[None, :] == idx) & found
            mask = jnp.where(slot == 0, sides & mine[None, :], one)
            b2, a2, n = _cancel_own(b, a, me, mask)
            return b2, jax.lax.cond(n == 0, unmatched, lambda x: x, a2), q

        return jax.lax.switch(otype, [limit, market_, modify, cancel], (b, a, batch))

    return jax.lax.cond(nothing_to_modify | ~approved, refuse, place, None)


def settle_batch(accs, batch, cleared):
    """Book what `clear_batch` did, trader by trader in queue order (gym-CDA's
    `settle_batch` over the results): each queued order's trades as the init party at the taker
    fee; a resting counter party that was filled away from its limit has the difference rebased
    between its cash and its hold, then is booked as the passive party at the maker fee; a counter
    party that arrived in the same batch is booked as if it had initiated, at the maker fee; then
    what is left of the queued order is escrowed. Orders turned away for want of cash count as
    rejected. At most one queued order per trader, as the exchange allows.
    """
    t = cleared.trades
    T, Q = t.qty.shape[0], batch.live.shape[0]
    accs = accs._replace(
        num_rejected_step=accs.num_rejected_step.at[batch.owner].add(
            (cleared.unaffordable & batch.live).astype(_L)
        )
    )
    valid = (t.qty > 0) & (t.recv >= 0)
    ev_q = jnp.concatenate([jnp.where(valid, t.recv, _BIG), jnp.arange(Q, dtype=jnp.int32)])
    ev_kind = jnp.concatenate([jnp.zeros(T, jnp.int32), jnp.ones(Q, jnp.int32)])
    ev_i = jnp.concatenate([jnp.arange(T, dtype=jnp.int32), jnp.arange(Q, dtype=jnp.int32)])
    order = jnp.lexsort((ev_i, ev_kind, ev_q))

    def trade_event(accs, i):
        buy_init = t.init_is_buy[i]
        init_owner = jnp.where(buy_init, t.buy_owner[i], t.sell_owner[i])
        counter_owner = jnp.where(buy_init, t.sell_owner[i], t.buy_owner[i])
        counter_resting = jnp.where(buy_init, t.sell_resting[i], t.buy_resting[i])
        limit2 = jnp.where(buy_init, t.sell_limit2[i], t.buy_limit2[i]).astype(_L)
        init_side = jnp.where(buy_init, ob.BID, ob.ASK)
        q, price2 = t.qty[i].astype(_L), t.price2[i].astype(_L)
        accs = ja.book_trade(accs, init_owner, init_side, q, price2, 0, ja.TAKER)
        rebase = jnp.where(counter_resting & (limit2 > 0), (price2 - limit2) * q * HALF, 0)
        rebase = posted(rebase, accs.margin_units[counter_owner])
        accs = accs._replace(
            cash_on_hold=accs.cash_on_hold.at[counter_owner].add(rebase),
            cash=accs.cash.at[counter_owner].add(-rebase),
        )
        return ja.book_trade(
            accs, counter_owner, 1 - init_side, q, price2, counter_resting.astype(_L), ja.MAKER
        )

    def escrow_event(accs, q):
        return jax.lax.cond(
            cleared.rest_oid[q] > 0,
            lambda a: ja.escrow(a, batch.owner[q], batch.price[q], cleared.rest_qty[q]),
            lambda a: a,
            accs,
        )

    def body(accs, e):
        kind, i = ev_kind[e], ev_i[e]
        is_trade = (kind == 0) & valid[jnp.minimum(i, T - 1)]
        accs = jax.lax.cond(
            is_trade, lambda a: trade_event(a, jnp.minimum(i, T - 1)), lambda a: a, accs
        )
        accs = jax.lax.cond(
            kind == 1, lambda a: escrow_event(a, jnp.minimum(i, Q - 1)), lambda a: a, accs
        )
        return accs, None

    return jax.lax.scan(body, accs, order)[0]
