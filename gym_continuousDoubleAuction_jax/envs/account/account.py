"""The account ledger, as arrays: one entry per account, every money field in int64 units.

The counterpart of gym-CDA's `envs/account/account.py` (`Account`), with `cash_processor.py` and
`calculate.py` beside it as in gym-CDA. The ledger is gym-CDA's: a fill opens, adds to, reduces,
closes or flips a position; the initiator pays from cash and the resting party spends its hold;
the cost basis grows by exactly the value traded and shrinks by exactly the value closed, so NAV
is `cash + cash on hold + position value` and money is conserved to the unit.

Money is `int64` counts of 10^-8 of a tick-contract (`money.py`). A price enters as `price2`, twice
the tick count, because a batch can clear at a half tick; one `price2` unit is `UNIT // 2` units.
`entry_vwap` and `realised_pnl` come from a quotient gym-CDA keeps to 28 digits; here the quotient
is rounded half-even to a unit, so they can differ from gym-CDA's by that rounding (register 18).
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from . import calculate, cash_processor, money

BID, ASK = 0, 1
#: The fee role of a fill: none (an auto-deleveraging transfer), the resting maker, the taker.
NONE, MAKER, TAKER = 0, 1, 2
HALF = money.UNIT // 2
_L = jnp.int64


class Accounts(NamedTuple):
    cash: jax.Array
    cash_on_hold: jax.Array
    position_val: jax.Array
    cost_basis: jax.Array
    entry_vwap: jax.Array  # money units per contract
    fees_paid: jax.Array
    realised_pnl: jax.Array
    init_nav: jax.Array
    nav: jax.Array
    prev_nav: jax.Array
    max_nav: jax.Array
    total_profit: jax.Array
    net_position: jax.Array  # contracts, signed
    maker_rate: jax.Array  # `rate_to_units` of the account's maker fee
    taker_rate: jax.Array
    num_trades: jax.Array
    num_trades_step: jax.Array
    num_passive_fills_step: jax.Array
    fill_qty_step: jax.Array  # signed: buys +, sells -
    fill_value_step: jax.Array  # signed, in money units
    order_step_placed: jax.Array
    num_rejected_step: jax.Array
    num_unmatched_step: jax.Array  # a modify or cancel that found nothing to act on
    margin_units: (
        jax.Array
    )  # `margin_to_units` of the account's initial margin (UNIT: fully funded)
    position_limit: jax.Array  # the most contracts the account may hold either way; 0: no limit
    max_resting_orders: jax.Array  # the most orders it may rest on one side; 0: no limit


def reset(
    init_cash_units,
    maker_rate,
    taker_rate,
    margin_units=None,
    position_limit=None,
    max_resting_orders=None,
) -> Accounts:
    """Accounts in their opening state, with `init_cash_units` each (gym-CDA's `reset_acc`).
    `margin_units` is each account's initial margin (issue #512); None is gym-CDA's fully funded
    ledger, where an account posts the whole notional of what it holds and rests. `position_limit`
    is each account's limit in contracts (issue #592), and `max_resting_orders` its limit in
    orders on one side of the book; None, or 0, is none."""
    cash = jnp.asarray(init_cash_units, _L)
    z = jnp.zeros_like(cash)
    margin = (
        jnp.full_like(cash, money.UNIT) if margin_units is None else jnp.asarray(margin_units, _L)
    )
    return Accounts(
        cash=cash,
        cash_on_hold=z,
        position_val=z,
        cost_basis=z,
        entry_vwap=z,
        fees_paid=z,
        realised_pnl=z,
        init_nav=cash,
        nav=cash,
        prev_nav=cash,
        max_nav=cash,
        total_profit=z,
        net_position=z,
        maker_rate=jnp.asarray(maker_rate, _L),
        taker_rate=jnp.asarray(taker_rate, _L),
        num_trades=z,
        num_trades_step=z,
        num_passive_fills_step=z,
        fill_qty_step=z,
        fill_value_step=z,
        order_step_placed=z,
        num_rejected_step=z,
        num_unmatched_step=z,
        margin_units=margin,
        position_limit=z if position_limit is None else jnp.asarray(position_limit, _L),
        max_resting_orders=(
            z if max_resting_orders is None else jnp.asarray(max_resting_orders, _L)
        ),
    )


def posted(value, margin_units):
    """What an account posts for a notional `value`: `initial_margin x value`, exact (issue #512)."""
    return value - money.borrowed(value, margin_units)


def _rdiv(n, d):
    """`n / d` rounded half-even to an integer, for `d` > 0 (what a quotient becomes in units)."""
    fl = n // d
    twice = 2 * (n - fl * d)
    up = (twice > d) | ((twice == d) & (fl % 2 == 1))
    return fl + up.astype(_L)


def _set(accs: Accounts, idx, **new) -> Accounts:
    return accs._replace(**{k: getattr(accs, k).at[idx].set(v) for k, v in new.items()})


def book_trade(accs: Accounts, idx, side, qty, price2, is_counter, fee_role) -> Accounts:
    """Book one fill for account `idx`: `side` is that account's side of it (BID or ASK),
    `is_counter` whether it was the resting party, `fee_role` NONE, MAKER or TAKER.
    gym-CDA's `Account.process_acc`."""
    side, qty, price2 = (jnp.asarray(x, _L) for x in (side, qty, price2))
    is_counter = jnp.asarray(is_counter, _L)
    fee_role = jnp.asarray(fee_role, _L)
    n, cb, e = accs.net_position[idx], accs.cost_basis[idx], accs.entry_vwap[idx]
    cash, hold = accs.cash[idx], accs.cash_on_hold[idx]
    realised = accs.realised_pnl[idx]
    mu = accs.margin_units[idx]

    def owed(x):  # the part of a notional the account does not post (0 when fully funded)
        return money.borrowed(x, mu)

    a = jnp.abs(n)
    pu = price2 * HALF  # the price in units per contract
    tv = qty * pu
    bid = side == BID
    long_, short_ = n > 0, n < 0
    increases = (n == 0) | (long_ & bid) | (short_ & ~bid)
    grows_long = jnp.where(n == 0, bid, long_)
    sgn = jnp.where(long_, 1, -1).astype(_L)

    # --- the position grows: a new position, or more of the one held ------------------------
    cb_inc = cb + tv
    e_inc = _rdiv(a * e + tv, jnp.maximum(a + qty, 1))
    pv_inc = calculate.position_value(grows_long, cb_inc, (a + qty) * pu, owed(cb_inc))
    cash_inc, hold_inc = cash_processor.size_increase(cash, hold, is_counter, tv)
    # on margin only the posted part of the fill moves (issue #512): give the borrowed part back
    cash_inc, hold_inc = cash_inc + owed(tv) * (1 - is_counter), hold_inc + owed(tv) * is_counter

    # --- the position shrinks: partly, wholly, or past zero ---------------------------------
    partial = ~increases & (a > qty)
    full = ~increases & (a == qty)
    closed = jnp.where(partial, qty, a)  # contracts closed at this price
    realised_dec = realised + sgn * (pu - e) * closed
    mkt_all = a * pu
    pv_before_cover = calculate.position_value(long_, cb, mkt_all)
    # partial
    cb_p = cb - tv
    pv_p = calculate.position_value(long_, cb_p, (a - qty) * pu, owed(cb_p))
    cash_p, hold_p = cash_processor.size_decrease(cash, hold, is_counter, tv)
    cash_p, hold_p = cash_p - owed(tv) * (1 + is_counter), hold_p + owed(tv) * is_counter
    # full: the cover leaves nothing, then the fill is paid for as a decrease
    cash_f = cash_processor.size_zero(cash, pv_before_cover, mkt_all)
    cash_f, hold_f = cash_processor.size_decrease(cash_f, hold, is_counter, tv)
    # the position's borrowed part is repaid; the resting party's posted reserve was the margin only
    cash_f, hold_f = cash_f - owed(cb) - owed(tv) * is_counter, hold_f + owed(tv) * is_counter
    # flip: cover the whole position, pay for it, then open the remainder
    cash_x = cash_processor.size_zero(cash, pv_before_cover, mkt_all)
    cash_x, hold_x = cash_processor.size_decrease(cash_x, hold, is_counter, mkt_all)
    rest = (qty - a) * pu
    cash_x, hold_x = cash_processor.size_increase(cash_x, hold_x, is_counter, rest)
    cash_x = cash_x - owed(cb) - owed(mkt_all) * is_counter + owed(rest) * (1 - is_counter)
    hold_x = hold_x + (owed(mkt_all) + owed(rest)) * is_counter

    new_cash = jnp.where(
        increases, cash_inc, jnp.where(partial, cash_p, jnp.where(full, cash_f, cash_x))
    )
    new_hold = jnp.where(
        increases, hold_inc, jnp.where(partial, hold_p, jnp.where(full, hold_f, hold_x))
    )
    new_cb = jnp.where(increases, cb_inc, jnp.where(partial, cb_p, jnp.where(full, 0, rest)))
    new_pv = jnp.where(
        increases, pv_inc, jnp.where(partial, pv_p, jnp.where(full, 0, rest - owed(rest)))
    )
    new_e = jnp.where(increases, e_inc, jnp.where(partial, e, jnp.where(full, 0, pu)))
    new_realised = jnp.where(increases, realised, realised_dec)

    # --- the fee ----------------------------------------------------------------------------
    rate = jnp.where(
        fee_role == TAKER,
        accs.taker_rate[idx],
        jnp.where(fee_role == MAKER, accs.maker_rate[idx], 0),
    )
    fee = _rdiv(
        qty * price2 * rate, jnp.asarray(2, _L)
    )  # tv x rate / UNIT, with tv = qty x price2 x UNIT/2
    new_cash = new_cash - fee

    sign = jnp.where(bid, 1, -1).astype(_L)
    return _set(
        accs,
        idx,
        cash=new_cash,
        cash_on_hold=new_hold,
        position_val=new_pv,
        cost_basis=new_cb,
        entry_vwap=new_e,
        realised_pnl=new_realised,
        fees_paid=accs.fees_paid[idx] + fee,
        net_position=n + sign * qty,
        num_trades=accs.num_trades[idx] + 1,
        num_trades_step=accs.num_trades_step[idx] + 1,
        num_passive_fills_step=accs.num_passive_fills_step[idx] + is_counter,
        fill_qty_step=accs.fill_qty_step[idx] + sign * qty,
        fill_value_step=accs.fill_value_step[idx] + sign * tv,
    )


def self_trade(accs: Accounts, idx, value) -> Accounts:
    """An order filled against the trader's own resting order (gym-CDA's
    `init_is_counter_cash_transfer`): the reserve goes back to cash, nothing else moves. `value` is
    the notional; the reserve is what was posted for it."""
    value = posted(value, accs.margin_units[idx])
    cash, hold = cash_processor.init_is_counter(accs.cash[idx], accs.cash_on_hold[idx], value)
    return _set(accs, idx, cash=cash, cash_on_hold=hold)


def escrow(accs: Accounts, idx, price, qty) -> Accounts:
    """An order of `qty` at `price` (ticks) rests: what it posts (its notional, or the margin on it)
    moves from cash to hold."""
    value = posted(
        jnp.asarray(price, _L) * jnp.asarray(qty, _L) * money.UNIT, accs.margin_units[idx]
    )
    cash, hold = cash_processor.escrow(accs.cash[idx], accs.cash_on_hold[idx], value)
    return _set(accs, idx, cash=cash, cash_on_hold=hold)


def release(accs: Accounts, idx, price, qty) -> Accounts:
    """A resting order is cancelled: what it posted returns from hold to cash."""
    value = posted(
        jnp.asarray(price, _L) * jnp.asarray(qty, _L) * money.UNIT, accs.margin_units[idx]
    )
    cash, hold = cash_processor.release(accs.cash[idx], accs.cash_on_hold[idx], value)
    return _set(accs, idx, cash=cash, cash_on_hold=hold)


def mark_to_mkt(accs: Accounts, mark2) -> Accounts:
    """Mark every account at `mark2` (twice the price in ticks), as `Exchg_Helper.mark_to_mkt`."""
    return accs._replace(**calculate.mark_to_mkt(accs, jnp.asarray(mark2, _L) * HALF))


def update_peak(accs: Accounts) -> Accounts:
    """Raise the running peak NAV (`Calculate.update_peak`)."""
    return accs._replace(max_nav=jnp.maximum(accs.max_nav, accs.nav))


def clear_step_counters(accs: Accounts) -> Accounts:
    """Zero the per-step counters (`Account.clear_step_counters`)."""
    z = jnp.zeros_like(accs.cash)
    return accs._replace(
        num_trades_step=z,
        num_passive_fills_step=z,
        fill_qty_step=z,
        fill_value_step=z,
        order_step_placed=z,
        num_rejected_step=z,
        num_unmatched_step=z,
    )
