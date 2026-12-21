"""An agent's action, decoded: the counterpart of gym-CDA's `envs/exchg/action_helper.py`.

An action has five heads: a category (0 no action, 1 to 4 a bid that is a market order, limit,
modify or cancel, 5 to 8 the same for an ask), a size fraction in [0, 1], a price level, a price
offset (0 passive, 1 join, 2 aggressive) and an order slot. `decode` turns them into a side, an
order type, a size, a price and a slot, for every agent at once; `action_mask` says which categories
the cash check would refuse; `exec_sequence` is the random order the step's orders arrive in.

Prices are integer ticks. In gym-CDA the reference price the levels hang from is snapped to the tick
grid, and so is every price made from it, so in tick units there is nothing left to round
(register entry 29). Only the `grid` book mode is ported: the `levels` mode reads a snapshot of the
book that comes with the observation (Phase 3b).
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader
from ..agent import trader as jt
from ..orderbook import orderbook as ob

#: Category -> (side, order type): 0 is no action; 1 to 4 bid, 5 to 8 ask; each side market, limit,
#: modify, cancel. The side is `(category - 1) // 4` and the kind `(category - 1) % 4`.
_KINDS = jnp.array([jt.MARKET, jt.LIMIT, jt.MODIFY, jt.CANCEL], jnp.int32)
_MARKET_PRICE = -1


class ActionConfig(NamedTuple):
    """The numbers the decoder reads, from the same config files as gym-CDA's `Action_Helper`."""

    min_size: int
    mkt_max_size: int
    limit_size_multiple: int
    category_n: int
    price_offset_n: int
    size_low: float
    size_high: float
    max_own_orders: int
    k_rows: int
    mask_enabled: bool

    @property
    def limit_max_size(self):
        return self.mkt_max_size * self.limit_size_multiple

    @property
    def mkt_size_mul(self):
        return (self.mkt_max_size - self.min_size) / 2

    @property
    def limit_size_mul(self):
        return (self.limit_max_size - self.min_size) / 2

    @property
    def neutral_offset(self):
        return self.price_offset_n // 2


def from_config(book_mode=None) -> ActionConfig:
    """The decoder's settings from `config/`, refusing what is not ported."""
    mode = config_loader.env_default("book_mode") if book_mode is None else book_mode
    if mode != "grid":
        raise NotImplementedError(
            f"book_mode {mode!r}: only 'grid' is ported; the levels mode needs the observation "
            "snapshot (Phase 3b)"
        )
    act = config_loader.constants("action_space")
    return ActionConfig(
        min_size=int(config_loader.env_default("min_size")),
        mkt_max_size=int(config_loader.env_default("mkt_max_size")),
        limit_size_multiple=int(config_loader.env_default("limit_size_multiple")),
        category_n=int(act["category_n"]),
        price_offset_n=int(act["price_offset_n"]),
        size_low=float(act["size_low"]),
        size_high=float(act["size_high"]),
        max_own_orders=int(act["max_own_orders"]),
        k_rows=int(config_loader.constant("observation_layout", "k_rows")),
        mask_enabled=bool(config_loader.env_default("action_mask")),
    )


class Decoded(NamedTuple):
    acting: jax.Array  # bool: the agent places an order (category 0 passes)
    side: jax.Array  # int32 BID or ASK (0 when passing)
    otype: jax.Array  # int32 LIMIT, MARKET, MODIFY or CANCEL
    size: jax.Array  # int32 contracts
    price: jax.Array  # int32 ticks; -1 for a market order
    slot: jax.Array  # int32


def _size(cfg: ActionConfig, otype, fraction):
    """gym-CDA's `_set_size` plus the minimum: round-half-even of the fraction of the range."""
    f = jnp.clip(jnp.asarray(fraction, jnp.float64), cfg.size_low, cfg.size_high)
    mul = jnp.where(otype == jt.MARKET, cfg.mkt_size_mul, cfg.limit_size_mul)
    return (jnp.rint(f * mul)).astype(jnp.int32) + cfg.min_size


