"""The exchange: the counterpart of gym-CDA's `envs/exchg/exchg_helper.py` and the env's `step` and
`reset` (`continuousDoubleAuction_env.py`). It wires the pieces of Phase 3 together.

A step is: the agents' actions are decoded against the reference price of the book as it stands;
the background traders' fundamental moves, their quotes refresh and their takers' orders join the
agents'; the orders reach the book in a random order (each matching on arrival, or queued and
cleared together at one price under `step_clearing: "batch"`); every account is marked; the
liquidation engine closes out whoever is below the margin; the peak NAV is recorded; the book is
summarised into the next frame; and each live agent in turn gets its observation, reward,
bankruptcy check and info. The state is one `EnvState`, a step is a pure function of it, an action
and a step's random numbers, and so it runs under `jit` and `vmap`.

`step_core` takes the order the orders arrive in and the background traders' draws; `step` makes
both from a key. gym-CDA's own numpy streams cannot be reproduced (register entry 1), so the tests
give both sides the same order and draws.
"""

from typing import Any, NamedTuple, Optional, Union

import jax
import jax.numpy as jnp

from ... import config_loader
from ..account import account as ja
from ..account import money
from ..agent import trader as jt
from ..orderbook import orderbook as ob
from ..research import action as ra
from ..research import episode
from ..research import overlay as ro
from ..research import record as rc
from ..research import seats as rs
from ..research.told import told as told_edit
from ..research import reward as rw
from . import action_helper as ah
from . import done_helper as dh
from . import exogenous as ex
from . import info_helper as ih
from . import liquidation_helper as lh
from . import reward_helper as rh
from . import state_helper as sh
from . import tape as tp
from . import terminal_value as tv

_F = jnp.float64
_I = jnp.int32
_L = jnp.int64
RULES = {"fifo": ob.FIFO, "pro_rata": ob.PRO_RATA}

#: The keys `market_variety` may redraw at reset, in gym-CDA's `EnvSettings.MARKET_VARIETY_KEYS` order less
#: `step_clearing`, which is a static branch of the compiled step and stays refused (issue #537, option A).
VARIETY_KEYS = ("matching_rule", "maker_fee_bps", "taker_fee_bps")


class ExchgConfig(NamedTuple):
    n_agents: int
    n_background: int
    book_capacity: int
    step_clearing: str
    matching_rule: int
    allow_multiple: bool
    tick: float
    init_cash: int  # money units
    maker_rate: int
    taker_rate: int
    taker_fee_bps: float
    margin_units: (
        int  # `initial_margin` x UNIT: what a trader seat posts per unit of notional (#512)
    )
    terminal_valuation: str
    terminal_haircut: float
    step_valuation: str
    liquidation_sharing: str
    initial_price_min: int
    initial_price_max: int
    max_step: int
    episode_length_mode: str
    max_step_min: int
    max_step_max: int
    action: ah.ActionConfig
    state: sh.StateConfig
    reward: rh.RewardConfig
    liquidation: lh.LiqConfig
    exogenous: ex.ExoConfig
    research: ro.ResearchConfig = ro.OFF
    maker_fee_bps: float = 0.0
    #: `market_variety` (issue #538): ((key, values), ...) in `VARIETY_KEYS` order, the rule as `RULES` values and
    #: the fees in basis points; () for a fixed market.
    variety: tuple = ()

    @property
    def n_traders(self):
        return self.n_agents + self.n_background

    @property
    def n_takers(self):
        return self.exogenous.n_informed + self.exogenous.n_noise if self.exogenous.enabled else 0

    @property
    def n_random(self):
        """Research random seats: accounts after the agents, each with a slot in the arrival order."""
        return self.research.n_random

    @property
    def n_slots(self):
        return self.n_agents + self.n_random + self.n_takers


