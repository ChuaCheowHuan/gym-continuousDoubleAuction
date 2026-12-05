"""What a trader's open position is worth against the book: the `terminal_valuation` key.

At the end of an episode every account is marked at the mark price. That is the right number
while trading continues and the wrong one when it stops: the position is never closed, so the
mark pays for contracts no one bid for. A 4-agent PPO league learned to end episodes long
thousands of contracts in a book that bid for a few, at a mid its own buying had moved:
+36% per episode at the mark, -16% when the same positions are valued against the final book
(cda_rsi docs/phase0.md; docs/29 S2-16).

`terminal_nav` is the trader's NAV with the position valued as if closed against the book,
without trading: a long sells into the bids and a short buys from the asks, best price first,
skipping the trader's own orders, paying the taker fee. Contracts the visible book cannot take
are valued at the deepest price it reached (the account's own mark when that side is empty),
moved `haircut` against the holder: a long's rest at `(1 - haircut)` of that price, a short's
at `(1 + haircut)`. The haircut stands for a fire sale with no visible buyer; it is a
convention, not a measured impact, hence a config key.

`settlement_nav` is the NAV with the position paid at a settlement value instead: the hidden
fundamental of the `exogenous` key (exogenous.py), the way a cash-settled future expires. No
book is consulted and no fee is charged, so it needs no haircut.

`step_valuation: "liquidation"` uses `terminal_nav` on every step before the last as well, so
each step's reward is the change in the position's value against the book. The changes sum to
the same episode total; the charge for a position the book cannot absorb is felt while it is
held instead of all at once on the last step.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

#: Accepted values of the `terminal_valuation` config key.
TERMINAL_VALUATIONS = ("mark", "liquidation", "settlement")


def validate(terminal_valuation: Any, terminal_haircut: Any) -> None:
    if terminal_valuation not in TERMINAL_VALUATIONS:
        raise ValueError(
            f"terminal_valuation must be one of {TERMINAL_VALUATIONS}; got {terminal_valuation!r}."
        )
    if isinstance(terminal_haircut, bool) or not 0 <= float(terminal_haircut) <= 1:
        raise ValueError(f"terminal_haircut must be in [0, 1]; got {terminal_haircut!r}.")


#: Accepted values of the `step_valuation` config key.
STEP_VALUATIONS = ("mark", "liquidation")


def validate_step(step_valuation: Any) -> None:
    if step_valuation not in STEP_VALUATIONS:
        raise ValueError(
            f"step_valuation must be one of {STEP_VALUATIONS}; got {step_valuation!r}."
        )


def terminal_nav(LOB: Any, trader: Any, haircut: Any, taker_fee_bps: Any) -> Decimal:
    """The trader's NAV with its open position valued against `LOB` instead of at the mark.

    Read only: nothing is traded and no account changes. Exact in `Decimal`, from the
    account's own fields, so it agrees with the mark-to-market NAV to the last digit when the
    book would take the whole position at the mark.
    """
    acc = trader.acc
    q = int(acc.net_position)
    if q == 0:
        return Decimal(acc.nav)
    size = abs(q)
    # The value the account marked the position at, from its own fields (mark_to_mkt): a
    # long's position_val is |q| x mark, a short's 2 x cost_basis - |q| x mark.
    marked = (
        Decimal(acc.position_val)
        if q > 0
        else 2 * Decimal(acc.cost_basis) - Decimal(acc.position_val)
    )
    tree = LOB.bids if q > 0 else LOB.asks
    prices = list(reversed(tree.prices)) if q > 0 else list(tree.prices)
    left, notional, deepest = size, Decimal(0), None
    for price in prices:
        for order in tree.get_price_list(price):
            if left == 0:
                break
            if order.trade_id == trader.ID:
                continue
            take = min(left, int(order.quantity))
            notional += take * Decimal(price)
            left -= take
            deepest = Decimal(price)
        if left == 0:
            break
    if left:
        ref = deepest if deepest is not None else marked / size
        moved = (1 - Decimal(str(haircut))) if q > 0 else (1 + Decimal(str(haircut)))
        notional += left * ref * moved
    fee = notional * Decimal(str(taker_fee_bps)) / Decimal(10_000)
    if q > 0:
        return Decimal(acc.nav) - marked + notional - fee
    return Decimal(acc.nav) + marked - notional - fee


def settlement_nav(trader: Any, value: Any) -> Decimal:
    """The trader's NAV with its open position paid at `value` instead of at the mark.

    Read only, like `terminal_nav`, and exact in `Decimal`: a long receives |q| x value for
    what it marked at |q| x mark, a short pays |q| x value for what it marked as owing.
    """
    acc = trader.acc
    q = int(acc.net_position)
    if q == 0:
        return Decimal(acc.nav)
    marked = (
        Decimal(acc.position_val)
        if q > 0
        else 2 * Decimal(acc.cost_basis) - Decimal(acc.position_val)
    )
    paid = abs(q) * Decimal(repr(float(value)))
    if q > 0:
        return Decimal(acc.nav) - marked + paid
    return Decimal(acc.nav) + marked - paid
