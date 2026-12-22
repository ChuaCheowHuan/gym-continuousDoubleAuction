"""The research overlay on the exchange: its config key and its state (Phase 7).

`research` in an env config switches overlays on, like `exogenous`; absent (the default) there is no overlay, no
extra state and no extra observation channel, and the exchange is gym-CDA's exactly. The keys:

    research = {
        "value":   {...},   # the hidden value's settings (7a), any of `value.BOUNDS`; the value runs whenever
                            # `research` is given at all
        "signals": {...},   # present (even empty) switches signals on (7b): any of `signals.BOUNDS`
    }

Both lay their settings over `tunable_constants.json` -> `jax_research`. With signals on, each agent's
observation has four more channels (`signals.CHANNELS`) placed before the action mask, which must stay last.
"""

from typing import Any, Mapping, NamedTuple, Optional

import jax
import jax.numpy as jnp

from . import signals as sg
from . import value as rv

KEYS = ("value", "signals")


class ResearchConfig(NamedTuple):
    enabled: bool = False
    value: Optional[rv.ValueConfig] = None
    signals: Optional[sg.SignalConfig] = None

    @property
    def signal_width(self) -> int:
        """Extra observation channels per agent."""
        return len(sg.CHANNELS) if self.signals is not None else 0

    @property
    def overlays(self) -> tuple:
        """The names of the overlays on, for the layout stamp."""
        return ("signals",) if self.signals is not None else ()


OFF = ResearchConfig()


class ResState(NamedTuple):
    """The overlay's state: the hidden value, and each agent's signal quality and current signal."""

    value: rv.ValueState
    quality: jax.Array  # int32 [n_agents]
    signal: jax.Array  # float32 [n_agents]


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
    return ResearchConfig(
        enabled=True,
        value=rv.from_config(**dict(value or {})),
        signals=None if signals is None else sg.from_config(**dict(signals)),
    )


def reset(cfg: ResearchConfig, key, start_price, n_agents: int) -> ResState:
    """The overlay at an episode's start: the value at the opening price, the qualities and the first signals (the
    reset key split eleven ways, qualities from split 0 and the noise from split 6, as the research market does)."""
    state = rv.reset(start_price)
    if cfg.signals is None:
        return ResState(state, jnp.zeros(n_agents, jnp.int32), jnp.zeros(n_agents, jnp.float32))
    k = jax.random.split(key, 11)
    quality = sg.draw_quality(cfg.signals, k[0], n_agents)
    return ResState(state, quality, sg.signal(cfg.signals, k[6], state.value, quality))


def advance(cfg: ResearchConfig, state: ResState, key) -> ResState:
    """One step: the value moves and the signals refresh from it, both from the step's research key."""
    value = rv.advance(cfg.value, state.value, rv.draw(key))
    if cfg.signals is None:
        return state._replace(value=value)
    return state._replace(
        value=value, signal=sg.draw_signal(cfg.signals, key, value.value, state.quality)
    )


def observation_block(cfg: ResearchConfig, state: ResState, reference):
    """The agents' extra observation channels `[n_agents, signal_width]`, or None with signals off."""
    if cfg.signals is None:
        return None
    return sg.block(cfg.signals, state.signal, state.quality, reference)
