"""Per-episode ranges (7f): the settings that vary from one episode to the next, as in `cda_selfplay`'s market.

`research.ranges = {name: [low, high], ...}` lists settings drawn afresh each episode, uniformly in `[low, high]` (a whole number
for the whole-number settings), instead of taking their configured value. `capital_mult` is per agent: an agent's position cap is
`max(round(position_cap x its multiple), 1)`, and its targets and quotes scale with it. Only the settings the overlays in use read
can have a range; the others of the research market's list belong to later steps (the tick size, the episode
length, random seats) and are refused by name.

The draw is the research market's: the reset key is split eleven ways, split 9 split again `len(NAMES) + 3` ways, one key per setting
by its place in `NAMES`; capital is drawn from split 0 of `fold_in(key, 7)` split three ways. `float32`, so a recorded
`cda_selfplay` episode's parameters are reproduced bit for bit. Register entry 61.
"""

from typing import Dict, NamedTuple, Tuple

import jax
import jax.numpy as jnp

_F = jnp.float32

#: Every setting the research market can draw per episode, in the order its keys are split. The position in this list is the setting's key.
NAMES = (
    "value_step_sd", "jump_prob", "jump_sd", "regime_switch_prob", "regime_high_mult",
    "signal_p_none", "signal_p_high", "signal_sd_low", "signal_sd_high",
    "maker_fee_bps", "taker_fee_bps", "fee_tier_spread", "tick_size", "position_cap",
    "quote_size", "max_market_order", "episode_len", "random_order_prob_max",
    "random_max_size", "random_max_offset", "risk_max", "target_prob", "target_max",
    "target_penalty", "deadline_min_frac", "pro_rata_prob", "capital_mult",
)  # fmt: skip

#: Each setting's allowed range and whether it is a whole number (`cda_selfplay.config.RANGE_BOUNDS`).
BOUNDS = {
    "value_step_sd": (0.0, 1e4, False), "jump_prob": (0.0, 1.0, False), "jump_sd": (0.0, 1e5, False),
    "regime_switch_prob": (0.0, 1.0, False), "regime_high_mult": (1.0, 100.0, False),
    "signal_p_none": (0.0, 1.0, False), "signal_p_high": (0.0, 1.0, False),
    "signal_sd_low": (1e-6, 1e5, False), "signal_sd_high": (1e-6, 1e5, False),
    "maker_fee_bps": (0.0, 1000.0, False), "taker_fee_bps": (0.0, 1000.0, False),
    "fee_tier_spread": (0.0, 0.99, False), "pro_rata_prob": (0.0, 1.0, False),
    "random_order_prob_max": (0.0, 1.0, False), "random_max_size": (1, 10_000, True),
    "random_max_offset": (1, 1_000, True),
    "position_cap": (1, 10_000, True), "quote_size": (1, 10_000, True),
    "max_market_order": (1, 20_000, True), "risk_max": (0.0, 1.0, False),
    "target_prob": (0.0, 1.0, False), "target_max": (0, 10_000, True),
    "target_penalty": (0.0, 1e3, False), "deadline_min_frac": (1e-6, 1.0, False),
    "capital_mult": (0.01, 100.0, False),
}  # fmt: skip
#: The settings of the research market's list that a later step of the research layer owns.
LATER = ("tick_size", "episode_len")


class Drawn(NamedTuple):
    """One episode's draw: the drawn settings (only those with a range), each agent's capital multiple and position cap."""

    values: Dict[str, jax.Array]
    capital: jax.Array  # float32 [n]
    cap: jax.Array  # int32 [n]
    fee_mult: jax.Array  # float32 [n]: each agent's fee tier (1 for everyone with no spread)
    pro_rata: jax.Array  # int32: 1 if this episode matches pro-rata
    seat_cap: jax.Array  # int32 [n + random seats]: every seat's position cap (the agents first)
    seat_fee_mult: jax.Array  # float32 [n + random seats]


def parse(ranges) -> Tuple[Tuple[str, float, float], ...]:
    """The ranges as a sorted tuple of `(name, low, high)`, each refused by name if it is a setting of a later step, unknown, repeated,
    not `[low, high]`, outside the setting's bounds, or not whole numbers where the setting is."""
    if ranges is None:
        return ()
    if not isinstance(ranges, dict):
        raise ValueError(f"research.ranges must be a dict of name: [low, high]; got {ranges!r}")
    out = []
    for name, span in ranges.items():
        if name in LATER:
            raise NotImplementedError(
                f"research.ranges.{name}: not built yet (the tick size, the episode length and random seats are later steps of Phase 7)"
            )
        if name not in BOUNDS:
            raise ValueError(f"unknown research range {name!r}; valid: {sorted(BOUNDS)}")
        if not (isinstance(span, (list, tuple)) and len(span) == 2):
            raise ValueError(f"research.ranges.{name} must be [low, high]; got {span!r}")
        low, high = span
        lo_b, hi_b, whole = BOUNDS[name]
        ok = all(not isinstance(v, bool) and isinstance(v, (int, float)) for v in (low, high))
        ok = ok and lo_b <= low <= high <= hi_b
        if ok and whole:
            ok = low == int(low) and high == int(high)
        if not ok:
            raise ValueError(
                f"research.ranges.{name}=[{low}, {high}] is out of range: [low, high] inside [{lo_b}, {hi_b}]"
                + (", whole numbers" if whole else "")
            )
        out.append((name, float(low), float(high)))
    return tuple(sorted(out))


