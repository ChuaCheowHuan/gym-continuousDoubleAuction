"""The observation's public part: the counterpart of gym-CDA's `envs/exchg/state_helper.py`.

Each step the book is summarised into a snapshot (the top levels on each side), turned into a
frame (the snapshot plus the mid, the spread, the mid's return, and the trade flow since the last
frame), and the last `n_hist` frames are normalised against the current reference price and
concatenated: that stack is the public observation every agent sees.

Prices here are in price units (a tick count times the tick size), as gym-CDA's are, and the
arithmetic is float64 with the output cast to float32, as gym-CDA's is. Both of gym-CDA's book modes
are here: `grid` lays the book out on a fixed grid of ticks around the reference price, and
`levels` shows the snapshot itself, the `k_rows` best occupied levels of each side with their prices,
sizes and occupancy (issue #535). The private block, the trade tape and the bounds are here too.
"""

import math
from typing import NamedTuple

import jax
import numpy as np
import jax.numpy as jnp

from ... import config_loader
from ..account import money
from ..orderbook import orderbook as ob
from . import action_helper as ah

_F = jnp.float64
_BIG = jnp.int32(2**30)

#: Positions of the scalars appended to a frame (gym-CDA's `_FRAME_*`).
M, SPREAD_TICKS, MID_RETURN, SIGNED_VOLUME, TRADE_COUNT, TRADE_DIRECTION = range(6)
EXTRA_FIELDS = (
    "log_mid",
    "log1p_spread_ticks",
    "mid_return",
    "signed_volume",
    "log1p_trade_count",
    "trade_direction",
)


#: The rows of the raw snapshot, and of an emitted one in `levels` mode (gym-CDA's `BOOK_ROW_ORDER`).
BOOK_ROW_ORDER = ("bid_price", "bid_size", "ask_price", "ask_size", "bid_occupied", "ask_occupied")
#: The rows of an emitted snapshot in `grid` mode.
GRID_ROWS = ("bid_size", "ask_size")


class StateConfig(NamedTuple):
    k_rows: int
    n_hist: int
    extra_dim: int
    tick: float
    limit_max_size: float
    log_mid_centre: float
    midpoint_fallback: float
    position_scale: float
    time_left_horizon: int
    max_own_orders: int
    trade_history: int
    #: `levels` book mode (else `grid`)
    levels: bool = False

    @property
    def book_dim(self):
        return 6 * self.k_rows

    @property
    def book_rows(self):
        """Rows of an emitted snapshot's book: `BOOK_ROW_ORDER` in `levels` mode, two in `grid`."""
        return BOOK_ROW_ORDER if self.levels else GRID_ROWS

    @property
    def cells(self):
        """Cells per emitted row: the `k_rows` levels, or the `2 x k_rows + 1` ticks of the grid."""
        return self.k_rows if self.levels else 2 * self.k_rows + 1

    @property
    def snapshot_dim(self):
        return len(self.book_rows) * self.cells + self.extra_dim


def from_config(book_mode=None, trade_history=None, time_left_horizon=None) -> StateConfig:
    """The observation's settings from `config/`."""
    mode = ah.check_book_mode(
        config_loader.env_default("book_mode") if book_mode is None else book_mode
    )
    layout = config_loader.constants("observation_layout")
    n_prints = (
        config_loader.env_default("trade_history") if trade_history is None else trade_history
    )
    limit = int(layout["trade_history_max_length"])
    if isinstance(n_prints, bool) or not 0 <= int(n_prints) <= limit:
        raise ValueError(f"trade_history must be between 0 and {limit}; got {n_prints!r}")
    scale = float(config_loader.env_default("position_scale"))
    if scale <= 0:
        raise ValueError(f"position_scale must be > 0; got {scale!r}")
    horizon = (
        config_loader.env_default("max_step_max")
        if config_loader.env_default("episode_length_mode") == "random"
        else config_loader.env_default("max_step")
    )
    low = max(float(config_loader.env_default("initial_price_min")), 1e-12)
    high = max(float(config_loader.env_default("initial_price_max")), low)
    return StateConfig(
        k_rows=int(layout["k_rows"]),
        n_hist=int(config_loader.env_default("n_hist")),
        extra_dim=int(layout["extra_dim"]),
        tick=float(config_loader.env_default("tick_size")),
        limit_max_size=float(
            config_loader.env_default("mkt_max_size")
            * config_loader.env_default("limit_size_multiple")
        ),
        log_mid_centre=math.log(math.sqrt(low * high)),
        midpoint_fallback=float(
            config_loader.constant("price_anchor_fallbacks", "state_helper_midpoint")
        ),
        position_scale=scale,
        time_left_horizon=int(horizon if time_left_horizon is None else time_left_horizon),
        max_own_orders=int(config_loader.constant("action_space", "max_own_orders")),
        trade_history=int(n_prints),
        levels=mode == "levels",
    )


