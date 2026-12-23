"""NAV, the value of a position, and marking to the market.

The counterpart of gym-CDA's `envs/account/calculate.py`. Everything is in money units (int64).
"""

import jax.numpy as jnp

from . import money


def position_value(is_long, raw, mkt, borrowed=0):
    """What a position is worth to its holder: a long is its market value; a short is
    `2 x basis - market` (its basis was collateral, and the gain is the basis less what it now costs
    to cover); less `borrowed`, the part of the basis the holder did not post (issue #512: 0 when
    fully funded, `(1 - initial_margin) x basis` on margin)."""
    return jnp.where(is_long, mkt, 2 * raw - mkt) - borrowed


def cal_nav(cash, hold, position_val):
    """Cash, cash on hold and the value of the position."""
    return cash + hold + position_val


def mark_to_mkt(accs, mark_units):
    """Mark every account at `mark_units` per contract. Returns the fields that change."""
    n = accs.net_position
    mkt = jnp.abs(n) * mark_units
    position_val = position_value(
        n >= 0, accs.cost_basis, mkt, money.borrowed(accs.cost_basis, accs.margin_units)
    )
    nav = cal_nav(accs.cash, accs.cash_on_hold, position_val)
    return {
        "position_val": position_val,
        "prev_nav": accs.nav,
        "nav": nav,
        "total_profit": nav - accs.init_nav,
    }
