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
        "ranges":  {name: [low, high]},  # settings drawn afresh each episode (7f), for the overlays in use
        "seats":   {...},   # present (even empty) adds random seats and lets seats sit out (7f-iii): any of `seats.BOUNDS`
        "told":    {},      # present (empty: no settings) tells seat 0 the value and gives it no need, at every reset (K1; needs "signals", "need", "action")
        "instruments": {},  # present (empty: it has no settings) records the episode for `train/instruments.py` (7g-ii); needs "action"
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
from . import episode
from . import need as nd
from . import record as rc
from . import reward as rw
from . import seats as st
from . import signals as sg
from . import value as rv
from ... import config_loader

KEYS = ("value", "signals", "need", "reward", "action", "ranges", "seats", "instruments", "told")

#: The overlay each rangeable setting belongs to (a range needs its overlay on).
OWNER = {
    **{
        n: "value"
        for n in ("value_step_sd", "jump_prob", "jump_sd", "regime_switch_prob", "regime_high_mult")
    },
    **{n: "signals" for n in ("signal_p_none", "signal_p_high", "signal_sd_low", "signal_sd_high")},
    **{
        n: "need"
        for n in ("risk_max", "target_prob", "target_max", "target_penalty", "deadline_min_frac")
    },
    **{n: "action" for n in ("quote_size", "max_market_order")},
    "position_cap": "need or action",
    "capital_mult": "need or action",
    **{
        n: "value" for n in ("maker_fee_bps", "taker_fee_bps", "fee_tier_spread", "pro_rata_prob")
    },  # on the exchange itself
    **{n: "seats" for n in ("random_order_prob_max", "random_max_size", "random_max_offset")},
}