class StepTrades(NamedTuple):
    """The trades since the last frame, as a padded list (quantity 0 is unused)."""

    price: jax.Array  # float64 [T]
    qty: jax.Array  # float64 [T]
    buy: jax.Array  # bool [T]: the initiator was the buyer


class ObsState(NamedTuple):
    frames: jax.Array  # float64 [n_hist, book_dim + extra_dim], oldest first
    raw: jax.Array  # float64 [book_dim], the latest snapshot (gym-CDA's `agg_LOB_raw`)
    prev_mid: jax.Array  # float64 scalar, the previous frame's mid (0 before any)
    frame_no: jax.Array  # int32 scalar
    prints: (
        jax.Array
    )  # float64 [max(trade_history, 1), 3]: (frame, signed size, price), oldest first
    n_prints: jax.Array  # int32 scalar: how many rows of `prints` are live (the first ones)


def _levels(cfg: StateConfig, book, side):
    """The top `k_rows` price levels of one side: (price, size, occupied), best first."""
    k = cfg.k_rows
    price, qty = book.price[side], book.qty[side]
    live = qty > 0
    key = jnp.where(live, jnp.where(side == ob.BID, -price, price), _BIG)
    order = jnp.argsort(key, stable=True)
    p, q, ok = price[order], qty[order], live[order]
    new = jnp.concatenate([jnp.array([True]), p[1:] != p[:-1]]) & ok
    level = jnp.cumsum(new) - 1
    n = p.shape[0]
    size = jax.ops.segment_sum(jnp.where(ok, q, 0), jnp.where(ok, level, n - 1), num_segments=n)
    lvl_price = jax.ops.segment_max(
        jnp.where(ok, p, 0), jnp.where(ok, level, n - 1), num_segments=n
    )
    n_levels = new.sum()
    idx = jnp.arange(k)
    have = idx < n_levels
    ix = jnp.minimum(idx, n - 1)
    return (
        jnp.where(have, lvl_price[ix].astype(_F) * cfg.tick, 0.0),
        jnp.where(have, size[ix].astype(_F), 0.0),
        have.astype(_F),
    )


def snapshot(cfg: StateConfig, book):
    """gym-CDA's `set_agg_LOB` raw part: the top levels, `[bid price, bid size, ask price, ask size,
    bid occupied, ask occupied]` each `k_rows` long, in price units."""
    bp, bs, bo = _levels(cfg, book, ob.BID)
    ap, as_, ao = _levels(cfg, book, ob.ASK)
    return jnp.concatenate([bp, bs, ap, as_, bo, ao])


def level_ticks(cfg: StateConfig, raw):
    """The snapshot's (bid, ask) level prices in ticks, 0 where a level is empty: what a `levels`
    mode price code names (`action_helper.set_price`)."""
    k = cfg.k_rows
    return (
        jnp.rint(raw[0:k] / cfg.tick).astype(jnp.int32),
        jnp.rint(raw[2 * k : 3 * k] / cfg.tick).astype(jnp.int32),
    )