def from_config(override=None, book_capacity=None) -> ExchgConfig:
    """The exchange's settings from `config/`, with `override` (an env config dict) laid over.
    Refuses what is not ported: a `market_variety` of `step_clearing`."""
    ov = dict(override or {})
    get = lambda k: ov.pop(k) if k in ov else config_loader.env_default(k)  # noqa: E731
    n_agents = int(get("num_of_agents"))
    market_variety = get("market_variety")
    exo_over = ov.pop("exogenous", {}) or {}
    research = ro.from_config(ov.pop("research", None))
    max_step_max = int(get("max_step_max"))
    max_step = int(get("max_step"))
    episode_length_mode = get("episode_length_mode")
    tick = float(get("tick_size"))
    exo = ex.from_config(exo_over, horizon=max_step_max, tick=tick)
    if research.seats is not None:
        if research.seats.learning_min is not None and research.seats.learning_min > n_agents:
            raise ValueError(
                f"research.seats.learning_min ({research.seats.learning_min}) must not exceed the agents ({n_agents})"
            )
        if exo.enabled:
            raise NotImplementedError(
                "research random seats and the exogenous market both add accounts after the agents; use one (register entry 63)"
            )
    maker_bps, taker_bps = get("maker_fee_bps"), get("taker_fee_bps")
    variety = _variety(market_variety, maker_bps, taker_bps)
    if variety and research.enabled:
        raise NotImplementedError(
            "market_variety with the research overlay: the research layer draws its own fees and matching (register entry 62)"
        )
    capacity = int(
        config_loader.constant("jax_exchange", "book_capacity")
        if book_capacity is None
        else book_capacity
    )
    quotes = 0
    if exo.enabled:
        quotes = 2 * exo.levels * exo.n_makers + 2 * exo.replay_levels * int(exo.has_replay)
    if capacity < 4 * n_agents + quotes:
        raise ValueError(
            f"book_capacity {capacity} is too small for {n_agents} agents and {quotes} background "
            f"quotes a side; it must be at least {4 * n_agents + quotes} (tunable_constants.json, "
            "jax_exchange.book_capacity)."
        )
    reward_kw = {k: ov.pop(k) for k in rh.RewardConfig._fields if k in ov}
    liq_kw = {
        k: ov.pop(k)
        for k in ("liquidation", "maintenance_margin", "liquidation_horizon", "mark_price_source")
        if k in ov
    }
    trade_history = ov.pop("trade_history", None)
    book_mode = ah.check_book_mode(get("book_mode"))
    cfg = ExchgConfig(
        n_agents=n_agents,
        n_background=exo.n_seats if exo.enabled else research.n_random,
        book_capacity=capacity,
        step_clearing=get("step_clearing"),
        matching_rule=RULES[get("matching_rule")],
        allow_multiple=bool(get("allow_multiple_orders_per_level")),
        tick=tick,
        init_cash=money.to_units(str(get("init_cash"))),
        maker_rate=money.rate_to_units(maker_bps),
        taker_rate=money.rate_to_units(taker_bps),
        taker_fee_bps=float(taker_bps),
        margin_units=money.margin_to_units(str(get("initial_margin"))),
        terminal_valuation=get("terminal_valuation"),
        terminal_haircut=float(get("terminal_haircut")),
        step_valuation=get("step_valuation"),
        liquidation_sharing=get("liquidation_sharing"),
        initial_price_min=int(get("initial_price_min")),
        initial_price_max=int(get("initial_price_max")),
        max_step=max_step,
        episode_length_mode=episode_length_mode,
        max_step_min=int(get("max_step_min")),
        max_step_max=max_step_max,
        action=ah.from_config(book_mode=book_mode),
        state=sh.from_config(
            book_mode=book_mode,
            trade_history=trade_history,
            time_left_horizon=max_step_max if episode_length_mode == "random" else max_step,
        ),
        reward=rh.from_config(**reward_kw),
        liquidation=lh.from_config(**liq_kw),
        exogenous=exo,
        research=research,
        maker_fee_bps=float(maker_bps),
        variety=variety,
    )
    if research.seats is not None and cfg.step_clearing == "batch":
        raise NotImplementedError(
            "a random seat's order is one sequential arrival, which batch clearing does not do (register entry 63)"
        )
    if research.base_settings()["pro_rata_ranged"] and cfg.step_clearing == "batch":
        raise NotImplementedError(
            "a pro-rata range draws the matching rule per episode, which batch clearing does not (register entry 62)"
        )
    if research.action is not None and cfg.step_clearing == "batch":
        raise NotImplementedError(
            "the three-head action runs an agent's whole turn as one arrival, which batch clearing does not do (register entry 60)"
        )
    if ov:
        raise NotImplementedError(
            f"override {sorted(ov)}: set it in config/ (not ported as an override)"
        )
    return cfg


def _variety(variety, maker_bps, taker_bps) -> tuple:
    """`market_variety` checked as gym-CDA's `EnvSettings._check_market_variety` checks it, as ((key, values), ...)."""
    if not isinstance(variety, dict):
        raise ValueError(
            f"market_variety must be a dict of lists (or {{}} for off); got {variety!r}."
        )
    if "step_clearing" in variety:
        raise NotImplementedError(
            "market_variety of step_clearing: the clearing mode is a static branch of the compiled step, so the JAX "
            "exchange keeps it fixed per run (issue #537, option A; register entry 43)"
        )
    unknown = sorted(set(variety) - set(VARIETY_KEYS))
    if unknown:
        raise ValueError(
            f"market_variety may only name {list(VARIETY_KEYS) + ['step_clearing']}, which can change between "
            f"episodes without changing the spaces; got {unknown}."
        )
    for key, values in variety.items():
        if not isinstance(values, list) or not values:
            raise ValueError(f"market_variety[{key!r}] must be a non-empty list; got {values!r}.")
    if not set(variety.get("matching_rule", [])) <= set(RULES):
        raise ValueError(
            f"market_variety['matching_rule'] may only hold {list(RULES)}; got {variety['matching_rule']!r}."
        )
    for maker in variety.get("maker_fee_bps", [maker_bps]):
        for taker in variety.get("taker_fee_bps", [taker_bps]):
            money.validate_fee_rates(maker, taker)
            (
                money.rate_to_units(maker),
                money.rate_to_units(taker),
            )  # refuses a rate finer than the scale
    out = []
    for key in VARIETY_KEYS:
        if key in variety:
            values = variety[key]
            out.append(
                (
                    key,
                    tuple(RULES[v] for v in values)
                    if key == "matching_rule"
                    else tuple(map(float, values)),
                )
            )
    return tuple(out)


class Market(NamedTuple):
    """The market an episode drew from `market_variety` (gym-CDA's reset info `market`)."""

    rule: jax.Array  # int32: `ob.FIFO` or `ob.PRO_RATA`
    maker_bps: jax.Array  # float64
    taker_bps: jax.Array  # float64
    maker_rate: jax.Array  # int64: `money.rate_to_units(maker_bps)`
    taker_rate: jax.Array  # int64


def configured_market(cfg: ExchgConfig) -> Market:
    """The market the config sets, as a `Market`."""
    return Market(
        _I(cfg.matching_rule),
        _F(cfg.maker_fee_bps),
        _F(cfg.taker_fee_bps),
        _L(cfg.maker_rate),
        _L(cfg.taker_rate),
    )


