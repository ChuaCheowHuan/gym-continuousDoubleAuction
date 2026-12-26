"""Maintenance margin and liquidation: the counterpart of gym-CDA's
`envs/exchg/liquidation_helper.py` (`LiquidationEngine`).

A trader whose equity falls to `maintenance_margin` of its position's value at the mark is closed
out at the end of the step: its resting orders are cancelled (the margin call), an
immediate-or-cancel order for the position goes to the book inside its bankruptcy price, and what
the book could not take is transferred at the mark to the traders holding the opposite position,
pro rata to their size (auto-deleveraging). `gradual_adl` spreads the book stage over up to
`liquidation_horizon` steps with the account frozen; `off` only pulls the orders of bankrupt
traders. Each liquidation can move the mark and put another trader in breach, so the engine
repeats until nothing is due.

State the engine adds to the accounts, carried by the caller in `Liq` (gym-CDA keeps it on the
account): the steps a gradual liquidation has left, and the per-step counters. The book, the
accounts and the last print (half-ticks, 0 for none, the tape's last price) are passed in and
returned. A liquidation's per-event record (gym-CDA's returned list and its log line) is not kept:
the counters carry the same facts (register entry 38).
"""

from typing import Any, NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader
from ..account import account as ja
from ..account import calculate, money
from ..agent import trader as jt
from ..orderbook import orderbook as ob
from . import tape as tp

_L = jnp.int64
_I = jnp.int32
UNIT = money.UNIT
HALF = ja.HALF
MODES = ("market_adl", "gradual_adl", "off")
MARK_SOURCES = ("mid", "last")


class LiqConfig(NamedTuple):
    mode: str
    margin_units: int  # maintenance_margin x 10^8, exact
    horizon: int
    mark_source: str


def from_config(**override) -> LiqConfig:
    """The settings from `config/`, validated as gym-CDA's `LiquidationEngine` validates them."""
    get = lambda k: override.get(k, config_loader.env_default(k))  # noqa: E731
    mode, margin, horizon = (
        get("liquidation"),
        get("maintenance_margin"),
        get("liquidation_horizon"),
    )
    source = get("mark_price_source")
    if mode not in MODES:
        raise ValueError(f"liquidation must be one of {MODES}; got {mode!r}.")
    if source not in MARK_SOURCES:
        raise ValueError(f"mark_price_source must be one of {MARK_SOURCES}; got {source!r}.")
    if isinstance(margin, bool) or not 0 < float(margin) < 1:
        raise ValueError(f"maintenance_margin must be in (0, 1); got {margin!r}.")
    if isinstance(horizon, bool) or int(horizon) != horizon or horizon < 1:
        raise ValueError(
            f"liquidation_horizon must be a whole number of steps >= 1; got {horizon!r}."
        )
    return LiqConfig(mode, money.to_units(str(margin)), int(horizon), source)


class Liq(NamedTuple):
    steps_left: jax.Array  # int64 [n]: a gradual liquidation's steps left (0: none under way)
    num_liquidations_step: jax.Array
    liquidated_book_qty_step: jax.Array
    liquidated_adl_qty_step: jax.Array
    adl_qty_step: jax.Array  # received: contracts transferred to this trader as a counter party


def reset(n) -> Liq:
    z = jnp.zeros(n, _L)
    return Liq(z, z, z, z, z)


def clear_step_counters(liq: Liq) -> Liq:
    z = jnp.zeros_like(liq.steps_left)
    return liq._replace(
        num_liquidations_step=z,
        liquidated_book_qty_step=z,
        liquidated_adl_qty_step=z,
        adl_qty_step=z,
    )


class Result(NamedTuple):
    book: ob.Book
    accs: ja.Accounts
    liq: Liq
    last_price2: Any  # the last print, or the `Tape` that was passed in


# --- the mark -------------------------------------------------------------------------------


def mark_price2(cfg: LiqConfig, book, last_price2):
    """The price accounts are marked at, in half-ticks; 0 when there is none (gym-CDA's
    `mark_price`): the midpoint of a two-sided book, else the last print, else a one-sided quote
    (`last` skips the midpoint and the quote)."""
    bid, ask = ob.best(book)
    has_bid, has_ask = bid > 0, ask < 2**30
    last = tp.last(last_price2)
    if cfg.mark_source == "last":
        return jnp.where(last > 0, last, 0)
    one_sided = jnp.where(has_bid, 2 * bid, jnp.where(has_ask, 2 * ask, 0))
    return jnp.where(has_bid & has_ask, bid + ask, jnp.where(last > 0, last, one_sided))


