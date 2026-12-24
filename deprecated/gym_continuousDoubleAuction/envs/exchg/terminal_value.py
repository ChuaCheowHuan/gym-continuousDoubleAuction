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

`liquidation_sharing` says how holders on one side share the book. "pro_rata" (the default,
Huan's choice on #394): every resting order is split between the holders still closing, in
proportion to what each has left, the way one closing auction sells every position into the
same book. "independent": each holder against the whole book, so two longs are both credited
the same bids (#392). Only the agents' positions share the book; background traders are not
closed.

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


#: Accepted values of the `liquidation_sharing` config key.
SHARINGS = ("pro_rata", "independent")


def validate_sharing(liquidation_sharing: Any) -> None:
    if liquidation_sharing not in SHARINGS:
        raise ValueError(
            f"liquidation_sharing must be one of {SHARINGS}; got {liquidation_sharing!r}."
        )


def _marked(acc: Any, q: int) -> Decimal:
    """The value the account marked the position at, from its own fields (mark_to_mkt): a
    long's position_val is |q| x mark, a short's 2 x cost_basis - |q| x mark."""
    if q > 0:
        return Decimal(acc.position_val)
    return 2 * Decimal(acc.cost_basis) - Decimal(acc.position_val)


def _close(LOB: Any, holders: dict, long: bool) -> tuple:
    """Walk one side of the book for `holders` ({trader ID: contracts to close}), sharing it.

    Every resting order is split between the holders that still have contracts to close, in
    proportion to what each has left, leaving out the order's owner: with one holder that is
    the plain walk, best price first, skipping its own orders. While no owner is left out,
    shares in proportion to what is left are shares in proportion to position size. Returns
    each holder's notional, the contracts the book could not take, and the deepest price it
    reached (None if none).
    """
    tree = LOB.bids if long else LOB.asks
    prices = list(reversed(tree.prices)) if long else list(tree.prices)
    left = {i: Decimal(size) for i, size in holders.items()}
    notional = {i: Decimal(0) for i in holders}
    deepest = dict.fromkeys(holders)
    for price in prices:
        p = Decimal(price)
        for order in tree.get_price_list(price):
            takers = {i: rest for i, rest in left.items() if rest and i != order.trade_id}
            wanted = sum(takers.values())
            if not wanted:
                continue
            qty = Decimal(int(order.quantity))
            for i, rest in takers.items():
                take = rest if qty >= wanted else qty * rest / wanted
                notional[i] += take * p
                left[i] -= take
                deepest[i] = p
        if not any(left.values()):
            break
    return notional, left, deepest


def terminal_navs(LOB: Any, traders: Any, haircut: Any, taker_fee_bps: Any, sharing: Any) -> dict:
    """Each trader's NAV with its open position valued against `LOB` instead of at the mark.

    `sharing` is the `liquidation_sharing` key. "pro_rata": the longs close into the bids
    together and the shorts into the asks together, each order shared in proportion to what
    each holder has left (`_close`), as one closing auction would sell every position into the
    same book. "independent": each trader alone against the whole book, so holders on one side
    are all credited the same orders (#392). Read only: nothing is traded and no account
    changes. Exact in `Decimal`, from the accounts' own fields, so a trader alone on its side
    agrees with the mark-to-market NAV to the last digit when the book takes its whole
    position at the mark.
    """
    validate_sharing(sharing)
    navs, groups = {}, []
    for trader in traders:
        q = int(trader.acc.net_position)
        if q == 0:
            navs[trader.ID] = Decimal(trader.acc.nav)
        elif sharing == "independent":
            groups.append([trader])
    if sharing == "pro_rata":
        for long in (True, False):
            side = [t for t in traders if (int(t.acc.net_position) > 0) == long]
            groups.append([t for t in side if int(t.acc.net_position) != 0])
    rate = Decimal(str(taker_fee_bps)) / Decimal(10_000)
    for group in groups:
        if not group:
            continue
        long = int(group[0].acc.net_position) > 0
        sizes = {t.ID: abs(int(t.acc.net_position)) for t in group}
        notional, left, deepest = _close(LOB, sizes, long)
        for trader in group:
            acc, i = trader.acc, trader.ID
            q = int(acc.net_position)
            marked = _marked(acc, q)
            value = notional[i]
            if left[i]:
                ref = deepest[i] if deepest[i] is not None else marked / abs(q)
                moved = (1 - Decimal(str(haircut))) if long else (1 + Decimal(str(haircut)))
                value += left[i] * ref * moved
            fee = value * rate
            if long:
                navs[i] = Decimal(acc.nav) - marked + value - fee
            else:
                navs[i] = Decimal(acc.nav) + marked - value - fee
    return navs


def terminal_nav(LOB: Any, trader: Any, haircut: Any, taker_fee_bps: Any) -> Decimal:
    """One trader's NAV with its open position valued alone against `LOB` (`terminal_navs`
    under "independent"). Read only; exact in `Decimal`."""
    return terminal_navs(LOB, [trader], haircut, taker_fee_bps, "independent")[trader.ID]


def settlement_nav(trader: Any, value: Any) -> Decimal:
    """The trader's NAV with its open position paid at `value` instead of at the mark.

    Read only, like `terminal_nav`, and exact in `Decimal`: a long receives |q| x value for
    what it marked at |q| x mark, a short pays |q| x value for what it marked as owing.
    """
    acc = trader.acc
    q = int(acc.net_position)
    if q == 0:
        return Decimal(acc.nav)
    marked = _marked(acc, q)
    paid = abs(q) * Decimal(repr(float(value)))
    if q > 0:
        return Decimal(acc.nav) - marked + paid
    return Decimal(acc.nav) + marked - paid