class ResearchConfig(NamedTuple):
    enabled: bool = False
    value: Optional[rv.ValueConfig] = None
    signals: Optional[sg.SignalConfig] = None
    need: Optional[nd.NeedConfig] = None
    reward: Optional[rw.RewardConfig] = None
    action: Optional[ra.ActionConfig] = None
    ranges: tuple = ()  # ((name, low, high), ...): the settings drawn per episode
    seats: Optional[st.SeatsConfig] = None
    instruments: bool = False
    told: bool = False

    @property
    def n_random(self) -> int:
        """Random seats (accounts after the agents)."""
        return 0 if self.seats is None else self.seats.random_seats

    @property
    def overlays(self) -> tuple:
        """The names of the overlays that change the layout (observation channels, in channel order, then the action), for
        the layout stamp."""
        return tuple(
            n
            for n, c in (
                ("signals", self.signals),
                ("need", self.need),
                ("episode", self.ranges or None),
                ("action", self.action),
            )
            if c is not None
        )

    @property
    def obs_width(self) -> int:
        """Extra observation channels per agent."""
        return (
            (len(sg.CHANNELS) if self.signals is not None else 0)
            + (len(nd.CHANNELS) if self.need is not None else 0)
            + (len(episode.CHANNELS) if self.ranges else 0)
        )

    def base_settings(self) -> dict:
        """The configured values of the settings every agent's cap and capital are drawn from."""
        group = config_loader.constants("jax_research")
        cap = (
            self.need.position_cap
            if self.need
            else self.action.position_cap
            if self.action
            else group["position_cap"]
        )
        return {
            "position_cap": cap,
            "capital_mult": group["capital_mult"],
            "fee_tier_spread": group["fee_tier_spread"],
            "pro_rata_prob": group["pro_rata_prob"],
            "pro_rata_ranged": any(n == "pro_rata_prob" for n, _, _ in self.ranges),
        }

    def fees_ranged(self) -> bool:
        """Whether this run draws its fee rates (or tiers) per episode, so the accounts' rates are set at each reset."""
        return any(
            n in ("maker_fee_bps", "taker_fee_bps", "fee_tier_spread") for n, _, _ in self.ranges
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
    ep: Optional[episode.Drawn] = None  # this episode's drawn settings, with ranges on
    active: Optional[jax.Array] = (
        None  # bool [agents + random seats]: who takes part this episode, with seats on
    )
    rate: Optional[jax.Array] = (
        None  # float32: the chance a random seat acts on a step this episode, with seats on
    )
    rec: Optional[rc.Record] = None  # the episode's record, with instruments on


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
    ranges = episode.parse(override.get("ranges"))
    seats = override.get("seats")
    if seats is not None and not isinstance(seats, Mapping):
        raise ValueError(f"research.seats must be a dict of settings; got {seats!r}")
    instruments = override.get("instruments")
    if instruments is not None and (not isinstance(instruments, Mapping) or instruments):
        raise ValueError(
            f"research.instruments takes no settings (an empty dict); got {instruments!r}"
        )
    if instruments is not None and override.get("action") is None:
        raise ValueError(
            "research.instruments needs the action overlay (the record follows its turn)"
        )
    told = override.get("told")
    if told is not None and (not isinstance(told, Mapping) or told):
        raise ValueError(f"research.told takes no settings (an empty dict); got {told!r}")
    if told is not None:
        for needed in ("signals", "need", "action"):
            if override.get(needed) is None:
                raise ValueError(f"research.told needs the {needed} overlay")
    cfg = ResearchConfig(
        enabled=True,
        value=rv.from_config(**dict(value or {})),
        signals=None if signals is None else sg.from_config(**dict(signals)),
        need=None if need is None else nd.from_config(**dict(need)),
        reward=None if reward is None else rw.from_config(**dict(reward)),
        action=None if action is None else ra.from_config(**dict(action)),
        ranges=ranges,
        seats=None if seats is None else st.from_config(**dict(seats)),
        instruments=instruments is not None,
        told=told is not None,
    )
    _check_ranges(cfg)
    if cfg.need is not None and cfg.action is not None:  # both draw targets from the same grid
        for name in ("position_cap", "target_bins"):
            if getattr(cfg.need, name) != getattr(cfg.action, name):
                raise ValueError(
                    f"research.need.{name} ({getattr(cfg.need, name)}) and research.action.{name} "
                    f"({getattr(cfg.action, name)}) must be equal: a target is a position of the action's grid"
                )
    return cfg


def _check_ranges(cfg: ResearchConfig) -> None:
    """Each ranged setting's overlay must be on, and a range may not lift a cap above the configured one."""
    on = {
        "value": True,
        "signals": cfg.signals is not None,
        "need": cfg.need is not None,
        "action": cfg.action is not None,
        "seats": cfg.seats is not None,
    }
    for name, _low, _high in cfg.ranges:
        owner = OWNER[name]
        if not any(on[o] for o in owner.split(" or ")):
            raise ValueError(f"research.ranges.{name} needs the {owner} overlay")
    base = cfg.base_settings()
    for name, low, high in cfg.ranges:
        if name == "position_cap" and high > base["position_cap"]:
            raise ValueError(
                f"research.ranges.position_cap=[{low}, {high}] must stay within the configured position_cap ({base['position_cap']})"
            )


def effective(cfg: ResearchConfig, drawn) -> ResearchConfig:
    """`cfg` with this episode's drawn settings in place of the configured ones (`drawn` is `ResState.ep`; None changes nothing). The cap
    is per agent (an array)."""
    if drawn is None:
        return cfg
    v = drawn.values

    def lay(sub, names):
        return None if sub is None else sub._replace(**{n: v[n] for n in names if n in v})

    need = lay(
        cfg.need, ("risk_max", "target_prob", "target_max", "target_penalty", "deadline_min_frac")
    )
    action = lay(cfg.action, ("quote_size", "max_market_order"))
    return cfg._replace(
        value=lay(cfg.value, tuple(rv.BOUNDS)),
        signals=lay(cfg.signals, tuple(sg.BOUNDS)),
        need=None if need is None else need._replace(position_cap=drawn.cap),
        action=None if action is None else action._replace(position_cap=drawn.cap),
    )


def seat_settings(cfg: ResearchConfig, drawn):
    """The random seats' settings this episode as `(order_prob_max, max_size, max_offset)`: drawn if ranged, else configured."""
    s = cfg.seats
    assert s is not None, "seat_settings needs research.seats"
    v = {} if drawn is None else drawn.values
    return (
        v.get("random_order_prob_max", s.random_order_prob_max),
        v.get("random_max_size", s.random_max_size),
        v.get("random_max_offset", s.random_max_offset),
    )


def reset(
    cfg: ResearchConfig, key, start_price, n_agents: int, horizon=0, nav=None, max_steps=0
) -> ResState:
    """The overlay at an episode's start: this episode's drawn settings (split 9 of the reset key split eleven ways), the value at the
    opening price, the qualities and first signals (splits 0 and 6), the need traits (splits 1 to 4) and, with seats, the random seats' rate
    (split 5) and who takes part (split 8), as the research market does."""
    k = jax.random.split(key, 11)
    seats = n_agents + cfg.n_random
    drawn = (
        episode.draw(cfg.base_settings(), cfg.ranges, k[9], n_agents, seats) if cfg.ranges else None
    )
    eff = effective(cfg, drawn)
    state = rv.reset(start_price)
    traits = None
    if cfg.need is not None:
        assert eff.need is not None  # `effective` keeps each sub-config's None
        traits = nd.draw_traits(
            eff.need, key, n_agents, horizon, None if drawn is None else drawn.cap
        )
    nav0 = None if cfg.reward is None else jnp.asarray(nav)
    last = None if cfg.action is None else jnp.rint(jnp.asarray(start_price)).astype(jnp.int32)
    quality = jnp.zeros(n_agents, jnp.int32)
    signal = jnp.zeros(n_agents, jnp.float32)
    if cfg.signals is not None:
        assert eff.signals is not None
        quality = sg.draw_quality(eff.signals, k[0], n_agents)
        signal = sg.signal(eff.signals, k[6], state.value, quality)
    active = rate = None
    if cfg.seats is not None:
        active = st.draw_active(cfg.seats, k[8], n_agents)
        rate = st.draw_rate(cfg.seats, k[5], seat_settings(cfg, drawn)[0])
    rec = rc.empty(n_agents + cfg.n_random, n_agents, max_steps) if cfg.instruments else None
    return ResState(state, quality, signal, traits, nav0, last, drawn, active, rate, rec)


def advance(cfg: ResearchConfig, state: ResState, key) -> ResState:
    """One step: the value moves and the signals refresh from it, both from the step's research key and with the episode's settings."""
    eff = effective(cfg, state.ep)
    assert eff.value is not None, "an enabled research overlay has a value process"
    value = rv.advance(eff.value, state.value, rv.draw(key))
    if cfg.signals is None:
        return state._replace(value=value)
    assert eff.signals is not None
    return state._replace(
        value=value, signal=sg.draw_signal(eff.signals, key, value.value, state.quality)
    )


def observation_block(
    cfg: ResearchConfig, state: ResState, reference, elapsed=0, horizon=0, market=None
):
    """The agents' extra observation channels `[n_agents, obs_width]` (signals, need, then the episode's market), or None with none
    on. The channels scale by the *configured* settings (as the research market's observation does), not the drawn ones. `elapsed` and
    `horizon` are the episode's step count and length; `market` is `(maker_fee_bps, taker_fee_bps, tick, pro_rata)` for the episode channels."""
    parts = []
    drawn = state.ep
    if cfg.signals is not None:
        parts.append(sg.block(cfg.signals, state.signal, state.quality, reference))
    if cfg.need is not None:
        assert state.traits is not None  # drawn at reset whenever need is on
        parts.append(
            nd.block(cfg.need, state.traits, elapsed, horizon, None if drawn is None else drawn.cap)
        )
    if cfg.ranges:
        assert drawn is not None  # reset draws the episode's settings whenever ranges are set
        parts.append(episode.block(cfg.base_settings(), drawn, elapsed, horizon, market))
    return jnp.concatenate(parts, axis=1) if parts else None


def matching_rule(cfg: ResearchConfig, state, static_rule):
    """The matching rule of this episode: pro-rata or first-in first-out as the episode's draw says if `pro_rata_prob` has a range, else
    the exchange's configured rule."""
    if state is None or state.ep is None or not cfg.base_settings()["pro_rata_ranged"]:
        return static_rule
    return jnp.where(state.ep.pro_rata == 1, 1, 0)  # ob.PRO_RATA, ob.FIFO


def reward_terms(cfg: ResearchConfig, state: Optional[ResState], position, step):
    """The need penalties of the step just taken, `(risk_term, deadline_term)` per agent, or None with need off.
    `position` is each agent's position after the step and `step` the step count after it. The reward loses
    `(x - risk_term) - deadline_term`, in that order (the research market's); the penalty is the episode's."""
    if cfg.need is None:
        return None
    assert state is not None, "need is on, so the overlay's state is there"
    need = effective(cfg, state.ep).need
    assert need is not None and state.traits is not None  # need is on, so reset drew the traits
    return nd.risk_term(state.traits, position), nd.deadline_term(
        need, state.traits, position, step
    )
