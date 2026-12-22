"""The exchange's record of an episode, for the instruments (Phase 7g-ii): `cda_selfplay`'s `Record`.

Counters that change nothing: who traded with whom, what each seat did as the resting and the aggressing side, and the series the stylized facts
and the census read. They are kept in float32 in **price units** (the book's ticks times the tick size), as the research market keeps them. A
seat that sits out adds nothing (it takes no turn), as in the research market. `train/instruments.py` reads them on the host.

`research.instruments` switches the record on; it needs the three-head action (the turn the record follows).
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ..orderbook import orderbook as ob

_F = jnp.float32
_I = jnp.int32


class Record(NamedTuple):
    flow_q: jax.Array  # f32 [S, S]: contracts seat i bought from seat j (negative = sold)
    flow_n: jax.Array  # f32 [S, S]: notional seat i paid to seat j (negative = received)
    maker_q: jax.Array  # f32 [S]: contracts filled as the resting side
    spread_cap: (
        jax.Array
    )  # f32 [S]: sum over passive fills of (price - mid) x side of the aggressor x qty
    quoted_q: jax.Array  # f32 [S]: contracts posted as limit orders
    slip: jax.Array  # f32 [S]: taker cost, sum of (price - mid) x side bought, x qty
    two_sided: jax.Array  # f32 [S]: steps in which the seat posted both a bid and an ask
    align: (
        jax.Array
    )  # f32 [S, 5]: sums of x, y, xx, yy, xy (x = position, y = value - mid, at each step's end)
    inv: jax.Array  # f32 [S, 2]: sums of pos_t x change_{t+1} and pos_t^2
    deadline_pos: jax.Array  # i32 [L]: position at the deadline step
    mid_hist: jax.Array  # f32 [T]: reference price at each step's end
    imb_hist: jax.Array  # f32 [T]: touch imbalance (bid - ask) / (bid + ask) at each step's end
    trades_hist: jax.Array  # f32 [T]: fills in each step
    trades: jax.Array  # i32: fills in the episode so far


def empty(n_seats: int, n_agents: int, horizon: int) -> Record:
    S, L, T = n_seats, n_agents, horizon
    z = jnp.zeros((S,), _F)
    return Record(
        flow_q=jnp.zeros((S, S), _F),
        flow_n=jnp.zeros((S, S), _F),
        maker_q=z,
        spread_cap=z,
        quoted_q=z,
        slip=z,
        two_sided=z,
        align=jnp.zeros((S, 5), _F),
        inv=jnp.zeros((S, 2), _F),
        deadline_pos=jnp.zeros((L,), _I),
        mid_hist=jnp.zeros((T,), _F),
        imb_hist=jnp.zeros((T,), _F),
        trades_hist=jnp.zeros((T,), _F),
        trades=jnp.zeros((), _I),
    )


def after_order(rec: Record, seat, side, is_limit, posted, fills, mid_ticks, tick) -> Record:
    """One order's fills: `seat` sent a `side` order (`posted` contracts as a limit order if `is_limit`) that filled against `fills`.
    `mid_ticks` is the step's reference price in ticks. An order that did not trade still counts toward `quoted_q`."""
    q = fills.qty.astype(_F)
    px = fills.price.astype(_F) * _F(tick)
    midf = jnp.asarray(mid_ticks, _F) * _F(tick)
    sgn = jnp.where(side == ob.BID, _F(1), _F(-1))
    owner = fills.owner
    return rec._replace(
        flow_q=rec.flow_q.at[seat, owner].add(sgn * q).at[owner, seat].add(-sgn * q),
        flow_n=rec.flow_n.at[seat, owner].add(sgn * q * px).at[owner, seat].add(-sgn * q * px),
        maker_q=rec.maker_q.at[owner].add(q),
        spread_cap=rec.spread_cap.at[owner].add((px - midf) * sgn * q),
        quoted_q=rec.quoted_q.at[seat].add(jnp.where(is_limit, jnp.asarray(posted, _F), _F(0))),
        slip=rec.slip.at[seat].add(jnp.sum((px - midf) * sgn * q)),
        trades=rec.trades + jnp.sum(fills.qty > 0).astype(_I),
    )


def both_sides(rec: Record, seat, bid_qty, ask_qty) -> Record:
    """An agent's turn posted a bid and an ask (the two-sided share)."""
    both = ((bid_qty > 0) & (ask_qty > 0)).astype(_F)
    return rec._replace(two_sided=rec.two_sided.at[seat].add(both))


def touch_imbalance(book) -> jax.Array:
    """(bid size - ask size) / (bid size + ask size) at the best prices, 0 with both empty."""
    live = book.qty > 0
    bid_px, ask_px = ob.best(book)
    bid_sz = jnp.sum(jnp.where(live[ob.BID] & (book.price[ob.BID] == bid_px), book.qty[ob.BID], 0))
    ask_sz = jnp.sum(jnp.where(live[ob.ASK] & (book.price[ob.ASK] == ask_px), book.qty[ob.ASK], 0))
    return ((bid_sz - ask_sz) / jnp.maximum(bid_sz + ask_sz, 1)).astype(_F)


def end_of_step(
    rec: Record, trades0, active, pos0, pos1, mid_ticks, imb, value, traits, t, tick
) -> Record:
    """The counters taken once per step, after every seat's turn. `t` is the step count before this step, `value` the hidden value after it
    (price units), `mid_ticks` and `imb` the reference price and touch imbalance after it, `trades0` the fills before it."""
    on = active.astype(_F)
    mid = jnp.asarray(mid_ticks, _F) * _F(tick)
    xp = pos1.astype(_F)
    y = jnp.full(xp.shape, jnp.asarray(value, _F) - mid)
    align = rec.align + on[:, None] * jnp.stack([xp, y, xp * xp, y * y, xp * y], axis=1)
    p0 = pos0.astype(_F)
    dx = (pos1 - pos0).astype(_F)
    inv = rec.inv + on[:, None] * jnp.stack([p0 * dx, p0 * p0], axis=1)
    deadline_pos = rec.deadline_pos
    if traits is not None:
        L = deadline_pos.shape[0]
        hit = traits.has_target & (t + 1 == traits.deadline)
        deadline_pos = jnp.where(hit, pos1[:L].astype(_I), deadline_pos)
    idx = jnp.minimum(t, rec.mid_hist.shape[0] - 1)
    return rec._replace(
        align=align,
        inv=inv,
        deadline_pos=deadline_pos,
        mid_hist=rec.mid_hist.at[idx].set(mid),
        imb_hist=rec.imb_hist.at[idx].set(imb),
        trades_hist=rec.trades_hist.at[idx].set((rec.trades - trades0).astype(_F)),
    )
