"""Settlement at the hidden value (7d): the research market's reward, as in `cda_selfplay`'s market.

In the research market a position settles at the hidden value, not at a market price: an agent's NAV is its cash plus its
position times the value, and a step's profit is `reward_scale x` the change in that NAV. The change from one step to the next
includes the value's own move, so an agent long into a rising value is paid for it; cash moves only between agents and to
fees, so profit plus fees sums to zero over the agents.

The exchange already settles a position at a given value (`terminal_value.settlement_nav`, used for its `settlement`
terminal valuation); this applies it every step. The NAV change is exact in the ledger's integer units and only then scaled,
so this is `float64`, not the research market's `float32` accumulation of the same thing (register entry 59).
"""

from typing import NamedTuple

import jax.numpy as jnp

from ... import config_loader
from ..account import money

_F = jnp.float64


class RewardConfig(NamedTuple):
    reward_scale: float


def from_config(**override) -> RewardConfig:
    """The setting of `tunable_constants.json` -> `jax_research`, which an argument overrides; it must be a positive
    number (as `cda_selfplay` requires), and a key that is not a setting is refused by name."""
    values = {"reward_scale": config_loader.constants("jax_research")["reward_scale"]}
    unknown = set(override) - set(values)
    if unknown:
        raise ValueError(
            f"unknown research reward settings {sorted(unknown)}; valid: {sorted(values)}"
        )
    values.update(override)
    v = values["reward_scale"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
        raise ValueError(f"research.reward_scale must be a number > 0; got {v!r}")
    return RewardConfig(float(v))


def profit(cfg: RewardConfig, nav_after, nav_before) -> jnp.ndarray:
    """A step's profit per agent: `reward_scale x (NAV after - NAV before)`, both at the value, in money units in and
    tick-contracts out."""
    change = (jnp.asarray(nav_after) - jnp.asarray(nav_before)).astype(_F) / money.UNIT
    return change * cfg.reward_scale
