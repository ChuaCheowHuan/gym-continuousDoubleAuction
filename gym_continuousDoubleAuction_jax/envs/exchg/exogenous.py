"""The `exogenous` key: a hidden fundamental and traders that do not learn (gym-CDA's
`envs/exchg/exogenous.py`, `ExogenousMarket`).

A league trading only with itself is a closed zero-sum game. This adds what it lacks: a hidden
**fundamental** (a mean-reverting price with jumps, or the mid of a recorded book), and
**background traders**, ordinary accounts after the agents in ID order: market makers that requote
around the anchor moved against their inventory, informed takers that see the fundamental late and
noisy, noise takers, and a replay trader that reposts a recorded book each step.

Randomness. gym-CDA draws from a numpy generator in an order that depends on what each draw
decides. Here the draws of a step are one `Draws` record (from `draw`, a JAX key), and every
function from the draws on is deterministic, so it is compared with gym-CDA by giving both the same
draws. The distributions are the same, the streams are not (register entry 41).

The traders sit at `first_id`, `first_id + 1`, ... in the order market makers, informed, noise,
replay. Prices are integer ticks; the fundamental and the anchor are floats in price units.
"""

import csv
import math
from typing import Any, Mapping, NamedTuple

import jax
import jax.numpy as jnp
import numpy as np

from ... import config_loader
from ..account import account as ja
from ..agent import trader as jt
from ..orderbook import orderbook as ob
from . import tape as tp

_F = jnp.float64
_I = jnp.int32
KINDS = ("market_makers", "informed_traders", "noise_traders")


PROCESSES = ("ou_jump", "replay")
REPLAY_STARTS = ("random", "first")
SIZE_MODES = ("max", "uniform")


def _plain(value: Any) -> Any:
    """A deep, mutable copy: config groups arrive as read-only mappings."""
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def merged(defaults: Mapping[str, Any], override: Mapping[str, Any], where: str = "exogenous"):
    """`override` laid over `defaults` key by key, refusing a key `defaults` lacks."""
    out = _plain(defaults)
    if not isinstance(override, Mapping):
        raise ValueError(f"{where} must be a dict; got {override!r}.")
    for key, value in override.items():
        if key not in out:
            raise ValueError(f"unknown key {where}.{key}. Valid keys: {sorted(out)}")
        if isinstance(out[key], Mapping):
            out[key] = merged(out[key], value, f"{where}.{key}")
        else:
            out[key] = value
    return out


def _number(where: str, value: Any, low: float, high: float = math.inf) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be a number; got {value!r}.")
    if not low <= value <= high:
        raise ValueError(f"{where} must be in [{low}, {high}]; got {value!r}.")