#: Folded into a reset key to make the market draw's key, so the exchange's own draws are the same with a variety on or off.
VARIETY_SALT = 0x3A7E


def draw_market(cfg: ExchgConfig, key) -> Market:
    """One value per listed `market_variety` key, uniform over its list, as gym-CDA's `_draw_market` draws them;
    a key not listed keeps its configured value. Each key has its own split, so listing one does not move another's draw."""
    m = configured_market(cfg)._asdict()
    keys = jax.random.split(key, len(VARIETY_KEYS))
    for name, values in cfg.variety:
        i = jax.random.randint(keys[VARIETY_KEYS.index(name)], (), 0, len(values))
        if name == "matching_rule":
            m["rule"] = jnp.asarray(values, _I)[i]
        else:
            side = name.split("_")[0]  # maker or taker
            m[f"{side}_bps"] = jnp.asarray(values, _F)[i]
            m[f"{side}_rate"] = jnp.asarray([money.rate_to_units(v) for v in values], _L)[i]
    return Market(**m)


class EnvState(NamedTuple):
    book: ob.Book
    accs: ja.Accounts
    liq: lh.Liq
    done: jax.Array  # bool [n_traders]: out of the episode (gym-CDA's `done_set`)
    obs: sh.ObsState
    exo: ex.ExoState
    tape: tp.Tape
    last_price: (
        jax.Array
    )  # float64, price units: where the market last traded, as of the last marking
    t_step: jax.Array  # int32
    horizon: jax.Array  # int32: this episode's length
    drawdown: jax.Array  # int64 [n_traders]: the drawdown level the next reward measures from
    step_nav: jax.Array  # int64 [n_agents]: `step_valuation: "liquidation"`'s previous value
    has_step_nav: jax.Array  # bool [n_agents]
    res: Optional[ro.ResState] = None  # None with no research overlay
    market: Optional[Market] = None  # drawn from `market_variety`; None with no variety (#538)


class StepOut(NamedTuple):
    obs: jax.Array  # float32 [n_agents, D]; zeros for an agent that is out
    reward: jax.Array  # float64 [n_agents]
    reported: jax.Array  # bool [n_agents]: the agent was live, so this row is a transition
    terminated: jax.Array  # bool [n_agents]: terminated on this step
    all_terminated: jax.Array  # bool
    all_truncated: jax.Array  # bool
    agents: jax.Array  # bool [n_agents]: the agents still active after the step
    info: ih.Info  # rows over all traders; the agents' rows are the ones reported
    fundamental: jax.Array  # float64: the hidden fundamental, 0 when there is none
    num_obs_clipped: jax.Array  # int32 [n_agents]


def obs_dim(cfg: ExchgConfig) -> int:
    return int(sh.bounds(cfg.state)[0].shape[0]) + cfg.research.obs_width


# --- accounts, marking -------------------------------------------------------------------------


def _accounts(cfg: ExchgConfig) -> ja.Accounts:
    """The seats' accounts, on `initial_margin` (issue #512), then the background traders', which
    stay fully funded."""
    cash = [cfg.init_cash] * (cfg.n_agents + cfg.n_random)
    if cfg.exogenous.enabled:
        agents = ja.reset(
            jnp.asarray(cash, _L),
            jnp.full(cfg.n_agents, cfg.maker_rate, _L),
            jnp.full(cfg.n_agents, cfg.taker_rate, _L),
            jnp.full(cfg.n_agents, cfg.margin_units, _L),
        )
        bg = ex.seat_accounts(cfg.exogenous, cfg.maker_rate, cfg.taker_rate)
        return jax.tree_util.tree_map(lambda a, b: jnp.concatenate([a, b]), agents, bg)
    return ja.reset(
        jnp.asarray(cash, _L),
        jnp.full(len(cash), cfg.maker_rate, _L),
        jnp.full(len(cash), cfg.taker_rate, _L),
        jnp.full(len(cash), cfg.margin_units, _L),
    )


def _mark_to_mkt(cfg, book, accs, tape, last_price):
    """gym-CDA's `mark_to_mkt`: the last price follows the tape's last print; every account is
    marked at the mark price, if there is one."""
    last_price = jnp.where(tp.last(tape) > 0, tp.last(tape).astype(_F) / 2 * cfg.tick, last_price)
    mark2 = lh.mark_price2(cfg.liquidation, book, tape)
    marked = ja.mark_to_mkt(accs, mark2)
    accs = jax.tree_util.tree_map(lambda n, o: jnp.where(mark2 > 0, n, o), marked, accs)
    return accs, last_price


def _agents(accs, n):
    return jax.tree_util.tree_map(lambda x: x[:n], accs)


def _steptrades(cfg, tape: tp.Tape) -> sh.StepTrades:
    return sh.StepTrades(tape.price * cfg.tick, tape.qty, tape.buy)


# --- reset -------------------------------------------------------------------------------------


def _observe(cfg, state, public, i, elapsed, extra=None):
    private = sh.private_state(
        cfg.state,
        cfg.action,
        state.book,
        state.accs,
        i,
        state.last_price,
        elapsed,
        cfg.allow_multiple,
        state.liq.steps_left[i],
    )
    obs, clipped = sh.observation(cfg.state, public, private)
    if extra is not None:
        # a research overlay's channels go before the action mask, which must stay last (the policy reads it there)
        m = cfg.action.category_n
        obs = jnp.concatenate([obs[:-m], extra[i].astype(obs.dtype), obs[-m:]])
    return obs, clipped