def l1_prices(cfg: StateConfig, raw):
    """(best bid, best ask), each 0 if its side is empty."""
    bid, ask = raw[0], raw[2 * cfg.k_rows]
    return jnp.where(bid > 0, bid, 0.0), jnp.where(ask > 0, ask, 0.0)


def mid_price(cfg: StateConfig, raw, last_price):
    """The midpoint of a two-sided book, else the last price, else the one side there is, else a
    fallback (gym-CDA's `mid_price`)."""
    bid, ask = l1_prices(cfg, raw)
    last = jnp.asarray(last_price, _F)
    return jnp.where(
        (bid > 0) & (ask > 0),
        (bid + ask) / 2.0,
        jnp.where(
            last > 0,
            last,
            jnp.where(bid > 0, bid, jnp.where(ask > 0, ask, cfg.midpoint_fallback)),
        ),
    )


def snap_to_tick(cfg: StateConfig, price):
    """Round half up to the tick grid, never below one tick (`_snap_to_tick`)."""
    n = jnp.floor(jnp.asarray(price, _F) / cfg.tick + 0.5)
    return jnp.maximum(n, 1.0) * cfg.tick


def reference_price(cfg: StateConfig, raw, last_price):
    """The price the action and the book grid hang from: the mid snapped to the tick."""
    return snap_to_tick(cfg, mid_price(cfg, raw, last_price))


def trade_flow(trades: StepTrades):
    """(signed volume, count, direction of the last trade): buyer-initiated volume counts positive,
    seller-initiated negative (gym-CDA's `_trade_flow`)."""
    valid = trades.qty > 0
    sign = jnp.where(trades.buy, 1.0, -1.0)
    signed = jnp.sum(jnp.where(valid, sign * trades.qty, 0.0))
    count = valid.sum().astype(_F)
    last = jnp.max(jnp.where(valid, jnp.arange(valid.shape[0]), -1))
    direction = jnp.where(last >= 0, sign[jnp.maximum(last, 0)], 0.0)
    return signed, count, direction


def make_frame(cfg: StateConfig, raw, last_price, prev_mid, trades: StepTrades):
    """The raw frame: the snapshot and its six scalars (gym-CDA's `agg_LOB_frame`)."""
    bid, ask = l1_prices(cfg, raw)
    m = mid_price(cfg, raw, last_price)
    spread = jnp.where((bid > 0) & (ask > 0), (ask - bid) / cfg.tick, 0.0)
    mid_return = jnp.where(prev_mid != 0, m / jnp.where(prev_mid != 0, prev_mid, 1.0) - 1.0, 0.0)
    signed, count, direction = trade_flow(trades)
    extras = jnp.stack([m, spread, mid_return, signed / cfg.limit_max_size, count, direction])
    return jnp.concatenate([raw, extras])


def normalise_frame(cfg: StateConfig, frame, reference, m_t=None):
    """A frame as the agent sees it, then its six scalars (gym-CDA's `_normalise_frame`).

    `grid` mode: the sizes of the bid and ask levels laid out on `2 x k_rows + 1` cells around
    `reference`, square-rooted and scaled. `levels` mode: the snapshot's six rows, prices as their
    fractional distance from `m_t` (the newest frame's mid, so a price that has not moved reads the
    same in every frame), sizes square-rooted and scaled, occupancy as it was."""
    k, cells = cfg.k_rows, cfg.cells
    book, extras = frame[: cfg.book_dim], frame[cfg.book_dim :]
    if cfg.levels:
        rows = _level_rows(cfg, book, jnp.asarray(m_t, _F))
    else:
        rows = []
        for price, size in (
            (book[0:k], book[k : 2 * k]),
            (book[2 * k : 3 * k], book[3 * k : 4 * k]),
        ):
            cell = k + jnp.rint((price - reference) / cfg.tick).astype(jnp.int32)
            ok = (price > 0) & (size > 0) & (cell >= 0) & (cell < cells)
            add = jnp.where(ok, jnp.sqrt(size / cfg.limit_max_size), 0.0)
            rows.append(jnp.zeros(cells, _F).at[jnp.where(ok, cell, 0)].add(add))
    spread = extras[SPREAD_TICKS]
    scalars = jnp.stack(
        [
            jnp.log(extras[M]) - cfg.log_mid_centre,
            jnp.where(spread > 0, jnp.log1p(jnp.maximum(0.0, spread)), 0.0),
            extras[MID_RETURN],
            extras[SIGNED_VOLUME],
            jnp.log1p(jnp.maximum(0.0, extras[TRADE_COUNT])),
            extras[TRADE_DIRECTION],
        ]
    )
    return jnp.concatenate(rows + [scalars]).astype(jnp.float32)


