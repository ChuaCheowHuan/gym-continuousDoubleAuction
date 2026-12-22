"""The three-head action (7e), as in `cda_selfplay`'s market.

Each step an agent chooses three categorical things: a **target** position (one of `target_bins` positions evenly spaced
over `[-position_cap, position_cap]`), a **bid offset** and an **ask offset** (an index into `quote_offsets`; 0 is no quote,
otherwise that many ticks from the reference price). The agent's turn is then, in order: cancel its resting quotes, send a market
order toward the target (at most `max_market_order` contracts), post a bid, post an ask. A quote is for `quote_size` contracts,
fewer if the position cap would be passed (the position is read after the orders before it), and no order takes an agent past
the cap. This replaces the exchange's five-head action and its one order a step (the exchange runs the turn as one arrival:
`exchg_helper._research_turn`); there is no action mask. Register entry 60.
"""

from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader

#: The ranges `cda_selfplay.config` checks, as (low, high, whole number).
BOUNDS = {
    "position_cap": (1, 10_000, True),
    "quote_size": (1, 10_000, True),
    "max_market_order": (1, 20_000, True),
}
HEADS = ("target", "bid_offset", "ask_offset")


class ActionConfig(NamedTuple):
    position_cap: int
    target_bins: int
    quote_offsets: tuple
    quote_size: int
    max_market_order: int


class Action(NamedTuple):
    """Every agent's three heads (arrays over agents)."""

    target: jax.Array  # int32: an index into the target grid
    bid_offset: jax.Array  # int32: an index into `quote_offsets`
    ask_offset: jax.Array  # int32


class Decoded(NamedTuple):
    """What each agent's turn is asked to do. The market order is worked out in the turn, from the position the agent has when its
    turn comes (another agent may have traded with it since the step began), so only the target is here."""

    target: jax.Array  # int32: the target position
    bid_ticks: jax.Array  # int32: the bid's distance below the reference price, 0 for no quote
    ask_ticks: jax.Array  # int32
    acts: (
        jax.Array
    )  # bool: the agent does anything this step, judged at the step's start (the info's pass flag)


def from_config(**override) -> ActionConfig:
    """The settings of `tunable_constants.json` -> `jax_research`, any of which an argument overrides; refused by name: a value out
    of range, `quote_offsets` that do not start at 0 and rise, `quote_size` above the cap, `max_market_order` above twice the cap,
    fewer than two `target_bins`, a key that is not a setting."""
    group = config_loader.constants("jax_research")
    names = tuple(BOUNDS) + ("target_bins", "quote_offsets")
    values = {k: group[k] for k in names}
    unknown = set(override) - set(names)
    if unknown:
        raise ValueError(
            f"unknown research action settings {sorted(unknown)}; valid: {sorted(names)}"
        )
    values.update(override)
    for name, (low, high, _whole) in BOUNDS.items():
        v = values[name]
        if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
            raise ValueError(
                f"research.{name} must be a whole number in [{low}, {high}]; got {v!r}"
            )
    bins = values["target_bins"]
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 2:
        raise ValueError(f"research.target_bins must be a whole number >= 2; got {bins!r}")
    offsets = values["quote_offsets"]
    ok = (
        isinstance(offsets, (list, tuple))
        and len(offsets) >= 2
        and all(isinstance(o, int) and not isinstance(o, bool) for o in offsets)
        and offsets[0] == 0
        and all(b > a for a, b in zip(offsets, offsets[1:]))
    )
    if not ok:
        raise ValueError(
            f"research.quote_offsets must be whole numbers starting at 0 and rising, at least two; got {offsets!r}"
        )
    if values["quote_size"] > values["position_cap"]:
        raise ValueError(
            f"research.quote_size ({values['quote_size']}) must not exceed research.position_cap ({values['position_cap']})"
        )
    if values["max_market_order"] > 2 * values["position_cap"]:
        raise ValueError(
            f"research.max_market_order ({values['max_market_order']}) must not exceed twice research.position_cap"
        )
    return ActionConfig(
        position_cap=int(values["position_cap"]),
        target_bins=int(bins),
        quote_offsets=tuple(int(o) for o in offsets),
        quote_size=int(values["quote_size"]),
        max_market_order=int(values["max_market_order"]),
    )


def target_grid(position_cap, bins: int) -> jax.Array:
    """The positions a target can be: `bins` evenly spaced over `[-position_cap, position_cap]`, rounded (`float32`, as the
    research market computes them). `position_cap` may be one number (a grid `[bins]`) or one per agent (`[n, bins]`)."""
    frac = jnp.linspace(jnp.float32(-1.0), jnp.float32(1.0), bins, dtype=jnp.float32)
    cap = jnp.asarray(position_cap, jnp.float32)
    return jnp.round(frac * cap[..., None]).astype(jnp.int32)