def reset_from(
    cfg: ExchgConfig,
    frames,
    last_price,
    horizon,
    u_row=0.0,
    res_key=None,
    res_edit=None,
    market=None,
):
    """Start an episode from a given opening price and horizon (gym-CDA's `reset`, whose seeded
    draws of those two are `reset`'s). Returns (state, observations [n_agents, D]).
    `res_edit`, if given, is applied to the research overlay's state as drawn, before anything reads it (the known-truth markets' told seat).
    With a `market_variety`, `market` is the episode's `Market` (`reset` draws it; None runs the configured one), and its fees are every
    account's, the background traders' too, as gym-CDA's `_draw_market` sets them."""
    book = ob.empty(cfg.book_capacity)
    accs = _accounts(cfg)
    if cfg.variety:
        market = configured_market(cfg) if market is None else market
        accs = accs._replace(
            maker_rate=jnp.full_like(accs.maker_rate, market.maker_rate),
            taker_rate=jnp.full_like(accs.taker_rate, market.taker_rate),
        )
    else:
        market = None
    tape = tp.empty(0)
    n = cfg.n_traders
    last_price = jnp.asarray(last_price, _F)
    horizon = jnp.asarray(horizon, _I)
    exo_state = ex.ExoState(jnp.zeros(cfg.exogenous.horizon + 2, _F), _I(1), _F(0), _I(0), horizon)
    if cfg.exogenous.enabled:
        exo_state, book, accs, tape, last_price = ex.reset(
            cfg.exogenous, frames, book, accs, tape, last_price, u_row, cfg.n_agents,
            cfg.allow_multiple, horizon,
        )  # fmt: skip
    obs = sh.reset_state(cfg.state, book, last_price, _steptrades(cfg, tape))
    state = EnvState(
        book, accs, lh.reset(n), jnp.zeros(n, bool), obs, exo_state, tape, last_price, _I(0),
        horizon, jnp.zeros(n, _L), jnp.zeros(cfg.n_agents, _L), jnp.zeros(cfg.n_agents, bool),
        None, market,
    )  # fmt: skip
    extra = None
    if cfg.research.enabled:
        if res_key is None:
            raise ValueError("a research overlay needs res_key (the reset key's research split)")
        res = ro.reset(
            cfg.research, res_key, last_price, cfg.n_agents, horizon, accs.nav[: cfg.n_agents],
            cfg.max_step_max,
        )  # fmt: skip
        if res_edit is None and cfg.research.told:  # K1: seat 0 is told the value
            res_edit = told_edit
        if res_edit is not None:
            res = res_edit(res)
        state = state._replace(res=res)
        if cfg.research.fees_ranged():  # this episode's fee rates and tiers, from the draw
            assert res.ep is not None  # ranged fees, so reset drew this episode's settings
            maker, taker = episode.rate_units(
                cfg.research.base_settings(), res.ep, _market(cfg), money.RATE_DECIMALS
            )
            seats = maker.shape[0]  # the agents, then the random seats
            accs = accs._replace(
                maker_rate=accs.maker_rate.at[:seats].set(maker),
                taker_rate=accs.taker_rate.at[:seats].set(taker),
            )
            state = state._replace(accs=accs)
        if (
            cfg.research.seats is not None
        ):  # a seat that sits out is out of the episode from the start
            assert res.active is not None  # drawn at reset whenever seats are on
            out = ~res.active[: cfg.n_agents]
            state = state._replace(done=state.done.at[: cfg.n_agents].set(out))
        reference = sh.reference_price(cfg.state, obs.raw, last_price)
        extra = ro.observation_block(cfg.research, res, reference, 0, horizon, _market(cfg))
    public = sh.stack(cfg.state, obs.frames, obs.prev_mid)
    if (
        cfg.state.trade_history
    ):  # the recent-trade block, empty at the start (gym-CDA's reset has it)
        public = jnp.concatenate([public, sh.trade_block(cfg.state, obs, obs.prev_mid)])
    first = jax.vmap(lambda i: _observe(cfg, state, public, i, 0, extra)[0])(
        jnp.arange(cfg.n_agents)
    )
    first = jnp.where(
        state.done[: cfg.n_agents, None], 0.0, first
    )  # nothing for a seat that sits out
    return state, first


#: Folded into a reset or step key to make the research overlay's key, so the exchange's own draws are the
#: same with the overlay on or off.
RESEARCH_SALT = 0x7E57


def reset(cfg: ExchgConfig, key, frames=None, res_edit=None, res_key=None):
    """Start an episode from a key: the opening price and, in `random` mode, the horizon, drawn
    from it as gym-CDA draws them from its generator."""
    k1, k2, k3 = jax.random.split(key, 3)
    price = jax.random.randint(k1, (), cfg.initial_price_min, cfg.initial_price_max + 1)
    horizon: Union[int, jax.Array] = cfg.max_step
    if cfg.episode_length_mode == "random":
        horizon = jax.random.randint(k2, (), cfg.max_step_min, cfg.max_step_max + 1)
    u_row = jax.random.uniform(k3, (), _F)
    if (
        cfg.research.enabled and res_key is None
    ):  # the research key is the reset key's own unless one is given (to replay the research market)
        res_key = jax.random.fold_in(key, RESEARCH_SALT)
    market = draw_market(cfg, jax.random.fold_in(key, VARIETY_SALT)) if cfg.variety else None
    return reset_from(cfg, frames, price.astype(_F), horizon, u_row, res_key, res_edit, market)


# --- the step ----------------------------------------------------------------------------------


class Action(NamedTuple):
    """Every agent's action heads, as gym-CDA's action space has them (arrays over agents)."""

    category: jax.Array
    size: jax.Array  # float
    price: jax.Array
    price_offset: jax.Array
    order_slot: jax.Array