def _count(where: str, value: Any, low: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise ValueError(f"{where} must be a whole number >= {low}; got {value!r}.")


def validate(cfg: Mapping[str, Any]) -> None:
    """Refuse an `exogenous` config the env cannot run, naming the key."""
    if not isinstance(cfg.get("enabled"), bool):
        raise ValueError(f"exogenous.enabled must be true or false; got {cfg.get('enabled')!r}.")
    fun = cfg["fundamental"]
    if fun["process"] not in PROCESSES:
        raise ValueError(
            f"exogenous.fundamental.process must be one of {PROCESSES}; got {fun['process']!r}."
        )
    _number("exogenous.fundamental.mean_reversion", fun["mean_reversion"], 0, 1)
    _number("exogenous.fundamental.volatility_ticks", fun["volatility_ticks"], 0)
    _number("exogenous.fundamental.jump_prob", fun["jump_prob"], 0, 1)
    _number("exogenous.fundamental.jump_ticks", fun["jump_ticks"], 0)
    for kind in KINDS:
        group = cfg[kind]
        _count(f"exogenous.{kind}.count", group["count"])
        _number(f"exogenous.{kind}.cash", group["cash"], 0)
        if group["count"] and not group["cash"] > 0:
            raise ValueError(f"exogenous.{kind}.cash must be > 0; got {group['cash']!r}.")
    _number("exogenous.noise_traders.arrival_prob", cfg["noise_traders"]["arrival_prob"], 0, 1)
    _count("exogenous.noise_traders.max_size", cfg["noise_traders"]["max_size"], 1)
    inf = cfg["informed_traders"]
    _count("exogenous.informed_traders.lag_steps", inf["lag_steps"])
    _number("exogenous.informed_traders.signal_noise_ticks", inf["signal_noise_ticks"], 0)
    _number("exogenous.informed_traders.threshold_ticks", inf["threshold_ticks"], 0)
    _count("exogenous.informed_traders.max_size", inf["max_size"], 1)
    if inf["size_mode"] not in SIZE_MODES:
        raise ValueError(
            f"exogenous.informed_traders.size_mode must be one of {SIZE_MODES}; "
            f"got {inf['size_mode']!r}."
        )
    _count("exogenous.informed_traders.max_position", inf["max_position"], 1)
    mm = cfg["market_makers"]
    _count("exogenous.market_makers.levels", mm["levels"], 1)
    _count("exogenous.market_makers.half_spread_ticks", mm["half_spread_ticks"], 1)
    _count("exogenous.market_makers.level_size", mm["level_size"], 1)
    _number("exogenous.market_makers.inventory_skew_ticks", mm["inventory_skew_ticks"], 0)
    rep = cfg["replay"]
    if not isinstance(rep["path"], str):
        raise ValueError(f"exogenous.replay.path must be a string; got {rep['path']!r}.")
    _number("exogenous.replay.price_scale", rep["price_scale"], 0)
    _number("exogenous.replay.size_scale", rep["size_scale"], 0)
    if not rep["price_scale"] > 0 or not rep["size_scale"] > 0:
        raise ValueError("exogenous.replay.price_scale and size_scale must be > 0.")
    _count("exogenous.replay.levels", rep["levels"], 1)
    _number("exogenous.replay.cash", rep["cash"], 0)
    if rep["start"] not in REPLAY_STARTS:
        raise ValueError(
            f"exogenous.replay.start must be one of {REPLAY_STARTS}; got {rep['start']!r}."
        )
    if fun["process"] == "replay" and not rep["path"]:
        raise ValueError("exogenous.fundamental.process 'replay' needs exogenous.replay.path.")
    if rep["path"] and not rep["cash"] > 0:
        raise ValueError(f"exogenous.replay.cash must be > 0; got {rep['cash']!r}.")


class ExoConfig(NamedTuple):
    enabled: bool
    process: str
    mean_reversion: float
    volatility_ticks: float
    jump_prob: float
    jump_ticks: float
    n_makers: int
    n_informed: int
    n_noise: int
    has_replay: bool
    cash: tuple  # starting cash per seat, in seat order
    arrival_prob: float
    noise_max_size: int
    lag_steps: int
    signal_noise_ticks: float
    threshold_ticks: float
    informed_max_size: int
    size_mode: str
    max_position: int
    levels: int
    half_spread_ticks: int
    level_size: int
    inventory_skew_ticks: float
    replay_price_scale: float
    replay_size_scale: float
    replay_levels: int
    replay_start: str
    tick: float
    horizon: int

    @property
    def n_seats(self):
        return self.n_makers + self.n_informed + self.n_noise + int(self.has_replay)

    @property
    def informed_at(self):
        return self.n_makers

    @property
    def noise_at(self):
        return self.n_makers + self.n_informed

    @property
    def replay_at(self):
        return self.n_makers + self.n_informed + self.n_noise


def from_config(override=None, horizon=None, tick=None) -> ExoConfig:
    """The settings from `config/` with `override` laid over, validated by gym-CDA's own
    `validate`. `horizon` is the longest an episode can be, `tick` the tick size."""
    cfg = merged(config_loader.env_default("exogenous"), override or {})
    validate(cfg)
    fun, noise, inf = cfg["fundamental"], cfg["noise_traders"], cfg["informed_traders"]
    mm, rep = cfg["market_makers"], cfg["replay"]
    cash = []
    for kind in KINDS:
        cash += [float(cfg[kind]["cash"])] * cfg[kind]["count"]
    if rep["path"]:
        cash.append(float(rep["cash"]))
    return ExoConfig(
        enabled=bool(cfg["enabled"]),
        process=fun["process"],
        mean_reversion=float(fun["mean_reversion"]),
        volatility_ticks=float(fun["volatility_ticks"]),
        jump_prob=float(fun["jump_prob"]),
        jump_ticks=float(fun["jump_ticks"]),
        n_makers=int(mm["count"]),
        n_informed=int(inf["count"]),
        n_noise=int(noise["count"]),
        has_replay=bool(rep["path"]),
        cash=tuple(cash),
        arrival_prob=float(noise["arrival_prob"]),
        noise_max_size=int(noise["max_size"]),
        lag_steps=int(inf["lag_steps"]),
        signal_noise_ticks=float(inf["signal_noise_ticks"]),
        threshold_ticks=float(inf["threshold_ticks"]),
        informed_max_size=int(inf["max_size"]),
        size_mode=inf["size_mode"],
        max_position=int(inf["max_position"]),
        levels=int(mm["levels"]),
        half_spread_ticks=int(mm["half_spread_ticks"]),
        level_size=int(mm["level_size"]),
        inventory_skew_ticks=float(mm["inventory_skew_ticks"]),
        replay_price_scale=float(rep["price_scale"]),
        replay_size_scale=float(rep["size_scale"]),
        replay_levels=int(rep["levels"]),
        replay_start=rep["start"],
        tick=float(config_loader.env_default("tick_size") if tick is None else tick),
        horizon=int(config_loader.env_default("max_step_max") if horizon is None else horizon),
    )


class Frames(NamedTuple):
    """A recorded book: price and size per level per side, one row per step; NaN where absent."""

    bid_px: jax.Array
    bid_sz: jax.Array
    ask_px: jax.Array
    ask_sz: jax.Array


def read_frames(path, levels):
    """Read a replay CSV (docs/31 section 4): `bid_px_k`, `bid_sz_k`, `ask_px_k`, `ask_sz_k`, k from
    1; levels beyond what the file has, and empty cells, are NaN; other columns are ignored."""
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"replay file {path} has no rows.")
    columns = set(rows[0])
    if "bid_px_1" not in columns or "ask_px_1" not in columns:
        raise ValueError(f"replay file {path} needs bid_px_1 and ask_px_1 columns.")

    def table(name):
        out = np.full((len(rows), levels), np.nan)
        for k in range(levels):
            col = f"{name}_{k + 1}"
            if col not in columns:
                continue
            for i, row in enumerate(rows):
                cell = row[col]
                if cell not in ("", None):
                    out[i, k] = float(cell)
        return out

    arrays = [table(n) for n in ("bid_px", "bid_sz", "ask_px", "ask_sz")]
    for r in range(len(rows)):
        if not (np.isfinite(arrays[0][r, 0]) or np.isfinite(arrays[2][r, 0])):
            raise ValueError(f"replay row {r} has an empty book.")
    return arrays