def pick(grid, index) -> jax.Array:
    """Each agent's entry of its grid (`[bins]` shared, or `[n, bins]` one per agent) at `index`."""
    index = jnp.asarray(index, jnp.int32)
    if grid.ndim == 1:
        return grid[index]
    return jnp.take_along_axis(grid, index[:, None], axis=1)[:, 0]


def reference_ticks(book, last_ticks) -> jax.Array:
    """The price a quote hangs from, as the research market takes it: the mid of the best bid and ask rounded **down** to a tick
    (not the exchange's round-half-even), or the last trade price with a side empty."""
    big = jnp.int32(2**30)
    live = book.qty > 0
    bid = jnp.max(jnp.where(live[0], book.price[0], 0))
    ask = jnp.min(jnp.where(live[1], book.price[1], big))
    both = (bid > 0) & (ask < big)
    return jnp.where(both, (bid + ask) // 2, jnp.asarray(last_ticks, jnp.int32)).astype(jnp.int32)


def last_after(last, fills) -> jax.Array:
    """The last trade price after an order whose fills are `fills`: the research market's is the order's volume-weighted
    average price rounded (half to even), unchanged if it did not trade (the exchange's tape keeps the last fill's price instead,
    so the research layer keeps its own)."""
    qty = fills.qty.astype(jnp.float32)
    notional = (fills.qty * fills.price).astype(jnp.float32)
    total = qty.sum()
    vwap = jnp.where(total > 0, notional.sum() / jnp.maximum(total, 1.0), 0.0)
    return jnp.where(total > 0, jnp.round(vwap).astype(jnp.int32), jnp.asarray(last, jnp.int32))


def head_sizes(cfg: ActionConfig) -> dict:
    """How wide each head is (the policy's logits and the layout stamp)."""
    return {
        "target": cfg.target_bins,
        "bid_offset": len(cfg.quote_offsets),
        "ask_offset": len(cfg.quote_offsets),
    }


def market_order(cfg: ActionConfig, target, position):
    """The market order toward `target` from `position`: (side, contracts), at most `max_market_order`; 0 contracts when there."""
    delta = jnp.clip(
        jnp.asarray(target) - jnp.asarray(position), -cfg.max_market_order, cfg.max_market_order
    )
    return jnp.where(delta > 0, 0, 1).astype(jnp.int32), jnp.abs(delta).astype(jnp.int32)


def decode(cfg: ActionConfig, action: Action, position) -> Decoded:
    """Each agent's target position and quote distances from its heads; `position` (at the step's start) only decides `acts`."""
    grid = target_grid(cfg.position_cap, cfg.target_bins)
    target = pick(grid, action.target)
    offsets = jnp.asarray(cfg.quote_offsets, jnp.int32)
    bid_ticks = offsets[jnp.asarray(action.bid_offset, jnp.int32)]
    ask_ticks = offsets[jnp.asarray(action.ask_offset, jnp.int32)]
    _, size = market_order(cfg, target, position)
    return Decoded(target, bid_ticks, ask_ticks, (size > 0) | (bid_ticks > 0) | (ask_ticks > 0))


def quote_size(cfg: ActionConfig, ticks, position, side) -> jax.Array:
    """A quote's contracts: `quote_size`, fewer if the cap would be passed (a bid by `position_cap - position`, an ask by
    `position_cap + position`), none for no quote."""
    room = cfg.position_cap - position if side == 0 else cfg.position_cap + position
    return jnp.where(ticks > 0, jnp.maximum(jnp.minimum(cfg.quote_size, room), 0), 0).astype(
        jnp.int32
    )


def sample(cfg: ActionConfig, key, n: int) -> Action:
    """A uniform draw of every head for `n` agents."""
    k = jax.random.split(key, 3)
    return Action(
        target=jax.random.randint(k[0], (n,), 0, cfg.target_bins),
        bid_offset=jax.random.randint(k[1], (n,), 0, len(cfg.quote_offsets)),
        ask_offset=jax.random.randint(k[2], (n,), 0, len(cfg.quote_offsets)),
    )


def flat(cfg: ActionConfig, n: int) -> Action:
    """Every agent heading for a flat position and quoting nothing (the research market's nearest thing to doing nothing)."""
    zero_bin = int(jnp.argmin(jnp.abs(target_grid(cfg.position_cap, cfg.target_bins))))
    return Action(
        target=jnp.full((n,), zero_bin, jnp.int32),
        bid_offset=jnp.zeros((n,), jnp.int32),
        ask_offset=jnp.zeros((n,), jnp.int32),
    )