#: What `step` takes: gym-CDA's five heads, or the research overlay's three-head action when it is on.
AnyAction = Union[Action, ra.Action]


def _res(state: EnvState) -> ro.ResState:
    """The research overlay's state, which every step and reset with the overlay on carries."""
    assert state.res is not None, "the research overlay is on but the state carries none"
    return state.res


def _active(res: ro.ResState) -> jax.Array:
    """Who takes part this episode, which the overlay draws at reset whenever seats are on."""
    assert res.active is not None, (
        "research seats are on but the state has no draw of who takes part"
    )
    return res.active


def _clear_rows(accs, liq, i):
    """Zero the per-step counters of trader `i` (gym-CDA's `clear_step_counters`)."""
    fields = (
        "num_trades_step", "num_passive_fills_step", "fill_qty_step", "fill_value_step",
        "order_step_placed", "num_rejected_step", "num_unmatched_step",
    )  # fmt: skip
    accs = accs._replace(**{f: getattr(accs, f).at[i].set(0) for f in fields})
    lf = (
        "num_liquidations_step",
        "liquidated_book_qty_step",
        "liquidated_adl_qty_step",
        "adl_qty_step",
    )
    liq = liq._replace(**{f: getattr(liq, f).at[i].set(0) for f in lf})
    return accs, liq