def _level_rows(cfg: StateConfig, book, m):
    """The six `levels` rows of one raw frame against the mid `m`: both price rows as the
    fractional distance from `m` (positive on both sides), sizes square-rooted and scaled, the
    occupancy as the frame took it."""
    k = cfg.k_rows
    bp, bs, ap, as_ = (book[i * k : (i + 1) * k] for i in range(4))

    def size(v):
        return jnp.where(v > 0, jnp.sqrt(v / cfg.limit_max_size), 0.0)

    return [
        jnp.where(bp > 0, (m - bp) / m, 0.0),
        size(bs),
        jnp.where(ap > 0, (ap - m) / m, 0.0),
        size(as_),
        book[4 * k : 6 * k],
    ]


def stack(cfg: StateConfig, frames, m_t):
    """The public observation: every frame in the history normalised against the current
    reference price, oldest first, as one float32 vector."""
    reference = snap_to_tick(cfg, m_t)
    return jax.vmap(lambda f: normalise_frame(cfg, f, reference, m_t))(frames).reshape(-1)


def reset_state(cfg: StateConfig, book, last_price, trades: StepTrades) -> ObsState:
    """The history at the start of an episode: the first frame repeated `n_hist` times."""
    raw = snapshot(cfg, book)
    frame = make_frame(cfg, raw, last_price, jnp.asarray(0.0, _F), trades)
    return ObsState(
        frames=jnp.tile(frame[None, :], (cfg.n_hist, 1)),
        raw=raw,
        prev_mid=frame[cfg.book_dim + M],
        frame_no=jnp.int32(0),
        prints=jnp.zeros((max(cfg.trade_history, 1), 3), _F),
        n_prints=jnp.int32(0),
    )


def prep_next_state(cfg: StateConfig, state: ObsState, book, last_price, trades: StepTrades):
    """After a step's orders: take the snapshot, push its frame onto the history, and return the
    new state and the stacked public observation (gym-CDA's `prep_next_state`)."""
    raw = snapshot(cfg, book)
    frame = make_frame(cfg, raw, last_price, state.prev_mid, trades)
    frames = jnp.concatenate([state.frames[1:], frame[None, :]], axis=0)
    m_t = frame[cfg.book_dim + M]
    frame_no = state.frame_no + 1
    prints, n_prints = state.prints, state.n_prints
    if cfg.trade_history:
        prints, n_prints = _push_prints(cfg, prints, n_prints, frame_no, trades)
    new = ObsState(frames, raw, m_t, frame_no, prints, n_prints)
    public = stack(cfg, frames, m_t)
    if cfg.trade_history:
        public = jnp.concatenate([public, trade_block(cfg, new, m_t)])
    return new, public


def _push_prints(cfg: StateConfig, prints, n_prints, frame_no, trades: StepTrades):
    """Append the step's trades (in order) to the tape of recent prints, keeping the newest
    `trade_history` of them (gym-CDA's `_prints` deque)."""
    n = prints.shape[0]
    valid_new = trades.qty > 0
    sign = jnp.where(trades.buy, 1.0, -1.0)
    new = jnp.stack(
        [jnp.full(trades.qty.shape, frame_no, _F), sign * trades.qty, trades.price], axis=1
    )
    old_valid = jnp.arange(n) < n_prints
    rows = jnp.concatenate([prints, new])
    valid = jnp.concatenate([old_valid, valid_new])
    rows = rows[jnp.argsort(~valid, stable=True)]  # live rows first, order kept
    count = valid.sum().astype(jnp.int32)
    start = jnp.maximum(count - n, 0)
    kept = rows[jnp.minimum(start + jnp.arange(n), rows.shape[0] - 1)]
    live = jnp.minimum(count, n)
    return jnp.where((jnp.arange(n) < live)[:, None], kept, 0.0), live


