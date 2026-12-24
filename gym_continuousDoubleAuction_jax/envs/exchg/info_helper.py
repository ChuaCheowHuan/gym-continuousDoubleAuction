"""The per-step info: the counterpart of gym-CDA's `envs/exchg/info_helper.py` (`InfoBuilder`).

gym-CDA builds one nested dict of Python scalars and strings per agent for RLlib. Here the same
fields are one `Info` record of arrays over all traders, so a rollout can keep them inside `jit`;
turning it into dicts (and into JSON) is for the caller, outside it (register entry 40). Money is
in price units as floats, as gym-CDA's `float(Decimal)`; a price that does not exist (an empty
side of the book) is NaN where gym-CDA has `None`.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ..account import account as ja
from ..account import money
from ..orderbook import orderbook as ob

_F = jnp.float64
UNIT = money.UNIT


class Info(NamedTuple):
    reward: jax.Array
    nav: jax.Array
    num_trades: jax.Array
    net_position: jax.Array
    vwap: jax.Array  # the entry price (gym-CDA's "VWAP")
    carrying_vwap: jax.Array  # cost basis per contract; 0 when flat
    cash: jax.Array
    cash_on_hold: jax.Array
    position_val: jax.Array
    drawdown: jax.Array
    max_nav: jax.Array
    num_trades_step: jax.Array
    num_passive_fills_step: jax.Array
    order_step_placed: jax.Array
    num_rejected_step: jax.Array
    num_unmatched_step: jax.Array
    num_obs_clipped_step: jax.Array
    num_liquidations_step: jax.Array
    liquidated_book_qty_step: jax.Array
    liquidated_adl_qty_step: jax.Array
    adl_qty_step: jax.Array
    liquidation_steps_left: jax.Array
    realised_pnl: jax.Array
    unrealised_pnl: jax.Array
    fill_qty_step: jax.Array
    fill_value_step: jax.Array
    is_pass_action: jax.Array
    reward_terms: jax.Array  # [n, 6], in `reward_helper.TERMS` order
    last_price: jax.Array  # scalars, shared by every trader
    best_bid: jax.Array
    best_ask: jax.Array
    spread: jax.Array
    # what this step dropped for lack of room (issue #521; scalars, 0 unless a buffer was full)
    book_overflow_step: jax.Array  # limit remainders that found no free slot on their side
    batch_dropped_step: jax.Array  # orders the batch-clearing queue had no room for
    tape_dropped_step: jax.Array  # trades past the tape's capacity, missing from the trade flow


def set_info(
    accs,
    liq,
    reward,
    terms,
    drawdown,
    mark2,
    pass_agents,
    num_obs_clipped,
    book,
    last_price,
    tick=1.0,
) -> Info:
    """gym-CDA's `InfoBuilder.set_info` for every trader.

    `reward`, `terms` and `drawdown` are what `reward_helper.set_reward` returned; `mark2` the
    mark in half-ticks; `pass_agents` a bool array; `num_obs_clipped` what `observation` counted;
    `last_price` the last traded price in price units.
    """

    def money_(x):
        return x.astype(_F) / UNIT * tick

    n = accs.net_position
    a = jnp.abs(n)
    carrying = jnp.where(n == 0, 0.0, money_(accs.cost_basis) / jnp.maximum(a, 1).astype(_F))
    mark_u = jnp.asarray(mark2, jnp.int64) * ja.HALF
    unrealised = jnp.where(n == 0, 0.0, (n * (mark_u - accs.entry_vwap)).astype(_F) / UNIT * tick)
    bid, ask = ob.best(book)
    has_bid, has_ask = bid > 0, ask < 2**30
    nan = jnp.asarray(jnp.nan, _F)
    best_bid = jnp.where(has_bid, bid.astype(_F) * tick, nan)
    best_ask = jnp.where(has_ask, ask.astype(_F) * tick, nan)
    return Info(
        reward=reward,
        nav=money_(accs.nav),
        num_trades=accs.num_trades,
        net_position=n,
        vwap=money_(accs.entry_vwap),
        carrying_vwap=carrying,
        cash=money_(accs.cash),
        cash_on_hold=money_(accs.cash_on_hold),
        position_val=money_(accs.position_val),
        drawdown=money_(drawdown),
        max_nav=money_(accs.max_nav),
        num_trades_step=accs.num_trades_step,
        num_passive_fills_step=accs.num_passive_fills_step,
        order_step_placed=accs.order_step_placed,
        num_rejected_step=accs.num_rejected_step,
        num_unmatched_step=accs.num_unmatched_step,
        num_obs_clipped_step=jnp.asarray(num_obs_clipped),
        num_liquidations_step=liq.num_liquidations_step,
        liquidated_book_qty_step=liq.liquidated_book_qty_step,
        liquidated_adl_qty_step=liq.liquidated_adl_qty_step,
        adl_qty_step=liq.adl_qty_step,
        liquidation_steps_left=liq.steps_left,
        realised_pnl=money_(accs.realised_pnl),
        unrealised_pnl=unrealised,
        fill_qty_step=accs.fill_qty_step,
        fill_value_step=money_(accs.fill_value_step),
        is_pass_action=jnp.asarray(pass_agents),
        reward_terms=terms,
        last_price=jnp.asarray(last_price, _F),
        best_bid=best_bid,
        best_ask=best_ask,
        spread=jnp.where(has_bid & has_ask, best_ask - best_bid, nan),
        book_overflow_step=jnp.int32(0),
        batch_dropped_step=jnp.int32(0),
        tape_dropped_step=jnp.int32(0),
    )