def draw(base: dict, ranges, key, n_agents: int, n_seats=None) -> Drawn:
    """An episode's settings from its (research) key. `base` maps each setting the overlays use to its configured value; a setting with
    a range is drawn, the rest are not in the result. Capital and fee tiers are drawn for `n_seats` seats (the agents, then random seats; default the
    agents) and the agents' are the first `n_agents`."""
    n_seats = n_agents if n_seats is None else n_seats
    span = {name: (lo, hi) for name, lo, hi in ranges}
    keys = dict(zip(NAMES, jax.random.split(key, len(NAMES) + 3)))
    k_extra = jax.random.split(jax.random.fold_in(key, 7), 3)
    values = {}
    for name, (lo, hi) in span.items():
        if name == "capital_mult":
            continue
        if BOUNDS[name][2]:
            # 32-bit, as the research market draws it (the 64-bit draw is a different stream)
            values[name] = jax.random.randint(keys[name], (), int(lo), int(hi) + 1, dtype=jnp.int32)
        else:
            values[name] = jax.random.uniform(keys[name], (), _F, lo, hi)
    if "capital_mult" in span:
        lo, hi = span["capital_mult"]
        capital = jax.random.uniform(k_extra[0], (n_seats,), _F, lo, hi)
    else:
        capital = jnp.full((n_seats,), base["capital_mult"], _F)
    cap_ep = (
        values["position_cap"]
        if "position_cap" in values
        else jnp.asarray(base["position_cap"], jnp.int32)
    )
    cap = jnp.maximum(jnp.round(cap_ep * capital), 1).astype(jnp.int32)
    spread = (
        values["fee_tier_spread"]
        if "fee_tier_spread" in values
        else jnp.asarray(base["fee_tier_spread"], _F)
    )
    fee_mult = 1.0 + jax.random.uniform(k_extra[1], (n_seats,), _F, -1.0, 1.0) * spread
    pro_p = (
        values["pro_rata_prob"]
        if "pro_rata_prob" in values
        else jnp.asarray(base["pro_rata_prob"], _F)
    )
    pro_rata = (jax.random.uniform(k_extra[2], (), _F) < pro_p).astype(jnp.int32)
    return Drawn(
        values, capital[:n_agents], cap[:n_agents], fee_mult[:n_agents], pro_rata, cap, fee_mult
    )


def fee_bps(base: dict, drawn: Drawn):
    """The episode's maker and taker fee in basis points (before each agent's tier): drawn if ranged, else the configured one."""
    maker = (
        drawn.values["maker_fee_bps"]
        if "maker_fee_bps" in drawn.values
        else jnp.asarray(base["maker_fee_bps"], _F)
    )
    taker = (
        drawn.values["taker_fee_bps"]
        if "taker_fee_bps" in drawn.values
        else jnp.asarray(base["taker_fee_bps"], _F)
    )
    return maker, taker


def rate_units(base: dict, drawn: Drawn, market, rate_decimals: int):
    """Every seat's maker and taker fee rate in the ledger's units (`money.rate_to_units`), tier included, as int64 `[n + random seats]`."""
    maker, taker = fee_bps({**base, "maker_fee_bps": market[0], "taker_fee_bps": market[1]}, drawn)
    scale = jnp.float64(10**rate_decimals)
    tier = drawn.seat_fee_mult.astype(jnp.float64)  # every seat's, the agents first
    return (
        jnp.rint(maker.astype(jnp.float64) * tier * scale).astype(jnp.int64),
        jnp.rint(taker.astype(jnp.float64) * tier * scale).astype(jnp.int64),
    )


#: The observation channels the episode's market adds (7f), in order.
CHANNELS = ("time_left", "maker_fee", "taker_fee", "capital", "cap_share", "tick", "pro_rata")


def block(base: dict, drawn: Drawn, elapsed, horizon, market) -> jax.Array:
    """The channels `[n, 7]` (`CHANNELS`): the share of the episode left, each agent's fees in percent (its tier included), its capital,
    its cap as a share of the base cap, the tick size and whether this episode matches pro-rata. `market` is the exchange's
    `(maker_fee_bps, taker_fee_bps, tick, pro_rata)` as configured; the drawn fees and matching replace the configured ones. Scaled as the
    research market scales them."""
    n = drawn.cap.shape[0]
    total = jnp.asarray(horizon, jnp.int32).astype(_F)
    left = jnp.full((n,), (total - jnp.asarray(elapsed, jnp.int32)) / total)
    maker, taker = fee_bps({**base, "maker_fee_bps": market[0], "taker_fee_bps": market[1]}, drawn)
    pro_rata = drawn.pro_rata.astype(_F) if base["pro_rata_ranged"] else _F(market[3])
    col = lambda v: jnp.full((n,), v, _F)  # noqa: E731
    return jnp.stack(
        [
            left,
            maker * drawn.fee_mult / 100.0,
            taker * drawn.fee_mult / 100.0,
            drawn.capital,
            drawn.cap.astype(_F) / _F(base["position_cap"]),
            col(market[2]),
            col(pro_rata),
        ],
        axis=1,
    )