def trade_block(cfg: StateConfig, state: ObsState, m_t):
    """The recent prints as the agent sees them, newest first: signed square-root size, price
    relative to the mid in units of the book window, and log age (gym-CDA's `_trade_block`)."""
    n = state.prints.shape[0]
    window = cfg.tick * cfg.k_rows
    idx = state.n_prints - 1 - jnp.arange(n)
    row = state.prints[jnp.maximum(idx, 0)]
    signed, price, frame = row[:, 1], row[:, 2], row[:, 0]
    block = jnp.stack(
        [
            jnp.sign(signed) * jnp.sqrt(jnp.abs(signed) / cfg.limit_max_size),
            (price - m_t) / window,
            jnp.log1p(state.frame_no - frame),
        ],
        axis=1,
    )
    block = jnp.where((idx >= 0)[:, None], block, 0.0)
    return block[: cfg.trade_history].reshape(-1)


def own_book(cfg: StateConfig, book, me, reference, raw=None):
    """The agent's own resting size at each of `k_rows` levels on each side (square-rooted and
    scaled), and how many orders it has resting on each side (gym-CDA's `own_book`). In `grid` mode
    level d is `d` ticks from the reference price on the passive side; in `levels` mode it is the
    snapshot `raw`'s d-th occupied level, so it lines up with the public book's."""
    out, counts = [], []
    k = cfg.k_rows
    for side, sign in ((ob.BID, -1.0), (ob.ASK, 1.0)):
        mine = (book.owner[side] == me) & (book.qty[side] > 0)
        if cfg.levels:
            start = 0 if side == ob.BID else 2 * k
            ticks = jnp.rint(raw[start : start + k] / cfg.tick).astype(jnp.int32)
            hit = (book.price[side][None, :] == ticks[:, None]) & (ticks[:, None] > 0) & mine
            match = jnp.argmax(hit, axis=0)
            d = jnp.where(hit.any(axis=0), match, -1).astype(jnp.int32)
        else:
            d = jnp.rint(sign * (book.price[side].astype(_F) * cfg.tick - reference) / cfg.tick)
            d = d.astype(jnp.int32)
        ok = mine & (d >= 0) & (d < cfg.k_rows)
        qty = (
            jnp.zeros(cfg.k_rows, _F)
            .at[jnp.where(ok, d, 0)]
            .add(jnp.where(ok, book.qty[side].astype(_F), 0.0))
        )
        out.append(jnp.sqrt(qty / cfg.limit_max_size))
        counts.append(mine.sum())
    return out[0], out[1], counts[0], counts[1]