def load_frames(path, levels) -> Frames:
    """A replay file as `Frames`."""
    return Frames(*(jnp.asarray(a, _F) for a in read_frames(path, levels)))


def frames_mid(frames: Frames, row):
    """The recorded mid of `row`: the touch midpoint, else whichever side exists."""
    bid, ask = frames.bid_px[row, 0], frames.ask_px[row, 0]
    return jnp.where(
        jnp.isfinite(bid) & jnp.isfinite(ask),
        (bid + ask) / 2,
        jnp.where(jnp.isfinite(bid), bid, ask),
    )


class ExoState(NamedTuple):
    path: jax.Array  # float64 [horizon + 1]: the fundamental at each step so far
    n: jax.Array  # int32: how many entries of `path` are set
    anchor: jax.Array  # float64: where the makers centre their quotes
    row0: jax.Array  # int32: the replay's first row
    horizon: jax.Array  # int32: this episode's length (`cfg.horizon` is the longest it can be)


class Draws(NamedTuple):
    """One step's random numbers: the fundamental's, then each informed and noise trader's."""

    z: jax.Array  # standard normal: the fundamental's step
    u_jump: jax.Array  # uniform: does it jump
    z_jump: jax.Array  # standard normal: the jump
    inf_z: jax.Array  # [n_informed] standard normal: signal noise
    inf_u: jax.Array  # [n_informed] uniform: the size under size_mode "uniform"
    noise_arrive: jax.Array  # [n_noise] uniform
    noise_side: jax.Array  # [n_noise] uniform
    noise_size: jax.Array  # [n_noise] uniform


