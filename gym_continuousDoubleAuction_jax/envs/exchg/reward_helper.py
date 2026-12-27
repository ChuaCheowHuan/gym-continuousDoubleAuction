"""The reward: the counterpart of gym-CDA's `envs/exchg/reward_helper.py` (`RewardModel`).

Every NAV-derived quantity is a fraction of the trader's starting NAV. The reward is the sum of
six signed terms, added left to right in the order gym-CDA's dict holds them, so the logged split
and the reward are the same arithmetic: the change in NAV (weighted by `loss_multiplier` when it
is negative), minus a charge per order placed, minus a charge per trade, minus the coefficient
times the signed change in drawdown, plus a bonus per passive fill, minus a charge per modify or
cancel that found nothing. The drawdown level a step ends at is what the next step measures its
change from, so the caller carries it (gym-CDA keeps it on the account).
"""

import math
from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader

_F = jnp.float64
TERMS = (
    "nav_term", "order_penalty", "trade_penalty", "drawdown_penalty", "passive_bonus",
    "dead_action_penalty",
)  # fmt: skip


class RewardConfig(NamedTuple):
    order_penalty: float
    trade_penalty: float
    drawdown_penalty: float
    passive_bonus: float
    loss_multiplier: float
    dead_action_penalty: float


def from_config(**override) -> RewardConfig:
    """The coefficients from `config/`, as gym-CDA's `RewardModel` reads them."""
    values = {k: float(config_loader.env_default(k)) for k in RewardConfig._fields}
    unknown = set(override) - set(values)
    if unknown:
        raise ValueError(f"unknown reward coefficients {sorted(unknown)}")
    values.update({k: float(v) for k, v in override.items()})
    for k, v in values.items():
        if not math.isfinite(v):
            raise ValueError(f"{k} must be a finite number; got {v!r}")
    return RewardConfig(**values)


class Reward(NamedTuple):
    reward: jax.Array  # float64 [n]
    terms: jax.Array  # float64 [n, 6], in `TERMS` order
    drawdown: jax.Array  # int64 [n], the drawdown level to carry to the next step


def set_reward(cfg: RewardConfig, accs, drawdown_prev, nav=None, prev=None) -> Reward:
    """gym-CDA's `RewardModel.set_reward` for every trader at once.

    `drawdown_prev` is the level the last call returned (zero at a reset), in money units. `nav`
    is the NAV this step's change ends at when not the account's marked NAV (the terminal value),
    `prev` the one it starts from when not the account's previous marked NAV; both in money units.
    """
    scale = accs.init_nav.astype(_F)
    end_nav = accs.nav if nav is None else nav
    start_nav = accs.prev_nav if prev is None else prev
    nav_change = (end_nav - start_nav).astype(_F) / scale
    nav_term = nav_change * jnp.where(nav_change < 0, cfg.loss_multiplier, 1.0)
    current = jnp.maximum(0, accs.max_nav - accs.nav)
    drawdown_change = (current - drawdown_prev).astype(_F) / scale
    terms = jnp.stack(
        [
            nav_term,
            -(cfg.order_penalty * accs.order_step_placed.astype(_F)),
            -(cfg.trade_penalty * accs.num_trades_step.astype(_F)),
            -(cfg.drawdown_penalty * drawdown_change),
            cfg.passive_bonus * accs.num_passive_fills_step.astype(_F),
            -(cfg.dead_action_penalty * accs.num_unmatched_step.astype(_F)),
        ],
        axis=1,
    )
    reward = jnp.zeros_like(nav_term)
    for i in range(terms.shape[1]):  # left to right, as gym-CDA, not a compensated sum
        reward = reward + terms[:, i]
    return Reward(reward, terms, current)