def private_state(
    cfg: StateConfig,
    acfg: ah.ActionConfig,
    book,
    accs,
    me,
    last_price,
    elapsed,
    allow_multiple,
    liquidation_steps_left=0,
):
    """One agent's private block (gym-CDA's `set_private_state`): its position, account fields
    over its starting NAV, the gap of its entry price to the mid, the time left, its own resting
    size per level and order count, whether an order was refused last step, and the action mask.
    `last_price` is in price units (0 for none); `elapsed` counts the steps taken."""
    scale = accs.init_nav[me].astype(_F)
    raw = snapshot(cfg, book)
    mid = mid_price(cfg, raw, last_price)
    reference = snap_to_tick(cfg, mid)
    vwap = accs.entry_vwap[me].astype(_F) / money.UNIT * cfg.tick
    vwap_vs_mid = jnp.where(vwap > 0, (mid - vwap) / mid, 0.0)
    horizon = float(cfg.time_left_horizon)
    left = jnp.maximum(0.0, 1.0 - jnp.asarray(elapsed, _F) / horizon) if horizon else 0.0
    base = jnp.stack(
        [
            jnp.tanh(accs.net_position[me].astype(_F) / cfg.position_scale),
            accs.position_val[me].astype(_F) / scale,
            accs.cash[me].astype(_F) / scale,
            accs.cash_on_hold[me].astype(_F) / scale,
            accs.nav[me].astype(_F) / scale,
            (accs.nav[me] - accs.max_nav[me]).astype(_F) / scale,
            vwap_vs_mid,
            accs.total_profit[me].astype(_F) / scale,
            left,
        ]
    )
    own_bid, own_ask, n_bid, n_ask = own_book(cfg, book, me, reference, raw)
    cap = float(cfg.max_own_orders)
    tail = jnp.stack(
        [
            jnp.minimum(1.0, n_bid / cap),
            jnp.minimum(1.0, n_ask / cap),
            (accs.num_unmatched_step[me] > 0).astype(_F),
        ]
    )
    last2 = jnp.rint(jnp.asarray(last_price, _F) / cfg.tick * 2).astype(jnp.int32)
    ref_ticks = jnp.rint(reference / cfg.tick).astype(jnp.int32)
    mask = ah.action_mask(
        acfg, book, accs, me, ref_ticks, last2, allow_multiple, liquidation_steps_left,
        level_ticks(cfg, raw),
    )  # fmt: skip
    return jnp.concatenate([base, own_bid, own_ask, tail, mask.astype(_F)]).astype(jnp.float32)


# --- the bounds the observation is clipped to ---------------------------------------------------

_TAPE_FIELDS = ("print_size", "print_price", "print_age")
_BASE_FIELDS = (
    "position", "position_val", "cash", "cash_on_hold", "nav", "drawdown", "vwap_vs_mid",
    "realised_pnl", "time_left",
)  # fmt: skip


def bounds(cfg: StateConfig):
    """(low, high) for every entry of the full observation, as float32 numpy arrays: the snapshot
    frames, the trade tape, then the private block (gym-CDA's `observation_bounds`)."""
    spec = config_loader.constants("observation_bounds")

    def pair(section, name):
        low, high = spec[section][name]
        if not low < high:
            raise ValueError(
                f"observation_bounds.{section}.{name} = {[low, high]} is not an interval"
            )
        return float(low), float(high)

    book = [pair("book", r) for r in cfg.book_rows]
    extra = [pair("extra", f) for f in EXTRA_FIELDS]
    snap_lo = np.concatenate([np.full(cfg.cells, lo) for lo, _ in book] + [[lo for lo, _ in extra]])
    snap_hi = np.concatenate([np.full(cfg.cells, hi) for _, hi in book] + [[hi for _, hi in extra]])
    tape = [pair("trade_history", f) for f in _TAPE_FIELDS]
    private = (
        [pair("private", f) for f in _BASE_FIELDS]
        + [pair("private", "own_size")] * (2 * cfg.k_rows)
        + [pair("private", "own_count")] * 2
        + [pair("private", "unmatched_last_step")]
        + [pair("private", "action_mask")] * 9
    )
    low = np.concatenate(
        [np.tile(snap_lo, cfg.n_hist), np.tile([lo for lo, _ in tape], cfg.trade_history)]
        + [[lo for lo, _ in private]]
    )
    high = np.concatenate(
        [np.tile(snap_hi, cfg.n_hist), np.tile([hi for _, hi in tape], cfg.trade_history)]
        + [[hi for _, hi in private]]
    )
    return low.astype(np.float32), high.astype(np.float32)


def observation(cfg: StateConfig, public, private):
    """One agent's observation: the public part and its private block, clipped to the bounds, and
    how many entries the clip changed (gym-CDA's `set_next_state`, `num_obs_clipped_step`)."""
    low, high = bounds(cfg)
    obs = jnp.concatenate([public, private]).astype(jnp.float32)
    clipped = jnp.clip(obs, jnp.asarray(low), jnp.asarray(high))
    return clipped, jnp.sum(clipped != obs).astype(jnp.int32)
