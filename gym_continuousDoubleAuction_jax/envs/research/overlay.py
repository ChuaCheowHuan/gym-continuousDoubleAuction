"""The research overlay on the exchange: its config key and its state (Phase 7).

`research` in an env config switches overlays on, like `exogenous`; absent (the default) there is no overlay, no
extra state and no extra observation channel, and the exchange is gym-CDA's exactly. The keys:

    research = {
        "value":   {...},   # the hidden value's settings (7a), any of `value.BOUNDS`; the value runs whenever
                            # `research` is given at all
        "signals": {...},   # present (even empty) switches signals on (7b): any of `signals.BOUNDS`
        "need":    {...},   # present (even empty) switches need traits on (7c): any of `need.BOUNDS` and target_bins
        "reward":  {...},   # present (even empty) replaces the exchange's reward by the research market's profit (7d)
        "action":  {...},   # present (even empty) replaces the exchange's five-head action by the three-head one (7e)
    }

Each lays its settings over `tunable_constants.json` -> `jax_research`. With signals or need on, each agent's
observation has four more channels each (`signals.CHANNELS`, `need.CHANNELS`, in that order) placed before the
action mask, which must stay last. With reward on, the reward is the profit at the hidden value (`reward.profit`) instead of the exchange's six terms.
With need on, the reward loses the need penalties (`reward_terms`).
"""

from typing import Any, Mapping, NamedTuple, Optional

import jax
import jax.numpy as jnp

from . import action as ra
from . import need as nd
from . import reward as rw
from . import signals as sg
from . import value as rv

KEYS = ("value", "signals", "need", "reward", "action")


class ResearchConfig(NamedTuple):
    enabled: bool = False
    value: Optional[rv.ValueConfig] = None
    signals: Optional[sg.SignalConfig] = None
    need: Optional[nd.NeedConfig] = None
    reward: Optional[rw.RewardConfig] = None
    action: Optional[ra.ActionConfig] = None

    @property
    def overlays(self) -> tuple:
        """The names of the overlays that change the layout (observation channels, in channel order, then the action), for
        the layout stamp."""
        return tuple(
            n
            for n, c in (("signals", self.signals), ("need", self.need), ("action", self.action))
            if c is not None
        )

    @property
    def obs_width(self) -> int:
        """Extra observation channels per agent."""
        return (len(sg.CHANNELS) if self.signals is not None else 0) + (
            len(nd.CHANNELS) if self.need is not None else 0
        )


OFF = ResearchConfig()


class ResState(NamedTuple):
    """The overlay's state: the hidden value, each agent's signal quality and current signal, and its need traits."""

    value: rv.ValueState
    quality: jax.Array  # int32 [n_agents]
    signal: jax.Array  # float32 [n_agents]
    traits: Optional[nd.Traits] = None  # with need on
    nav: Optional[jax.Array] = (
        None  # int64 [n_agents]: each agent's NAV at the value after the last step, with reward on
    )
    last: Optional[jax.Array] = (
        None  # int32: the last trade price in ticks as the research market keeps it (the order's VWAP), with action on
    )