def draw(cfg: ExoConfig, key) -> Draws:
    """A step's draws, in the distributions gym-CDA's generator gives them."""
    k = jax.random.split(key, 8)
    return Draws(
        z=jax.random.normal(k[0], (), _F),
        u_jump=jax.random.uniform(k[1], (), _F),
        z_jump=jax.random.normal(k[2], (), _F),
        inf_z=jax.random.normal(k[3], (cfg.n_informed,), _F),
        inf_u=jax.random.uniform(k[4], (cfg.n_informed,), _F),
        noise_arrive=jax.random.uniform(k[5], (cfg.n_noise,), _F),
        noise_side=jax.random.uniform(k[6], (cfg.n_noise,), _F),
        noise_size=jax.random.uniform(k[7], (cfg.n_noise,), _F),
    )


def _uniform_int(u, low, high):
    """An integer in `[low, high]` from a uniform in `[0, 1)`."""
    return low + jnp.minimum(jnp.floor(u * (high - low + 1)).astype(_I), high - low)


# --- the fundamental --------------------------------------------------------------------------


def value(state: ExoState):
    """The fundamental at the step being completed (the last one drawn)."""
    return state.path[state.n - 1]


def _replay_value(cfg, frames, state, step):
    row = jnp.minimum(state.row0 + step, frames.bid_px.shape[0] - 1)
    return frames_mid(frames, row) * cfg.replay_price_scale


def advance(cfg: ExoConfig, state: ExoState, draws: Draws, frames=None) -> ExoState:
    """Draw the next fundamental (gym-CDA's `_advance`)."""
    if cfg.process == "replay":
        v = _replay_value(cfg, frames, state, state.n)
    else:
        v = state.path[state.n - 1]
        v = v + cfg.mean_reversion * (state.anchor - v)
        v = v + cfg.volatility_ticks * cfg.tick * draws.z
        v = v + jnp.where(
            draws.u_jump < cfg.jump_prob, cfg.jump_ticks * cfg.tick * draws.z_jump, 0.0
        )
        v = jnp.maximum(v, cfg.tick)
    return state._replace(path=state.path.at[state.n].set(v), n=state.n + 1)


def expected_settlement(cfg: ExoConfig, state: ExoState, seen):
    """What the settlement value is expected to be, given the fundamental is `seen` now: the
    deviation from the anchor decays by `(1 - mean_reversion) ** steps_left`."""
    if cfg.process == "replay":
        return seen
    steps_left = jnp.maximum(0, state.horizon - state.n + 1)
    decay = (1 - cfg.mean_reversion) ** steps_left.astype(_F)
    return state.anchor + (seen - state.anchor) * decay


# --- prices -----------------------------------------------------------------------------------


def _floor_ticks(price, tick):
    return jnp.maximum(jnp.floor(price / tick), 1).astype(_I)


def _ceil_ticks(price, tick):
    return jnp.maximum(jnp.ceil(price / tick), 1).astype(_I)


def _post(book, accs, last2, me, side, size, price, valid, allow_multiple):
    """A limit order for `me` if `valid` (gym-CDA's `_post`: nothing below a tick)."""

    last2 = tp.coerce(last2)

    def go(c):
        book, accs, last2 = c
        book, accs, fills, _ = jt.place_order(
            book, accs, me, jt.LIMIT, side, size, price, 0, allow_multiple, tp.last(last2)
        )
        return book, accs, tp.update(last2, fills, side == ob.BID)

    return jax.lax.cond(valid & (price > 0), go, lambda c: c, (book, accs, last2))


# --- the traders ------------------------------------------------------------------------------