def set_price(cfg: ActionConfig, side, price_code, price_offset, reference):
    """gym-CDA's `_set_price` in grid mode, in ticks: the reference less the level for a bid, plus
    it for an ask, moved by the offset (a bid up, an ask down), and never below one tick."""
    offset = jnp.asarray(price_offset, jnp.int32) - cfg.neutral_offset
    level = jnp.asarray(price_code, jnp.int32)
    ref = jnp.asarray(reference, jnp.int32)
    bid = ref - level + offset
    ask = ref + level - offset
    return jnp.maximum(1, jnp.where(side == ob.BID, bid, ask)).astype(jnp.int32)


def decode(
    cfg: ActionConfig, category, size_fraction, price_code, price_offset, order_slot, reference
):
    """Decode actions (any shape) at `reference`, the reference price in ticks."""
    category = jnp.asarray(category, jnp.int32)
    acting = category > 0
    c = jnp.maximum(category - 1, 0)
    side = (c // 4).astype(jnp.int32)
    otype = _KINDS[c % 4]
    size = _size(cfg, otype, size_fraction)
    price = jnp.where(
        otype == jt.MARKET,
        _MARKET_PRICE,
        set_price(cfg, side, price_code, price_offset, reference),
    )
    return Decoded(
        acting=acting,
        side=jnp.where(acting, side, 0),
        otype=otype,
        size=size,
        price=price.astype(jnp.int32),
        slot=jnp.asarray(order_slot, jnp.int32),
    )


def mkt_order_max(cfg: ActionConfig) -> int:
    """The largest market order an action can ask for."""
    return int(round_half_even(cfg.size_high * cfg.mkt_size_mul)) + cfg.min_size


def limit_order_max(cfg: ActionConfig) -> int:
    """The largest limit order an action can ask for."""
    return int(round_half_even(cfg.size_high * cfg.limit_size_mul)) + cfg.min_size


def round_half_even(x: float) -> int:
    """`numpy.rint` on one number."""
    return int(jnp.rint(jnp.float64(x)))


def exec_sequence(key, acting):
    """The order the step's orders arrive in: a random permutation of the acting agents, then the
    agents that pass. Returns (order, how many act). gym-CDA's `rand_exec_seq`; the random stream
    is JAX's, not numpy's (register entry 1)."""
    n = acting.shape[0]
    perm = jax.random.permutation(key, n)
    order = perm[jnp.argsort(~acting[perm], stable=True)]
    return order.astype(jnp.int32), acting.sum().astype(jnp.int32)


def action_mask(
    cfg: ActionConfig,
    book,
    accs,
    me,
    reference,
    last_price2,
    allow_multiple,
    liquidation_steps_left=0,
):
    """Which of the nine categories `me` could place now: gym-CDA's `action_mask_for`.

    A modify or cancel needs a resting order on its side. A market or limit order must pass the
    cash check at the smallest size: a market order with no price, a bid limit at the cheapest
    level (the worst price the action can name), an ask limit at the reference price. Category 0
    is always allowed. With the mask off every category is allowed.
    """
    kinds = jnp.concatenate([jnp.zeros(1, jnp.int32), _KINDS[jnp.arange(8) % 4]])
    sides = jnp.concatenate([jnp.zeros(1, jnp.int32), (jnp.arange(8) // 4).astype(jnp.int32)])
    resting = jnp.stack(
        [jnp.sum((book.owner[s] == me) & (book.qty[s] > 0)) for s in (ob.BID, ob.ASK)]
    )
    cheapest_bid = set_price(cfg, ob.BID, cfg.k_rows - 1, 0, reference)
    ref = jnp.asarray(reference, jnp.int32)

    def allowed(category):
        side, kind = sides[category], kinds[category]
        market = kind == jt.MARKET
        price = jnp.where(side == ob.BID, cheapest_bid, ref)
        ok = jt.order_approved(
            book,
            accs,
            me,
            kind,
            side,
            cfg.min_size,
            price.astype(jnp.int64) * 2,
            market,
            0,
            allow_multiple,
            last_price2,
            liquidation_steps_left,
        )
        needs_resting = (kind == jt.MODIFY) | (kind == jt.CANCEL)
        return jnp.where(needs_resting, resting[side] > 0, ok)

    mask = jax.vmap(allowed)(jnp.arange(1, cfg.category_n)).astype(jnp.float32)
    full = jnp.concatenate([jnp.ones(1, jnp.float32), mask])
    return jnp.where(cfg.mask_enabled, full, jnp.ones_like(full))