def from_config(override: Optional[Mapping[str, Any]]) -> ResearchConfig:
    """The overlay config from an env config's `research` key; None or absent is no overlay. A key that is not an
    overlay, or a setting an overlay does not have, is refused by name."""
    if override is None:
        return OFF
    if not isinstance(override, Mapping):
        raise ValueError(f"research must be a dict of overlays {KEYS}; got {override!r}")
    unknown = set(override) - set(KEYS)
    if unknown:
        raise ValueError(f"unknown research overlays {sorted(unknown)}; valid: {list(KEYS)}")
    value = override.get("value")
    if value is not None and not isinstance(value, Mapping):
        raise ValueError(f"research.value must be a dict of settings; got {value!r}")
    signals = override.get("signals")
    if signals is not None and not isinstance(signals, Mapping):
        raise ValueError(f"research.signals must be a dict of settings; got {signals!r}")
    need = override.get("need")
    if need is not None and not isinstance(need, Mapping):
        raise ValueError(f"research.need must be a dict of settings; got {need!r}")
    reward = override.get("reward")
    if reward is not None and not isinstance(reward, Mapping):
        raise ValueError(f"research.reward must be a dict of settings; got {reward!r}")
    action = override.get("action")
    if action is not None and not isinstance(action, Mapping):
        raise ValueError(f"research.action must be a dict of settings; got {action!r}")
    cfg = ResearchConfig(
        enabled=True,
        value=rv.from_config(**dict(value or {})),
        signals=None if signals is None else sg.from_config(**dict(signals)),
        need=None if need is None else nd.from_config(**dict(need)),
        reward=None if reward is None else rw.from_config(**dict(reward)),
        action=None if action is None else ra.from_config(**dict(action)),
    )
    if cfg.need is not None and cfg.action is not None:  # both draw targets from the same grid
        for name in ("position_cap", "target_bins"):
            if getattr(cfg.need, name) != getattr(cfg.action, name):
                raise ValueError(
                    f"research.need.{name} ({getattr(cfg.need, name)}) and research.action.{name} "
                    f"({getattr(cfg.action, name)}) must be equal: a target is a position of the action's grid"
                )
    return cfg


def reset(cfg: ResearchConfig, key, start_price, n_agents: int, horizon=0, nav=None) -> ResState:
    """The overlay at an episode's start: the value at the opening price, the qualities and the first signals (the
    reset key split eleven ways, qualities from split 0 and the noise from split 6, as the research market does)."""
    state = rv.reset(start_price)
    traits = None if cfg.need is None else nd.draw_traits(cfg.need, key, n_agents, horizon)
    nav0 = None if cfg.reward is None else jnp.asarray(nav)
    last = None if cfg.action is None else jnp.rint(jnp.asarray(start_price)).astype(jnp.int32)
    if cfg.signals is None:
        return ResState(
            state,
            jnp.zeros(n_agents, jnp.int32),
            jnp.zeros(n_agents, jnp.float32),
            traits,
            nav0,
            last,
        )
    k = jax.random.split(key, 11)
    quality = sg.draw_quality(cfg.signals, k[0], n_agents)
    return ResState(
        state, quality, sg.signal(cfg.signals, k[6], state.value, quality), traits, nav0, last
    )


def advance(cfg: ResearchConfig, state: ResState, key) -> ResState:
    """One step: the value moves and the signals refresh from it, both from the step's research key."""
    value = rv.advance(cfg.value, state.value, rv.draw(key))
    if cfg.signals is None:
        return state._replace(value=value)
    return state._replace(
        value=value, signal=sg.draw_signal(cfg.signals, key, value.value, state.quality)
    )


def observation_block(cfg: ResearchConfig, state: ResState, reference, elapsed=0, horizon=0):
    """The agents' extra observation channels `[n_agents, obs_width]` (signals, then need), or None with neither on.
    `elapsed` and `horizon` are the episode's step count and length, which the need channels read."""
    parts = []
    if cfg.signals is not None:
        parts.append(sg.block(cfg.signals, state.signal, state.quality, reference))
    if cfg.need is not None:
        parts.append(nd.block(cfg.need, state.traits, elapsed, horizon))
    return jnp.concatenate(parts, axis=1) if parts else None


def reward_terms(cfg: ResearchConfig, state: ResState, position, step):
    """The need penalties of the step just taken, `(risk_term, deadline_term)` per agent, or None with need off.
    `position` is each agent's position after the step and `step` the step count after it. The reward loses
    `(x - risk_term) - deadline_term`, in that order (the research market's)."""
    if cfg.need is None:
        return None
    return nd.risk_term(state.traits, position), nd.deadline_term(
        cfg.need, state.traits, position, step
    )