def remark(cfg: LiqConfig, book, accs, last_price2):
    """Re-mark every account at the current mark, keeping `prev_nav` so the step's reward still
    spans the close-out (gym-CDA's `_remark_keeping_prev_nav`)."""
    m = mark_price2(cfg, book, last_price2)
    marked = accs._replace(**calculate.mark_to_mkt(accs, m.astype(_L) * HALF))
    marked = marked._replace(prev_nav=accs.prev_nav)
    return jax.tree_util.tree_map(lambda new, old: jnp.where(m > 0, new, old), marked, accs)


# --- the trigger ----------------------------------------------------------------------------


def in_breach(cfg: LiqConfig, accs, mark2):
    """NAV <= maintenance_margin x |position| x mark, per trader. `mark2` is in half-ticks, so the
    right side is `margin_units x |position| x mark2 / 2` in money units, exact."""
    a = jnp.abs(accs.net_position)
    limit = (cfg.margin_units * a * mark2.astype(_L)) // 2
    return (a > 0) & (mark2 > 0) & (accs.nav <= limit)


def margin_ratio(accs, mark2):
    """Equity over position value: ordered as gym-CDA's, scaled by a constant. 0 when flat."""
    a = jnp.abs(accs.net_position)
    den = (a * mark2.astype(_L)).astype(jnp.float64)
    return jnp.where(den > 0, accs.nav.astype(jnp.float64) / jnp.where(den > 0, den, 1.0), 0.0)


