"""The trades of a step: what gym-CDA's `LOB.tape` holds, as fixed arrays.

gym-CDA's book keeps a tape of every trade, and three things read it: the mark and the last price
(its final entry), the observation's trade flow and prints (the entries since the last frame), and
the cash check (the last print). The JAX book keeps none (register entry 12), so the exchange
carries a `Tape`: the last print in half-ticks, and the trades since the last frame in order, with
their price in ticks, size, and whether the buyer initiated.

The functions that trade (the exogenous quotes, the liquidation's close-outs, the step's orders)
take either a plain last print (an `int`) or a `Tape`, and give back the same kind; `update` is the
one place a fill is written.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

_I = jnp.int32
_F = jnp.float64
CAPACITY = 512  # trades held between two frames; more are counted in `dropped`


class Tape(NamedTuple):
    last2: jax.Array  # int32: the last print, in half-ticks (0 for none)
    price: jax.Array  # float64 [T]: ticks
    qty: jax.Array  # float64 [T]; 0 = unused
    buy: jax.Array  # bool [T]: the buyer was the initiator
    n: jax.Array  # int32: how many are held
    dropped: jax.Array  # int32: trades that did not fit


def empty(last2=0, capacity=CAPACITY) -> Tape:
    return Tape(
        jnp.asarray(last2, _I),
        jnp.zeros(capacity, _F),
        jnp.zeros(capacity, _F),
        jnp.zeros(capacity, bool),
        _I(0),
        _I(0),
    )


def coerce(x):
    """A `Tape` stays one; anything else becomes an int32 last print."""
    return x if isinstance(x, Tape) else jnp.asarray(x, _I)


def last(x):
    """The last print, in half-ticks, of a `Tape` or a plain last print."""
    return x.last2 if isinstance(x, Tape) else x


def _append(t: Tape, price, qty, buy, valid) -> Tape:
    """Append the entries of `price`, `qty`, `buy` where `valid`, in array order."""
    cap = t.price.shape[0]
    pos = (t.n + jnp.cumsum(valid.astype(_I)) - 1).astype(_I)
    where = jnp.where(valid & (pos < cap), pos, cap)  # out of range: dropped by the scatter
    fits = jnp.sum((valid & (pos < cap)).astype(_I)).astype(_I)
    return t._replace(
        price=t.price.at[where].set(price.astype(_F), mode="drop"),
        qty=t.qty.at[where].set(qty.astype(_F), mode="drop"),
        buy=t.buy.at[where].set(buy, mode="drop"),
        n=t.n + fits,
        dropped=(t.dropped + jnp.sum(valid.astype(_I)) - fits).astype(_I),
    )


def update(x, fills, init_is_buy):
    """Record the fills of one order (an `Orderbook.Fills`, in priority order) as trades whose
    initiator is the buyer if `init_is_buy`. The last print becomes the last fill's price."""
    printed = fills.qty > 0
    order = jnp.argsort(jnp.where(printed, fills.rank, 2**30), stable=True)
    q = fills.qty[order]
    p = fills.price[order]
    live = q > 0
    k = jnp.sum(live.astype(_I))
    last2 = jnp.where(k > 0, p[jnp.maximum(k - 1, 0)] * 2, last(x))
    if not isinstance(x, Tape):
        return last2.astype(_I)
    t = _append(x, p, q, jnp.broadcast_to(jnp.asarray(init_is_buy), q.shape), live)
    return t._replace(last2=last2.astype(_I))


def update_cleared(x, cleared):
    """Record a batch clearing's trades (every one at the clearing price) in the order the
    clearing made them; the last print is the clearing price when anything traded."""
    tr = cleared.trades
    live = tr.qty > 0
    printed = jnp.any(live)
    last2 = jnp.where(printed, cleared.price2, last(x)).astype(_I)
    if not isinstance(x, Tape):
        return last2
    t = _append(x, tr.price2.astype(_F) / 2, tr.qty, tr.init_is_buy, live)
    return t._replace(last2=last2)


def consume(t: Tape) -> Tape:
    """The frame has read the trades: the next one starts from none (gym-CDA's tape cursor)."""
    return t._replace(n=_I(0), qty=jnp.zeros_like(t.qty))
