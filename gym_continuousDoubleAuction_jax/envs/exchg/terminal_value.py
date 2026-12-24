"""What a trader's open position is worth against the book: the counterpart of gym-CDA's
`envs/exchg/terminal_value.py`.

`terminal_navs` is each trader's NAV with its position valued as if closed against the book,
without trading: a long sells into the bids and a short buys from the asks, best price first,
skipping the trader's own orders, paying the taker fee. Contracts the book cannot take are valued
at the deepest price reached (the account's own mark when that side is empty), moved `haircut`
against the holder. `sharing` says how holders on one side share the book: "pro_rata" splits each
resting order between the holders still closing in proportion to what each has left,
"independent" gives each holder the whole book. `settlement_nav` pays the position at a
settlement value instead.

The share a holder takes of an order is a fraction of a contract, so the walk is float64 (gym-CDA
uses 28-digit `Decimal`); the result is rounded once, to money units. The difference
is entry 36 of the register.
"""

import jax
import jax.numpy as jnp

from ..account import money
from ..orderbook import orderbook as ob

SHARINGS = ("pro_rata", "independent")
_F = jnp.float64
_L = jnp.int64
UNIT = money.UNIT


def _marked(accs):
    """The value the account marked each position at, from its own fields: a long's `position_val`
    is |q| x mark, a short's is 2 x `cost_basis` - |q| x mark, each less the borrowed part of the
    basis on margin (issue #512), which is added back here."""
    pv = accs.position_val + money.borrowed(accs.cost_basis, accs.margin_units)
    return jnp.where(accs.net_position > 0, pv, 2 * accs.cost_basis - pv)


def _close(book, sizes, long):
    """Walk one side of the book for `sizes` (contracts to close, per trader), sharing it.

    Returns each holder's notional (in ticks), what the book could not take, and the deepest price
    it reached (-1 where it reached none).
    """
    side = jnp.where(long, ob.BID, ob.ASK)
    price = book.price[side]
    qty = book.qty[side]
    owner = book.owner[side]
    live = qty > 0
    # best price first (highest bid, lowest ask), then oldest
    key = jnp.where(live, jnp.where(long, -price, price), jnp.int32(2**30))
    order = jnp.lexsort((book.time[side], key))
    n = sizes.shape[0]
    ids = jnp.arange(n)

    def body(carry, j):
        left, notional, deepest = carry
        p = price[j].astype(_F)
        q = qty[j].astype(_F)
        takers = jnp.where((left > 0) & (ids != owner[j]), left, 0.0)
        wanted = takers.sum()
        take = jnp.where(q >= wanted, takers, q * takers / jnp.where(wanted > 0, wanted, 1.0))
        take = jnp.where((wanted > 0) & live[j], take, 0.0)
        return (left - take, notional + take * p, jnp.where(take > 0, p, deepest)), None

    init = (sizes.astype(_F), jnp.zeros(n, _F), jnp.full(n, -1.0, _F))
    (left, notional, deepest), _ = jax.lax.scan(body, init, order)
    return notional, left, deepest


def terminal_navs(book, accs, haircut, taker_fee_bps, sharing):
    """Each trader's NAV (money units, int64) with its position valued against `book`."""
    if sharing not in SHARINGS:
        raise ValueError(f"liquidation_sharing must be one of {SHARINGS}; got {sharing!r}.")
    q = accs.net_position
    size = jnp.abs(q)
    marked = _marked(accs).astype(_F)
    rate = jnp.asarray(taker_fee_bps, _F) / 10_000
    n = q.shape[0]
    if sharing == "pro_rata":
        out = []
        for long in (True, False):
            sizes = jnp.where((q > 0) == long, size, 0)
            out.append(_close(book, sizes, jnp.asarray(long)))
        is_long = q > 0
        notional = jnp.where(is_long, out[0][0], out[1][0])
        left = jnp.where(is_long, out[0][1], out[1][1])
        deepest = jnp.where(is_long, out[0][2], out[1][2])
    else:

        def alone(i):
            sizes = jnp.zeros(n, _L).at[i].set(size[i])
            nt, lf, dp = _close(book, sizes, q[i] > 0)
            return nt[i], lf[i], dp[i]

        notional, left, deepest = jax.vmap(alone)(jnp.arange(n))
    notional = notional * UNIT
    long = q > 0
    ref = jnp.where(deepest >= 0, deepest * UNIT, marked / jnp.where(size > 0, size, 1).astype(_F))
    moved = jnp.where(long, 1 - haircut, 1 + haircut)
    value = notional + jnp.where(left > 0, left * ref * moved, 0.0)
    fee = value * rate
    nav = accs.nav.astype(_F)
    closed = jnp.where(long, nav - marked + value - fee, nav + marked - value - fee)
    return jnp.where(q == 0, accs.nav, jnp.rint(closed).astype(_L))


def settlement_nav(accs, value):
    """Each trader's NAV with its position paid at `value` (ticks) instead of at the mark."""
    q = accs.net_position
    marked = _marked(accs)
    paid = jnp.rint(jnp.abs(q).astype(_F) * jnp.asarray(value, _F) * UNIT).astype(_L)
    closed = jnp.where(q > 0, accs.nav - marked + paid, accs.nav + marked - paid)
    return jnp.where(q == 0, accs.nav, closed)