def step_core(
    cfg: ExchgConfig, state: EnvState, action: AnyAction, order, draws, frames=None, key=None,
    res_key=None,
):  # fmt: skip
    """One step. `order` is the arrival order of the step's orders as indices into the slots
    (the agents, then the background takers; the acting ones first), `draws` the background
    traders' random numbers for the step (ignored when there are none). Returns
    (state, StepOut)."""
    n_a, n_t = cfg.n_agents, cfg.n_traders
    tick = cfg.tick
    book, accs, liq, tape = state.book, state.accs, state.liq, state.tape

    # 1. decode the agents' actions against the book as it stands now
    raw = sh.snapshot(cfg.state, book)
    reference = sh.reference_price(cfg.state, raw, state.last_price)
    ref_ticks = jnp.rint(reference / tick).astype(_I)
    rdec = ract = None
    if (
        cfg.research.action is not None
    ):  # the three-head action: the turn is built in `place`, below
        ract = ro.effective(cfg.research, _res(state).ep).action  # this episode's settings
        assert ract is not None and isinstance(action, ra.Action)
        rdec = ra.decode(ract, action, accs.net_position[:n_a])
        ref_ticks = ra.reference_ticks(book, _res(state).last)
        zeros = jnp.zeros(n_a, _I)
        dec = ah.Decoded(~state.done[:n_a], zeros, zeros, zeros, zeros, zeros)
        pass_agents = ~rdec.acts
    else:
        assert isinstance(action, Action)
        dec = ah.decode(
            cfg.action, action.category, action.size, action.price, action.price_offset,
            action.order_slot, ref_ticks, sh.level_ticks(cfg.state, raw),
            jnp.rint(jnp.asarray(state.last_price, jnp.float64) / tick * 2).astype(_I),
        )  # fmt: skip
        if cfg.research.seats is not None:  # a seat that sits out sends no orders
            dec = dec._replace(acting=dec.acting & ~state.done[:n_a])
        pass_agents = ~dec.acting

    # 2. the background traders: the fundamental moves, the makers requote, the takers decide
    exo_state = state.exo
    nr = cfg.n_random  # research random seats: slots after the agents, each its own turn
    active_random = _active(_res(state))[n_a:] if nr else jnp.zeros(0, bool)
    valid = jnp.concatenate([dec.acting, active_random, jnp.zeros(cfg.n_takers, bool)])
    trader = jnp.concatenate(
        [
            jnp.arange(n_a, dtype=_I),
            jnp.arange(n_a, n_a + nr, dtype=_I),
            jnp.zeros(cfg.n_takers, _I),
        ]
    )
    pad = nr + cfg.n_takers
    otype = jnp.concatenate([dec.otype, jnp.full(pad, jt.MARKET, _I)])
    side = jnp.concatenate([dec.side, jnp.zeros(pad, _I)])
    size = jnp.concatenate([dec.size, jnp.zeros(pad, _I)])
    price = jnp.concatenate([dec.price, jnp.full(pad, -1, _I)])
    slot = jnp.concatenate([dec.slot, jnp.zeros(pad, _I)])
    if cfg.exogenous.enabled:
        exo_state, book, accs, tape, orders = ex.before_actions(
            cfg.exogenous, exo_state, frames, book, accs, tape, draws, state.t_step, n_a,
            cfg.allow_multiple,
        )  # fmt: skip
        m = cfg.n_takers
        valid = valid.at[n_a:].set(orders.valid[:m])
        trader = trader.at[n_a:].set(orders.trader[:m])
        side = side.at[n_a:].set(orders.side[:m])
        size = size.at[n_a:].set(orders.size[:m])
    n_orders = valid.sum().astype(_I)
    if order is None:
        order, _ = ah.exec_sequence(key, valid)

    # 3. the orders reach the book
    rule = (
        state.market.rule
        if state.market is not None
        else ro.matching_rule(cfg.research, state.res, cfg.matching_rule)
    )  # per episode with a pro-rata range
    if nr:  # each seat's own key, as the research market splits them (split 5 of the step key, once per seat)
        seat_keys = jax.random.split(jax.random.split(res_key, 8)[5], n_a + nr)

    def place(k, carry):  # carry: (book, accs, tape, (batch, research last price))
        i = order[k]
        me = trader[i]
        steps_left = liq.steps_left[me]
        go = k < n_orders
        args = (me, otype[i], side[i], size[i], price[i], slot[i], cfg.allow_multiple)

        def sequential(c):
            book, accs, tape, aux = c
            book, accs, fills, _ = jt.place_order(
                book, accs, *args, tp.last(tape), rule, steps_left
            )
            return book, accs, tp.update(tape, fills, side[i] == ob.BID), aux

        def turn(c):
            return _research_turn(cfg, c, rdec, i, ref_ticks, steps_left, ract, rule)

        def random_turn(c):
            return _random_seat_turn(
                cfg, c, i, ref_ticks, steps_left, rule, state.res, seat_keys[i]
            )

        def batched(c):
            book, accs, tape, (batch, rlast) = c
            book, accs, batch = jt.place_order_batched(
                book, accs, batch, *args, tp.last(tape), steps_left
            )
            return book, accs, tape, (batch, rlast)

        body = batched if cfg.step_clearing == "batch" else sequential
        if rdec is not None:  # an agent's slot is its whole turn; a background taker's is one order
            body = lambda c: jax.lax.cond(i < n_a, turn, sequential, c)  # noqa: E731
        if nr:  # a random seat's slot is its own scripted turn
            inner = body
            body = lambda c: jax.lax.cond(i < n_a, inner, random_turn, c)  # noqa: E731
        return jax.lax.cond(go, body, lambda c: c, carry)

    batch = ob.empty_batch(max(cfg.n_slots, 1))
    # the loop's research carry: the last price, and the episode's record with instruments on
    rlast0: Any = (
        state.res.last
        if state.res is not None and state.res.last is not None
        else jnp.zeros((), _I)
    )
    if cfg.research.instruments:  # the research last price travels with the episode's record
        rlast0 = (rlast0, _res(state).rec)
    book, accs, tape, (batch, rlast) = jax.lax.fori_loop(
        0, cfg.n_slots, place, (book, accs, tape, (batch, rlast0))
    )
    rec = None
    if cfg.research.instruments:
        rlast, rec = rlast
    if cfg.step_clearing == "batch":
        book, cleared = ob.clear_batch(
            book,
            batch,
            reference_ticks2(ref_ticks),
            True,
            rule,
            jt.make_affordable(book, accs),
        )
        accs = jt.settle_batch(accs, batch, cleared)
        tape = tp.update_cleared(tape, cleared)

    # 4. mark, liquidate, record the peak
    accs, last_price = _mark_to_mkt(cfg, book, accs, tape, state.last_price)
    closed = lh.liquidate(cfg.liquidation, book, accs, liq, ~state.done, tape)
    book, accs, liq, tape = closed.book, closed.accs, closed.liq, closed.last_price2
    # each close-out re-marked every account, which moves the last price to the tape's last print
    last_price = jnp.where(tp.last(tape) > 0, tp.last(tape).astype(_F) / 2 * tick, last_price)
    accs = ja.update_peak(accs)

    # 5. the next frame
    obs_state, public = sh.prep_next_state(
        cfg.state, state.obs, book, last_price, _steptrades(cfg, tape)
    )
    tape = tp.consume(tape)
    res, extra = state.res, None
    if cfg.research.enabled:
        if res_key is None:
            raise ValueError("a research overlay needs res_key (the step key's research split)")
        res = ro.advance(cfg.research, _res(state), res_key)
        if res.last is not None:
            res = res._replace(last=rlast)
        if rec is not None:  # the step's closing counters, with the hidden value after the step
            S = n_a + nr
            prev = _res(state).rec
            assert prev is not None  # instruments are on, so the episode's record is kept
            on = res.active if res.active is not None else jnp.ones(S, bool)
            rec = rc.end_of_step(
                rec, prev.trades, on, state.accs.net_position[:S], accs.net_position[:S],
                ra.reference_ticks(book, rlast), rc.touch_imbalance(book), res.value.value,
                _res(state).traits, state.t_step, cfg.tick,
            )  # fmt: skip
            res = res._replace(rec=rec)
        reference = sh.reference_price(cfg.state, obs_state.raw, last_price)
        extra = ro.observation_block(
            cfg.research, res, reference, state.t_step + 1, state.horizon, _market(cfg)
        )

    # 6. outputs, agent by agent
    t_step = state.t_step
    last_step = (t_step + 1) >= state.horizon
    step_at_book = cfg.step_valuation == "liquidation"
    ag = _agents(accs, n_a)
    book_navs = None
    if cfg.terminal_valuation == "liquidation" or step_at_book:
        book_navs = tv.terminal_navs(
            book, ag, cfg.terminal_haircut, _taker_bps(cfg, state), cfg.liquidation_sharing
        )
    nav_over = ag.nav
    has_over = jnp.zeros(n_a, bool)
    if cfg.terminal_valuation == "liquidation":
        assert book_navs is not None
        nav_over, has_over = jnp.where(last_step, book_navs, nav_over), has_over | last_step
    if cfg.terminal_valuation == "settlement":
        settled = tv.settlement_nav(ag, ex.value(exo_state) / tick)
        nav_over, has_over = jnp.where(last_step, settled, nav_over), has_over | last_step
    prev_nav = ag.prev_nav
    if step_at_book:
        assert book_navs is not None
        step_over = jnp.where(~last_step, book_navs, nav_over)
        nav_over = jnp.where(has_over, nav_over, step_over)
        has_over = has_over | ~last_step
        prev_nav = jnp.where(state.has_step_nav, state.step_nav, ag.prev_nav)
    rew = rh.set_reward(cfg.reward, ag, state.drawdown[:n_a], nav_over, prev_nav)
    if (
        cfg.research.reward is not None
    ):  # the research market's profit: reward_scale x the change in NAV at the value
        assert res is not None
        nav_value = tv.settlement_nav(ag, res.value.value.astype(_F) / tick)
        nav_before = _res(state).nav
        assert (
            nav_before is not None
        )  # reward is on, so the state keeps each agent's NAV at the value
        rew = rew._replace(reward=rw.profit(cfg.research.reward, nav_value, nav_before))
        res = res._replace(nav=nav_value)
    need = ro.reward_terms(cfg.research, res, ag.net_position, t_step + 1)
    if need is not None:  # the research market's order: (x - risk term) - deadline term
        rew = rew._replace(reward=(rew.reward - need[0]) - need[1])
    book0 = book  # the market snapshot every trader's info shows is taken before any is out
    live0 = ~state.done[:n_a]
    info0 = ih.set_info(
        accs, liq, jnp.zeros(n_t), jnp.zeros((n_t, 6)), state.drawdown, 0, jnp.zeros(n_t, bool),
        jnp.zeros(n_t, _I), book0, last_price, tick,
    )  # fmt: skip
    D = obs_dim(cfg)

    def per_agent(i, c):
        book, accs, liq, done, obs_out, info, drawdown, step_nav, has_sn, term, clipped = c
        live = live0[i]
        st = state._replace(book=book, accs=accs, liq=liq, last_price=last_price)
        o, nclip = _observe(cfg, st, public, i, t_step + 1, extra)
        newly = live & (accs.nav[i] <= 0) & ~done[i]
        cancelled = jt.cancel_all_orders(book, accs, i)
        book = jax.tree_util.tree_map(lambda a, b: jnp.where(newly, a, b), cancelled[0], book)
        accs = jax.tree_util.tree_map(lambda a, b: jnp.where(newly, a, b), cancelled[1], accs)
        done = done.at[i].set(done[i] | newly)
        mark2 = lh.mark_price2(cfg.liquidation, book, tape)
        row = ih.set_info(
            accs, liq, jnp.zeros(n_t).at[:n_a].set(rew.reward), jnp.zeros((n_t, 6)).at[:n_a].set(rew.terms),
            drawdown.at[:n_a].set(rew.drawdown), mark2, jnp.zeros(n_t, bool).at[:n_a].set(pass_agents),
            jnp.zeros(n_t, _I).at[i].set(nclip), book0, last_price, tick,
        )  # fmt: skip
        info = jax.tree_util.tree_map(
            lambda acc_, new: jnp.where(live, acc_.at[i].set(new[i]), acc_) if acc_.ndim and acc_.shape[0] == n_t else new,
            info, row,
        )  # fmt: skip
        cleared_accs, cleared_liq = _clear_rows(accs, liq, i)
        accs = jax.tree_util.tree_map(lambda a, b: jnp.where(live, a, b), cleared_accs, accs)
        liq = jax.tree_util.tree_map(lambda a, b: jnp.where(live, a, b), cleared_liq, liq)
        obs_out = obs_out.at[i].set(jnp.where(live, o, 0.0))
        drawdown = drawdown.at[i].set(jnp.where(live, rew.drawdown[i], drawdown[i]))
        if step_at_book:
            new_sn = jnp.where(has_over[i], nav_over[i], accs.nav[i])
            step_nav = step_nav.at[i].set(jnp.where(live, new_sn, step_nav[i]))
            has_sn = has_sn.at[i].set(has_sn[i] | live)
        term = term.at[i].set(newly)
        clipped = clipped.at[i].set(jnp.where(live, nclip, 0))
        return book, accs, liq, done, obs_out, info, drawdown, step_nav, has_sn, term, clipped

    init = (
        book, accs, liq, state.done, jnp.zeros((n_a, D), jnp.float32), info0, state.drawdown,
        state.step_nav, state.has_step_nav, jnp.zeros(n_a, bool), jnp.zeros(n_a, _I),
    )  # fmt: skip
    book, accs, liq, done, obs_out, info, drawdown, step_nav, has_sn, term, clipped = (
        jax.lax.fori_loop(0, n_a, per_agent, init)
    )
    info = info._replace(num_obs_clipped_step=jnp.zeros(n_t, _I).at[:n_a].set(clipped))
    # what the step dropped for lack of room (issue #521): the book's and the tape's counters run
    # over the episode, the queue is the step's own
    tape_before, tape_after = getattr(state.tape, "dropped", 0), getattr(tape, "dropped", 0)
    info = info._replace(
        book_overflow_step=(book.overflow - state.book.overflow).astype(_I),
        batch_dropped_step=jnp.asarray(batch.dropped, _I),
        tape_dropped_step=jnp.asarray(tape_after - tape_before, _I),
    )
    all_done = dh.set_all_done(term, done[:n_a], live0, t_step, state.horizon)
    new = EnvState(
        book, accs, liq, done, obs_state, exo_state, tape, last_price, t_step + 1, state.horizon,
        drawdown, step_nav, has_sn, res, state.market,
    )  # fmt: skip
    fundamental = jnp.asarray(0.0, _F)
    if cfg.exogenous.enabled:
        fundamental = ex.value(exo_state)
    elif cfg.research.enabled:
        assert res is not None
        fundamental = res.value.value.astype(_F)
    out = StepOut(
        obs_out, rew.reward, live0, all_done.terminated, all_done.all_terminated, all_done.all_truncated,
        all_done.agents, info, fundamental, clipped,
    )  # fmt: skip
    return new, out


