"""Random seats and sitting out (7f-iii), as in `cda_selfplay`'s market.

**Seats.** `random` scripted accounts sit after the agents. At each reset the number of each kind taking part is drawn from its range
(`random_min`..`random`; `learning_min`..all agents) and which seats they are is drawn too (the reset key split eleven ways, split 8 split
four ways: the two counts, then a ranking of each kind). A seat that sits out sends no orders and gets no reward that episode.

**A random seat's turn.** With a probability drawn per episode (uniform in `[0, random_order_prob_max]`, split 5 of the reset key) it acts:
cancels its resting orders, then sends one order, a limit or a market order with equal chance, a bid or an ask with equal chance, `1` to
`random_max_offset` ticks from the step's reference price and `1` to `random_max_size` contracts, cut to its room under its position cap.
Its draws come from its own key, one of the step key's split 5 split once per seat. A random seat that does not act leaves the market as it
found it.

`float32` and `int32` draws, as the research market's. Register entry 63.
"""

from typing import NamedTuple, Optional

import jax
import jax.numpy as jnp

from ... import config_loader

_F = jnp.float32

BOUNDS = {
    "random_seats": (0, 16),
    "random_seats_min": (0, 16),
    "learning_min": (1, 64),
    "random_order_prob_max": (0.0, 1.0),
    "random_max_size": (1, 10_000),
    "random_max_offset": (1, 1_000),
}
WHOLE = ("random_seats", "random_seats_min", "learning_min", "random_max_size", "random_max_offset")


class SeatsConfig(NamedTuple):
    random_seats: int
    random_seats_min: int
    learning_min: Optional[int]  # None: every agent takes part
    random_order_prob_max: float
    random_max_size: int
    random_max_offset: int


def from_config(n_agents=None, **override) -> SeatsConfig:
    """The settings of `tunable_constants.json` -> `jax_research`, any of which an argument overrides (`learning_min` defaults to nobody
    sitting out); out of range, a minimum above its maximum, `learning_min` above the agents (when `n_agents` is given) or an unknown key is
    refused by name."""
    group = config_loader.constants("jax_research")
    values = {k: group[k] for k in BOUNDS if k in group}
    values["learning_min"] = None
    unknown = set(override) - set(BOUNDS)
    if unknown:
        raise ValueError(
            f"unknown research seats settings {sorted(unknown)}; valid: {sorted(BOUNDS)}"
        )
    values.update(override)
    for name, (low, high) in BOUNDS.items():
        v = values[name]
        if name == "learning_min" and v is None:
            continue
        whole = name in WHOLE
        ok = not isinstance(v, bool) and isinstance(v, (int, float)) and low <= v <= high
        if ok and whole:
            ok = v == int(v)
        if not ok:
            raise ValueError(
                f"research.seats.{name} must be a {'whole ' if whole else ''}number in [{low}, {high}]; got {v!r}"
            )
    if values["random_seats_min"] > values["random_seats"]:
        raise ValueError(
            f"research.seats.random_seats_min ({values['random_seats_min']}) must not exceed random_seats ({values['random_seats']})"
        )
    if (
        n_agents is not None
        and values["learning_min"] is not None
        and values["learning_min"] > n_agents
    ):
        raise ValueError(
            f"research.seats.learning_min ({values['learning_min']}) must not exceed the agents ({n_agents})"
        )
    return SeatsConfig(
        random_seats=int(values["random_seats"]),
        random_seats_min=int(values["random_seats_min"]),
        learning_min=None if values["learning_min"] is None else int(values["learning_min"]),
        random_order_prob_max=float(values["random_order_prob_max"]),
        random_max_size=int(values["random_max_size"]),
        random_max_offset=int(values["random_max_offset"]),
    )


def draw_active(cfg: SeatsConfig, key, n_agents: int) -> jax.Array:
    """Which seats take part this episode, `bool [n_agents + random_seats]` (the agents first): a count of each kind drawn in its range and
    the seats chosen by a random ranking (the research market's `_draw_active`)."""
    r = cfg.random_seats
    low_l = n_agents if cfg.learning_min is None else cfg.learning_min
    k1, k2, k3, k4 = jax.random.split(key, 4)
    n_l = jax.random.randint(k1, (), low_l, n_agents + 1, dtype=jnp.int32)
    n_r = jax.random.randint(k2, (), cfg.random_seats_min, r + 1, dtype=jnp.int32)
    rank_l = jnp.argsort(jax.random.uniform(k3, (n_agents,), _F))
    rank_r = jnp.argsort(jax.random.uniform(k4, (r,), _F))
    return jnp.concatenate([rank_l < n_l, rank_r < n_r])


def draw_rate(cfg: SeatsConfig, key, order_prob_max) -> jax.Array:
    """The chance a random seat acts on a step this episode: uniform in `[0, order_prob_max]` (the research market's split 5 of the reset key)."""
    return jax.random.uniform(key, (), _F) * jnp.asarray(order_prob_max, _F)


class Order(NamedTuple):
    acts: jax.Array  # bool: the seat acts (cancels its quotes and sends the order)
    bid: jax.Array  # bool: a bid
    market: jax.Array  # bool: a market order
    ticks: jax.Array  # int32: distance from the reference price
    quantity: jax.Array  # int32: contracts, 0 for none


def order(key, rate, max_offset, max_size, cap, position) -> Order:
    """A random seat's turn from its key (the research market's `_random_turn`): whether it acts, and the order it would send."""
    k = jax.random.split(key, 5)
    acts = jax.random.uniform(k[0], (), _F) < rate
    bid = jax.random.uniform(k[1], (), _F) < 0.5
    market = ~(
        jax.random.uniform(k[2], (), _F) < 0.5
    )  # a limit order below one half, a market order otherwise
    ticks = jax.random.randint(k[3], (), 1, jnp.asarray(max_offset, jnp.int32) + 1, dtype=jnp.int32)
    size = jax.random.randint(k[4], (), 1, jnp.asarray(max_size, jnp.int32) + 1, dtype=jnp.int32)
    room = jnp.where(bid, cap - position, cap + position)
    quantity = jnp.where(acts, jnp.clip(jnp.minimum(size, room), 0, None), 0).astype(jnp.int32)
    return Order(acts, bid, market, ticks, quantity)
