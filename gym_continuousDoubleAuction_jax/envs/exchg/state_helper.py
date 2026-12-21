"""The observation's public part: the counterpart of gym-CDA's `envs/exchg/state_helper.py`.

Each step the book is summarised into a snapshot (the top levels on each side), turned into a
frame (the snapshot plus the mid, the spread, the mid's return, and the trade flow since the last
frame), and the last `n_hist` frames are normalised against the current reference price and
concatenated: that stack is the public observation every agent sees.

Prices here are in price units (a tick count times the tick size), as gym-CDA's are, and the
arithmetic is float64 with the output cast to float32, as gym-CDA's is. Only the `grid` book mode
is ported (in it the book is laid out on a fixed grid of ticks around the reference price); the
`levels` mode and the private part of the observation come later in Phase 3b.
"""

import math
from typing import NamedTuple

import jax
import jax.numpy as jnp

from ... import config_loader
from ..orderbook import orderbook as ob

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


class StateConfig(NamedTuple):
    k_rows: int
    n_hist: int
    extra_dim: int
    tick: float
    limit_max_size: float
    log_mid_centre: float
    midpoint_fallback: float

    @property
    def book_dim(self):
        return 6 * self.k_rows

    @property
    def cells(self):
        return 2 * self.k_rows + 1

    @property
    def snapshot_dim(self):
        return 2 * self.cells + self.extra_dim


def from_config(book_mode=None) -> StateConfig:
    """The observation's settings from `config/`, refusing what is not ported."""
    mode = config_loader.env_default("book_mode") if book_mode is None else book_mode
    if mode != "grid":
        raise NotImplementedError(f"book_mode {mode!r}: only 'grid' is ported (register entry 30)")
    layout = config_loader.constants("observation_layout")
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


def normalise_frame(cfg: StateConfig, frame, reference):
    """A frame as the agent sees it, in grid mode: the sizes of the bid and ask levels laid out on
    `2 x k_rows + 1` cells around `reference`, square-rooted and scaled, then six scalars."""
    k, cells = cfg.k_rows, cfg.cells
    book, extras = frame[: cfg.book_dim], frame[cfg.book_dim :]
    rows = []
    for price, size in ((book[0:k], book[k : 2 * k]), (book[2 * k : 3 * k], book[3 * k : 4 * k])):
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


def stack(cfg: StateConfig, frames, m_t):
    """The public observation: every frame in the history normalised against the current
    reference price, oldest first, as one float32 vector."""
    reference = snap_to_tick(cfg, m_t)
    return jax.vmap(lambda f: normalise_frame(cfg, f, reference))(frames).reshape(-1)


def reset_state(cfg: StateConfig, book, last_price, trades: StepTrades) -> ObsState:
    """The history at the start of an episode: the first frame repeated `n_hist` times."""
    raw = snapshot(cfg, book)
    frame = make_frame(cfg, raw, last_price, jnp.asarray(0.0, _F), trades)
    return ObsState(
        frames=jnp.tile(frame[None, :], (cfg.n_hist, 1)),
        raw=raw,
        prev_mid=frame[cfg.book_dim + M],
        frame_no=jnp.int32(0),
    )


def prep_next_state(cfg: StateConfig, state: ObsState, book, last_price, trades: StepTrades):
    """After a step's orders: take the snapshot, push its frame onto the history, and return the
    new state and the stacked public observation (gym-CDA's `prep_next_state`)."""
    raw = snapshot(cfg, book)
    frame = make_frame(cfg, raw, last_price, state.prev_mid, trades)
    frames = jnp.concatenate([state.frames[1:], frame[None, :]], axis=0)
    m_t = frame[cfg.book_dim + M]
    new = ObsState(frames, raw, m_t, state.frame_no + 1)
    return new, stack(cfg, frames, m_t)