def make(cfg: ExoConfig, state, book, accs, last2, me, allow_multiple):
    """Requote `levels` a side around the anchor moved against inventory (Kyle's lambda): cancel
    the maker's orders, then post the bids and asks level by level (gym-CDA's `_make`)."""
    inventory = accs.net_position[me].astype(_F)
    centre = state.anchor - cfg.inventory_skew_ticks * cfg.tick * inventory
    book, accs, _ = jt.cancel_all_orders(book, accs, me)
    half = cfg.half_spread_ticks
    best_bid = _floor_ticks(centre - half * cfg.tick, cfg.tick)
    best_ask = _ceil_ticks(centre + half * cfg.tick, cfg.tick)
    best_ask = jnp.where(best_ask <= best_bid, best_bid + 1, best_ask)
    for k in range(cfg.levels):
        book, accs, last2 = _post(
            book, accs, last2, me, ob.BID, cfg.level_size, best_bid - k, True, allow_multiple
        )
        book, accs, last2 = _post(
            book, accs, last2, me, ob.ASK, cfg.level_size, best_ask + k, True, allow_multiple
        )
    return book, accs, last2


def replay_quote(cfg: ExoConfig, frames, book, accs, last2, me, row, allow_multiple):
    """Cancel the replay trader's book and post row `row` of the recording (`_replay`)."""
    book, accs, _ = jt.cancel_all_orders(book, accs, me)
    for side, px, sz, ticks in (
        (ob.BID, frames.bid_px, frames.bid_sz, _floor_ticks),
        (ob.ASK, frames.ask_px, frames.ask_sz, _ceil_ticks),
    ):
        for k in range(cfg.replay_levels):
            p, q = px[row, k], sz[row, k]
            finite = jnp.isfinite(p) & jnp.isfinite(q)
            size = jnp.rint(jnp.where(finite, q, 0.0) * cfg.replay_size_scale).astype(_I)
            price = ticks(jnp.where(finite, p, 1.0) * cfg.replay_price_scale, cfg.tick)
            book, accs, last2 = _post(
                book, accs, last2, me, side, size, price, finite & (size >= 1), allow_multiple
            )
    return book, accs, last2


class Orders(NamedTuple):
    """The takers' market orders of a step, one slot per informed and noise trader."""

    valid: jax.Array  # bool [k]
    trader: jax.Array  # int32 [k]: the account index
    side: jax.Array  # int32 [k]
    size: jax.Array  # int32 [k]


def noise_order(cfg: ExoConfig, draws: Draws, j):
    """Noise trader `j`: with probability `arrival_prob` a market order, a random side and a
    random size up to `max_size`."""
    arrives = draws.noise_arrive[j] < cfg.arrival_prob
    side = jnp.where(draws.noise_side[j] < 0.5, ob.BID, ob.ASK)
    size = _uniform_int(draws.noise_size[j], 1, cfg.noise_max_size)
    return arrives, side, size


def informed_order(cfg: ExoConfig, state, book, accs, draws: Draws, j, me):
    """Informed trader `j`: see the fundamental `lag_steps` late plus noise, form the expected
    settlement, and take the touch if it is worth more than `threshold_ticks` away, up to the room
    left under `max_position` and the size at the touch (gym-CDA's `_informed`)."""
    tick = cfg.tick
    seen = state.path[jnp.maximum(0, state.n - 1 - cfg.lag_steps)]
    seen = seen + cfg.signal_noise_ticks * tick * draws.inf_z[j]
    signal = expected_settlement(cfg, state, seen)
    position = accs.net_position[me]
    bid, ask = ob.best(book)
    has_bid, has_ask = bid > 0, ask < 2**30
    edge = cfg.threshold_ticks * tick
    want = cfg.informed_max_size
    if cfg.size_mode == "uniform":
        want = _uniform_int(draws.inf_u[j], 1, cfg.informed_max_size)
    ask_vol = jnp.sum(
        jnp.where((book.price[ob.ASK] == ask) & (book.qty[ob.ASK] > 0), book.qty[ob.ASK], 0)
    )
    bid_vol = jnp.sum(
        jnp.where((book.price[ob.BID] == bid) & (book.qty[ob.BID] > 0), book.qty[ob.BID], 0)
    )
    buy_size = jnp.minimum(jnp.minimum(want, cfg.max_position - position), ask_vol)
    sell_size = jnp.minimum(jnp.minimum(want, cfg.max_position + position), bid_vol)
    buy = has_ask & (signal - ask.astype(_F) * tick >= edge) & (buy_size >= 1)
    sell = has_bid & (bid.astype(_F) * tick - signal >= edge) & (sell_size >= 1)
    side = jnp.where(buy, ob.BID, ob.ASK)
    size = jnp.where(buy, buy_size, sell_size)
    return buy | sell, side, size