def bankruptcy_price(accs, book, i, mark2):
    """The worst closing price (ticks) at which trader `i`'s NAV stays >= 0, after the taker fee
    (gym-CDA's `_bankruptcy_price`): `(mark + NAV/|pos|) / (1 + rate)` rounded down for a short
    being bought back, `(mark - NAV/|pos|) / (1 - rate)` rounded up for a long being sold, never
    below one tick. With NAV <= 0 the touch, when there is one. All in integers: a price in ticks
    is `(mark_units x |pos| +/- NAV) / (|pos| x (UNIT +/- rate_units))`."""
    nav, pos, rate = accs.nav[i], accs.net_position[i], accs.taker_rate[i]
    a = jnp.maximum(jnp.abs(pos), 1)
    cushion = jnp.maximum(nav, 0)
    mark_u = mark2.astype(_L) * HALF
    short_price = (mark_u * a + cushion) // (a * (UNIT + rate))
    long_num, long_den = mark_u * a - cushion, a * (UNIT - rate)
    long_price = -((-long_num) // long_den)
    price = jnp.where(pos < 0, short_price, long_price)
    bid, ask = ob.best(book)
    touch = jnp.where(pos < 0, ask, bid)
    has_touch = (touch > 0) & (touch < 2**30)
    price = jnp.where((nav <= 0) & has_touch, touch.astype(_L), price)
    return jnp.clip(price, 1, 2**30 - 1).astype(_I)


# --- closing ----------------------------------------------------------------------------------


def _margin_call(book, accs, i):
    book, accs, _ = jt.cancel_all_orders(book, accs, i)
    return book, accs


def _close_in_book(book, accs, i, side, quantity, band, last2):
    """An immediate-or-cancel order: fill inside `band`, rest nothing (gym-CDA's
    `_close_in_book`). The fills are not the trader's own trades or executions for the step's
    counters. Returns (book, accs, contracts closed, last print)."""
    before = jnp.abs(accs.net_position[i])
    keep = (accs.num_trades_step[i], accs.fill_qty_step[i], accs.fill_value_step[i])
    book, fills, resting = ob.process_order(book, side, ob.LIMIT, band, quantity, i)
    cancelled = ob.cancel_order(book, side, resting.oid)
    book = jax.tree_util.tree_map(lambda c, b: jnp.where(resting.qty > 0, c, b), cancelled, book)
    accs = jt._process_fills(accs, fills, i, side)
    accs = accs._replace(
        num_trades_step=accs.num_trades_step.at[i].set(keep[0]),
        fill_qty_step=accs.fill_qty_step.at[i].set(keep[1]),
        fill_value_step=accs.fill_value_step.at[i].set(keep[2]),
    )
    last2 = tp.update(last2, fills, side == ob.BID)
    return book, accs, before - jnp.abs(accs.net_position[i]), last2


def _pro_rata(held, mask, quantity, available):
    """Largest-remainder split of `quantity` in proportion to |position| over `mask`, whole
    contracts, the larger remainder first and then the lower ID (gym-CDA's `_pro_rata`)."""
    avail = jnp.maximum(available, 1)
    raw = held * quantity
    floor = jnp.where(mask, raw // avail, 0)
    remainder = jnp.where(mask, raw - (raw // avail) * avail, -1)
    residue = quantity - floor.sum()
    ids = jnp.arange(held.shape[0])
    order = jnp.lexsort((ids, -remainder))
    rank = jnp.zeros_like(ids).at[order].set(ids)
    return floor + jnp.where(mask & (rank < residue), 1, 0)


def _deleverage(accs, liq, live, i, quantity, mark2):
    """Transfer `quantity` of trader `i`'s position at the mark to the live traders holding the
    opposite one, pro rata (gym-CDA's `_deleverage`). Not a trade anyone chose, so not counted in
    the step counters and not printed. Returns (accs, liq)."""
    pos = accs.net_position
    buying = pos[i] < 0
    ids = jnp.arange(pos.shape[0])
    mask = (ids != i) & live & jnp.where(buying, pos > 0, pos < 0)
    held = jnp.abs(pos)
    available = jnp.where(mask, held, 0).sum()
    shares = _pro_rata(held, mask, quantity, available)
    own_side = jnp.where(buying, ja.BID, ja.ASK)

    def leg(accs, party, side, qty):
        keep = (accs.num_trades_step[party], accs.fill_qty_step[party], accs.fill_value_step[party])
        accs = ja.book_trade(accs, party, side, qty, mark2, 0, ja.NONE)
        return accs._replace(
            num_trades_step=accs.num_trades_step.at[party].set(keep[0]),
            fill_qty_step=accs.fill_qty_step.at[party].set(keep[1]),
            fill_value_step=accs.fill_value_step.at[party].set(keep[2]),
        )

    def body(j, accs):
        def transfer(accs):
            accs = leg(accs, i, own_side, shares[j])
            return leg(accs, j, 1 - own_side, shares[j])

        return jax.lax.cond(shares[j] > 0, transfer, lambda a: a, accs)

    accs = jax.lax.fori_loop(0, pos.shape[0], body, accs)
    liq = liq._replace(adl_qty_step=liq.adl_qty_step + shares)
    return accs, liq, shares.sum()


def _closing_side(accs, i):
    return jnp.where(accs.net_position[i] < 0, ob.BID, ob.ASK)


def _liquidate_one(cfg, book, accs, liq, live, last2, i, mark2):
    """Close the whole position now: the book inside the band, ADL for the rest, at the trigger
    mark (gym-CDA's `_liquidate_one`)."""
    started = liq.steps_left[i] > 0
    liq = liq._replace(
        num_liquidations_step=liq.num_liquidations_step.at[i].add(jnp.where(started, 0, 1))
    )
    book, accs = _margin_call(book, accs, i)
    band = bankruptcy_price(accs, book, i, mark2)
    qty = jnp.abs(accs.net_position[i]).astype(_I)
    book, accs, book_qty, last2 = _close_in_book(
        book, accs, i, _closing_side(accs, i), qty, band, last2
    )
    remainder = jnp.abs(accs.net_position[i])

    def adl(args):
        accs, liq = args
        accs, liq, done = _deleverage(accs, liq, live, i, remainder, mark2)
        return accs, liq, done

    accs, liq, adl_qty = jax.lax.cond(
        remainder > 0, adl, lambda a: (a[0], a[1], jnp.asarray(0, _L)), (accs, liq)
    )
    liq = liq._replace(
        liquidated_book_qty_step=liq.liquidated_book_qty_step.at[i].add(book_qty),
        liquidated_adl_qty_step=liq.liquidated_adl_qty_step.at[i].add(adl_qty),
        steps_left=liq.steps_left.at[i].set(0),
    )
    return book, accs, liq, last2


def _close_slice(cfg, book, accs, liq, live, last2, i, mark2):
    """One TWAP slice: `ceil(remaining / steps_left)` in the book inside the band recomputed from
    this step's NAV; on the last step ADL closes what is left (gym-CDA's `_close_slice`)."""
    steps_left = jnp.maximum(liq.steps_left[i], 1)
    remaining = jnp.abs(accs.net_position[i])
    target = (-(-remaining // steps_left)).astype(_I)
    band = bankruptcy_price(accs, book, i, mark2)
    book, accs, book_qty, last2 = _close_in_book(
        book, accs, i, _closing_side(accs, i), target, band, last2
    )
    left_steps = liq.steps_left[i] - 1
    liq = liq._replace(
        liquidated_book_qty_step=liq.liquidated_book_qty_step.at[i].add(book_qty),
        steps_left=liq.steps_left.at[i].set(left_steps),
    )
    left = jnp.abs(accs.net_position[i])

    def adl(args):
        accs, liq = args
        accs, liq, done = _deleverage(accs, liq, live, i, left, mark2)
        liq = liq._replace(liquidated_adl_qty_step=liq.liquidated_adl_qty_step.at[i].add(done))
        return accs, liq

    accs, liq = jax.lax.cond((left > 0) & (left_steps == 0), adl, lambda a: a, (accs, liq))
    flat = accs.net_position[i] == 0
    liq = liq._replace(steps_left=liq.steps_left.at[i].set(jnp.where(flat, 0, liq.steps_left[i])))
    return book, accs, liq, last2


def _start_gradual(cfg, book, accs, liq, live, last2, i, mark2):
    liq = liq._replace(num_liquidations_step=liq.num_liquidations_step.at[i].add(1))
    book, accs = _margin_call(book, accs, i)
    liq = liq._replace(steps_left=liq.steps_left.at[i].set(cfg.horizon))
    return _close_slice(cfg, book, accs, liq, live, last2, i, mark2)


def _pull_bankrupt_orders(book, accs, live):
    """Take down the resting orders of every live trader whose NAV has run out. Only those
    traders are visited, in ID order, so a step in which nobody is bankrupt pays nothing."""
    need = live & (accs.nav <= 0)
    order = jnp.argsort(~need, stable=True)
    count = need.sum().astype(jnp.int32)

    def body(c):
        k, book, accs = c
        book, accs = _margin_call(book, accs, order[k])
        return k + 1, book, accs

    _, book, accs = jax.lax.while_loop(lambda c: c[0] < count, body, (jnp.int32(0), book, accs))
    return book, accs


def liquidate(cfg: LiqConfig, book, accs, liq: Liq, live, last_price2) -> Result:
    """Run this step's liquidations (gym-CDA's `LiquidationEngine.liquidate`).

    `live` is a bool array, the traders still in the episode. Runs after the step's marking.
    For `gradual_adl` every liquidation already under way closes its next slice first, most
    distressed first; then, until nothing is due, the live trader in breach with the least equity
    (or a liquidation under way whose NAV ran out) is closed, and every account re-marked. The
    invariant it leaves behind: no live trader with NAV <= 0 holds a position.
    """
    n = live.shape[0]
    ids = jnp.arange(n)
    last2 = tp.coerce(last_price2)
    if cfg.mode == "off":
        book, accs = _pull_bankrupt_orders(book, accs, live)
        return Result(book, accs, liq, last2)

    carry = (book, accs, liq, last2)
    if cfg.mode == "gradual_adl":
        mark0 = mark_price2(cfg, book, last2)
        under_way = live & (liq.steps_left > 0)
        key = jnp.where(under_way, margin_ratio(accs, mark0), jnp.inf)
        order = jnp.lexsort((ids, key))

        n_under = under_way.sum().astype(jnp.int32)

        def slice_body(c):
            k, carry = c
            book, accs, liq, last2 = carry
            i = order[k]
            m = mark_price2(cfg, book, last2)

            def go(carry):
                book, accs, liq, last2 = carry
                flat = accs.net_position[i] == 0
                reset = liq._replace(steps_left=liq.steps_left.at[i].set(0))

                def closing(carry):
                    book, accs, liq, last2 = _close_slice(
                        cfg, *carry[:2], carry[2], live, carry[3], i, m
                    )
                    return book, remark(cfg, book, accs, last2), liq, last2

                broke = accs.nav[i] <= 0
                return jax.lax.cond(
                    flat,
                    lambda c: (c[0], c[1], reset, c[3]),
                    lambda c: jax.lax.cond(broke, lambda d: d, closing, c),
                    carry,
                )

            return k + 1, go(carry)

        _, carry = jax.lax.while_loop(lambda c: c[0] < n_under, slice_body, (jnp.int32(0), carry))

    def due_of(carry):
        book, accs, liq, last2 = carry
        mark = mark_price2(cfg, book, last2)
        liquidating = liq.steps_left > 0
        flat = accs.net_position == 0
        due = live & (
            (liquidating & ~flat & (accs.nav <= 0)) | (~liquidating & in_breach(cfg, accs, mark))
        )
        return due, mark

    def round_body(c):
        r, carry = c
        book, accs, liq, last2 = carry
        due, mark = due_of(carry)
        key = jnp.where(due, margin_ratio(accs, mark), jnp.inf)
        i = jnp.lexsort((ids, key))[0]
        gradual = (cfg.mode == "gradual_adl") & (accs.nav[i] > 0)
        book2, accs2, liq2, last22 = jax.lax.cond(
            gradual,
            lambda c: _start_gradual(cfg, c[0], c[1], c[2], live, c[3], i, mark),
            lambda c: _liquidate_one(cfg, c[0], c[1], c[2], live, c[3], i, mark),
            (book, accs, liq, last2),
        )
        return r + 1, (book2, remark(cfg, book2, accs2, last22), liq2, last22)

    def keep_going(c):
        return (c[0] < 2 * n) & due_of(c[1])[0].any()

    _, (book, accs, liq, last2) = jax.lax.while_loop(keep_going, round_body, (jnp.int32(0), carry))
    book, accs = _pull_bankrupt_orders(book, accs, live)
    return Result(book, accs, liq, last2)