def _after(cfg, aux, seat, side, is_limit, posted, fills, mid_ticks):
    """The research last price after an order, and with instruments the record's counters for it (`aux` is the price, or `(price, record)`)."""
    if not cfg.research.instruments:
        return ra.last_after(aux, fills)
    last, rec = aux
    return ra.last_after(last, fills), rc.after_order(
        rec, seat, side, is_limit, posted, fills, mid_ticks, cfg.tick
    )


def _research_turn(cfg, carry, rdec, i, ref_ticks, steps_left, a, rule):
    """The three-head action's turn for agent `i`: cancel its quotes, send a market order toward its target, post a bid, post an ask.
    A quote's size reads the position after the orders before it, and no order takes the agent past the cap
    (`research/action.py`). One arrival: the agent's orders are not interleaved with another agent's."""
    book, accs, tape, (batch, rlast) = carry
    if jnp.ndim(a.position_cap):  # a cap for each agent (per-episode capital): this agent's
        a = a._replace(position_cap=a.position_cap[i])
    book, accs, _ = jt.cancel_all_orders(book, accs, i)
    allow = cfg.allow_multiple

    def send(c, otype, side, size, price):
        book, accs, tape, rlast = c

        def go(c):
            book, accs, tape, rlast = c
            book, accs, fills, _ = jt.place_order(
                book, accs, i, otype, side, size, price, 0, allow, tp.last(tape), rule, steps_left
            )
            return (
                book, accs, tp.update(tape, fills, side == ob.BID),
                _after(cfg, rlast, i, side, otype == jt.LIMIT, size, fills, ref_ticks),
            )  # fmt: skip

        return jax.lax.cond(size > 0, go, lambda c: c, (book, accs, tape, rlast))

    side, size = ra.market_order(
        a, rdec.target[i], accs.net_position[i]
    )  # from the position as it is now
    c = send((book, accs, tape, rlast), jt.MARKET, side, size, -1)
    bid_ticks, ask_ticks = rdec.bid_ticks[i], rdec.ask_ticks[i]
    bid_qty = ra.quote_size(a, bid_ticks, c[1].net_position[i], 0)
    c = send(c, jt.LIMIT, ob.BID, bid_qty, jnp.maximum(1, ref_ticks - bid_ticks))
    ask_qty = ra.quote_size(a, ask_ticks, c[1].net_position[i], 1)
    c = send(c, jt.LIMIT, ob.ASK, ask_qty, jnp.maximum(1, ref_ticks + ask_ticks))
    aux = c[3]
    if cfg.research.instruments:
        aux = (aux[0], rc.both_sides(aux[1], i, bid_qty, ask_qty))
    return c[:3] + ((batch, aux),)