# --- the episode ------------------------------------------------------------------------------


def reset(
    cfg: ExoConfig,
    frames,
    book,
    accs,
    last2,
    last_price,
    u_row,
    first_id,
    allow_multiple,
    episode_horizon,
):
    """Start an episode: the replay's first row (from the uniform `u_row` when `start` is
    random, over what the recording leaves after `episode_horizon` steps), the anchor, the first fundamental, and the makers' and the replay trader's first
    quotes. Returns (state, book, accs, last2, last_price): a replay moves `last_price` to the
    recording's mid on the grid, as gym-CDA's does."""
    last2 = tp.coerce(last2)
    row0 = jnp.int32(0)
    if frames is not None:
        rows = frames.bid_px.shape[0]
        last = jnp.maximum(0, rows - jnp.asarray(episode_horizon, _I) - 1)
        if cfg.replay_start == "random":
            row0 = _uniform_int(u_row, 0, last)
        mid = frames_mid(frames, row0) * cfg.replay_price_scale
        last_price = jnp.maximum(jnp.floor(mid / cfg.tick + 0.5), 1) * cfg.tick
    anchor = jnp.asarray(last_price, _F)
    state = ExoState(
        jnp.zeros(cfg.horizon + 2, _F), jnp.int32(1), anchor, row0, jnp.asarray(episode_horizon, _I)
    )
    first = _replay_value(cfg, frames, state, 0) if cfg.process == "replay" else anchor
    state = state._replace(path=state.path.at[0].set(first))
    book, accs, last2 = quote(cfg, state, frames, book, accs, last2, first_id, 0, allow_multiple)
    return state, book, accs, last2, last_price


def quote(cfg: ExoConfig, state, frames, book, accs, last2, first_id, step, allow_multiple):
    """Requote the makers, then the replay trader at row `row0 + step` (gym-CDA's `_quote`)."""
    for s in range(cfg.n_makers):
        book, accs, last2 = make(cfg, state, book, accs, last2, first_id + s, allow_multiple)
    if cfg.has_replay:
        row = jnp.minimum(state.row0 + step, frames.bid_px.shape[0] - 1)
        book, accs, last2 = replay_quote(
            cfg, frames, book, accs, last2, first_id + cfg.replay_at, row, allow_multiple
        )
    return book, accs, last2


def before_actions(
    cfg: ExoConfig, state, frames, book, accs, last2, draws, t_step, first_id, allow_multiple
):
    """Top of a step: advance the fundamental, requote, and return the takers' market orders for
    the step's shuffle (gym-CDA's `before_actions`). Returns (state, book, accs, last2, Orders);
    the informed traders' orders come before the noise traders'."""
    last2 = tp.coerce(last2)
    state = advance(cfg, state, draws, frames)
    book, accs, last2 = quote(
        cfg, state, frames, book, accs, last2, first_id, t_step + 1, allow_multiple
    )
    valid, trader, side, size = [], [], [], []
    for j in range(cfg.n_informed):
        me = first_id + cfg.informed_at + j
        v, s, z = informed_order(cfg, state, book, accs, draws, j, me)
        valid.append(v)
        trader.append(me)
        side.append(s)
        size.append(z)
    for j in range(cfg.n_noise):
        v, s, z = noise_order(cfg, draws, j)
        valid.append(v)
        trader.append(first_id + cfg.noise_at + j)
        side.append(s)
        size.append(z)
    orders = Orders(
        jnp.array(valid, bool).reshape(-1),
        jnp.array(trader, _I).reshape(-1),
        jnp.array(side, _I).reshape(-1),
        jnp.array(size, _I).reshape(-1),
    )
    return state, book, accs, last2, orders


def seat_accounts(cfg: ExoConfig, maker_rate, taker_rate):
    """The background traders' accounts, in seat order, in their opening state."""
    from ..account import money

    cash = [money.to_units(str(int(c)) if float(c).is_integer() else repr(c)) for c in cfg.cash]
    n = len(cash)
    return ja.reset(
        jnp.asarray(cash, jnp.int64),
        jnp.full(n, maker_rate, jnp.int64),
        jnp.full(n, taker_rate, jnp.int64),
    )