def _random_seat_turn(cfg, carry, i, ref_ticks, steps_left, rule, res, key):
    """A research random seat's turn (`research/seats.py`): with the episode's probability it cancels its resting orders and sends one random limit or
    market order within its room under its cap; otherwise it leaves the market as it found it."""
    book, accs, tape, (batch, rlast) = carry
    _, max_size, max_offset = ro.seat_settings(cfg.research, res.ep)
    cap = res.ep.seat_cap[i] if res.ep is not None else cfg.research.base_settings()["position_cap"]
    o = rs.order(key, res.rate, max_offset, max_size, cap, accs.net_position[i])
    cancelled = jt.cancel_all_orders(book, accs, i)
    book = jax.tree_util.tree_map(lambda a, b: jnp.where(o.acts, a, b), cancelled[0], book)
    accs = jax.tree_util.tree_map(lambda a, b: jnp.where(o.acts, a, b), cancelled[1], accs)
    side = jnp.where(o.bid, ob.BID, ob.ASK)
    otype = jnp.where(o.market, jt.MARKET, jt.LIMIT)
    ticks = jnp.where(o.bid, ref_ticks - o.ticks, ref_ticks + o.ticks)
    price = jnp.where(o.market, -1, jnp.maximum(1, ticks))

    def go(c):
        book, accs, tape, rlast = c
        book, accs, fills, _ = jt.place_order(
            book,
            accs,
            i,
            otype,
            side,
            o.quantity,
            price,
            0,
            cfg.allow_multiple,
            tp.last(tape),
            rule,
            steps_left,
        )
        return (
            book, accs, tp.update(tape, fills, side == ob.BID),
            _after(cfg, rlast, i, side, o.market == False, o.quantity, fills, ref_ticks),  # noqa: E712
        )  # fmt: skip

    book, accs, tape, rlast = jax.lax.cond(
        o.quantity > 0, go, lambda c: c, (book, accs, tape, rlast)
    )
    return book, accs, tape, (batch, rlast)


def _taker_bps(cfg, state):
    """The episode's taker fee in basis points: the drawn one under a `market_variety`, else the configured one."""
    return state.market.taker_bps if state.market is not None else cfg.taker_fee_bps


def _market(cfg):
    """What the episode channels tell an agent about the market: the fees in basis points, the tick size and whether matching is pro-rata."""
    return (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.tick, float(cfg.matching_rule == ob.PRO_RATA))


def reference_ticks2(ref_ticks):
    """A reference price in ticks as half-ticks."""
    return jnp.asarray(ref_ticks, _I) * 2


def step(cfg: ExchgConfig, state: EnvState, action: AnyAction, key, frames=None):
    """One step with its random numbers drawn from `key`: the arrival order of the orders and the
    background traders' draws."""
    k_order, k_draw = jax.random.split(key)
    draws = ex.draw(cfg.exogenous, k_draw) if cfg.exogenous.enabled else None
    res_key = jax.random.fold_in(key, RESEARCH_SALT) if cfg.research.enabled else None
    return step_core(cfg, state, action, None, draws, frames, key=k_order, res_key=res_key)
