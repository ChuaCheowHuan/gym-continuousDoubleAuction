"""A book series: the common form the calibration measures, whatever the source.

A `Series` is a book sampled at a fixed interval (one gym-CDA step per sample), the top `levels`
price levels a side, and the trades printed between samples. Prices are in ticks and sizes in
contracts, so a recorded book and a simulated one are measured in the same units. A `segment`
id per sample marks where the book was continuous: a recording's gap starts a new segment, and
no statistic spans two.

Three sources:

- `from_recording`: a `cda_rsi.live.recorder` directory of one feed, rebuilt with
  `live/book.py`'s parsers (Binance, Coinbase, Kraken), split into UTC days.
- `from_replay_csv`: a replay CSV (`market/convert.py`'s format). It has no trades, so the
  statistics that need trades are left out of its target.
- `simulate`: gym-CDA's exogenous market with background traders only (one passive agent seat,
  which never trades), sampled after every step.

`InstrumentMap` (`live/adapter.py`) fixes the units of a real book: one simulator tick is
`real_tick x ticks_per_sim_tick`, one contract is `size_per_contract` of the instrument.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import numpy as np


@dataclass
class Series:
    bid_px: np.ndarray  # [n, levels] ticks, best first, NaN where the book has no level
    bid_sz: np.ndarray  # [n, levels] contracts
    ask_px: np.ndarray
    ask_sz: np.ndarray
    segment: np.ndarray  # [n] int: samples in one segment are consecutive in time
    # Trades between sample i-1 and sample i carry index i.
    trade_i: np.ndarray = field(default_factory=lambda: np.zeros(0, int))
    trade_px: np.ndarray = field(default_factory=lambda: np.zeros(0))
    trade_sz: np.ndarray = field(default_factory=lambda: np.zeros(0))
    trade_sign: np.ndarray = field(default_factory=lambda: np.zeros(0))  # +1 buyer took the ask
    has_trades: bool = True
    label: str = ""

    def __len__(self) -> int:
        return int(self.bid_px.shape[0])

    @property
    def levels(self) -> int:
        return int(self.bid_px.shape[1])


class Builder:
    """Accumulates samples and trades into a `Series`."""

    def __init__(self, levels: int, tick: float, size_unit: float, has_trades: bool = True):
        self.levels = int(levels)
        self.tick = float(tick)
        self.size_unit = float(size_unit)
        self.has_trades = has_trades
        self.rows: List[np.ndarray] = []
        self.segment: List[int] = []
        self.trades: List[tuple] = []
        self._seg = 0
        self._pending: List[tuple] = []

    def trade(self, price: float, size: float, sign: int) -> None:
        self._pending.append((price / self.tick, size / self.size_unit, float(sign)))

    def gap(self) -> None:
        """The book is unknown from here: later samples start a new segment."""
        if self.segment and self.segment[-1] == self._seg:
            self._seg += 1
        self._pending.clear()

    def sample(self, bids: Sequence[tuple], asks: Sequence[tuple]) -> None:
        """One sample: `bids` and `asks` as (price, size), best first, in the source's units."""
        row = np.full((4, self.levels), np.nan)
        for j, (px, sz) in enumerate(list(bids)[: self.levels]):
            row[0, j], row[1, j] = px / self.tick, sz / self.size_unit
        for j, (px, sz) in enumerate(list(asks)[: self.levels]):
            row[2, j], row[3, j] = px / self.tick, sz / self.size_unit
        i = len(self.rows)
        self.rows.append(row)
        self.segment.append(self._seg)
        self.trades.extend((i, *t) for t in self._pending)
        self._pending.clear()

    def build(self, label: str = "") -> Series:
        n = len(self.rows)
        arr = np.stack(self.rows) if n else np.full((0, 4, self.levels), np.nan)
        tr = np.asarray(self.trades, dtype=float).reshape(-1, 4)
        return Series(
            bid_px=arr[:, 0],
            bid_sz=arr[:, 1],
            ask_px=arr[:, 2],
            ask_sz=arr[:, 3],
            segment=np.asarray(self.segment, dtype=int),
            trade_i=tr[:, 0].astype(int),
            trade_px=tr[:, 1],
            trade_sz=tr[:, 2],
            trade_sign=tr[:, 3],
            has_trades=self.has_trades,
            label=label,
        )


# --------------------------------------------------------------------------- recordings


def _day(t_ns: int) -> str:
    return datetime.fromtimestamp(t_ns / 1e9, tz=timezone.utc).strftime("%Y%m%d")


def from_events(
    events: Iterable[Any],
    interval_s: float,
    levels: int,
    tick: float,
    size_unit: float,
    exclude: Optional[Sequence[tuple]] = None,
) -> Dict[str, Series]:
    """`live/book.py` events -> one `Series` per UTC day, sampled every `interval_s`.

    Sample `i` is taken at `T_i` and holds the book after every update up to and including
    `T_i`, and the trades printed in `(T_(i-1), T_i]`. Sampling starts at the first
    known book; a `gap` event starts a new segment, and nothing is sampled until the next
    snapshot. `exclude`, a list of (start_ns, end_ns), drops the samples and trades inside those
    windows, as a gap does (the data rule: a test or open live window is never calibrated on).
    """
    step = int(interval_s * 1e9)
    builders: Dict[str, Builder] = {}
    state: Dict[str, Any] = {"next": None, "last": None}
    windows = list(exclude or [])

    def builder(t: int) -> Builder:
        day = _day(t)
        if day not in builders:
            builders[day] = Builder(levels, tick, size_unit)
        return builders[day]

    def flush(t: int) -> None:
        while state["next"] is not None and state["next"] < t:
            bids, asks = state["last"]
            builder(state["next"]).sample(bids, asks)
            state["next"] += step

    def gap() -> None:
        state["next"], state["last"] = None, None
        for b in builders.values():
            b.gap()

    for ev in events:
        t = int(ev.t_ns)
        if any(a <= t < b for a, b in windows):
            if state["next"] is not None:
                flush(t)
                gap()
            continue
        if ev.kind == "gap":
            flush(t)
            gap()
            continue
        if ev.kind == "trade":
            if state["next"] is not None:
                flush(t)
                builder(state["next"]).trade(ev.price, ev.size, 1 if ev.aggressor == "buy" else -1)
            continue
        if ev.kind != "book":
            continue
        flush(t)
        state["last"] = (ev.book.levels("bid", levels), ev.book.levels("ask", levels))
        if state["next"] is None:
            state["next"] = t + step
    return {day: b.build(label=day) for day, b in sorted(builders.items())}


def from_recording(
    root: str,
    feed: str,
    instrument: Any,
    interval_s: float = 1.0,
    exclude: Optional[Sequence[tuple]] = None,
) -> Dict[str, Series]:
    """A recorder directory's `feed`, rebuilt and split into UTC days (`Series` per day)."""
    from cda_rsi.live.book import parser_for
    from cda_rsi.live.sources import ReplaySource

    parser = parser_for(feed)
    events = parser.events(ReplaySource(root, feed).messages())
    tick = instrument.real_tick * instrument.ticks_per_sim_tick
    return from_events(
        events, interval_s, instrument.levels, tick, instrument.size_per_contract, exclude
    )


def from_replay_csv(path: str, instrument: Any, label: Optional[str] = None) -> Series:
    """A replay CSV, one row per sample; it holds no trades."""
    tick = instrument.real_tick * instrument.ticks_per_sim_tick
    b = Builder(instrument.levels, tick, instrument.size_per_contract, has_trades=False)
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        if "bid_px_1" not in (reader.fieldnames or []):
            raise ValueError(f"{path} is not a replay CSV (no bid_px_1 column); convert it first")
        for rec in reader:
            sides = []
            for side in ("bid", "ask"):
                lv = []
                for k in range(1, instrument.levels + 1):
                    px, sz = rec.get(f"{side}_px_{k}"), rec.get(f"{side}_sz_{k}")
                    if px in (None, "") or sz in (None, ""):
                        break
                    lv.append((float(px), float(sz)))
                sides.append(lv)
            b.sample(*sides)
    return b.build(label or os.path.splitext(os.path.basename(path))[0])


# --------------------------------------------------------------------------- the simulator

#: The simulator's fixed settings: one passive agent seat, tick 1, the Phase 1 price range.
SIM_ENV: Dict[str, Any] = {
    "num_of_agents": 1,
    "tick_size": 1,
    "terminal_valuation": "settlement",
    "initial_price_min": 50,
    "initial_price_max": 100,
}


def _pass():
    return {
        "category": np.int64(0),
        "order_slot": np.int64(0),
        "price": np.int64(0),
        "price_offset": np.int64(1),
        "size": np.array([0.0], dtype=np.float32),
    }


def simulate(
    exogenous: Mapping[str, Any], steps: int, seed: int, levels: int = 10, label: str = ""
) -> Series:
    """Background traders only, for `steps` steps; the book and the tape after each step."""
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    cfg = dict(SIM_ENV, max_step=int(steps), exogenous=dict(exogenous, enabled=True))
    env = continuousDoubleAuctionEnv(cfg)
    env.reset(seed=int(seed))
    tick = float(env.min_tick)
    b = Builder(levels, tick, 1.0)
    cursor = len(env.LOB.tape)
    act = _pass()
    for _ in range(int(steps)):
        _obs, _r, term, trunc, _info = env.step({a: act for a in env.agents})
        tape = env.LOB.tape
        for k in range(cursor, len(tape)):
            rec = tape[k]
            side = (rec.get("init_party") or {}).get("side")
            b.trade(float(rec["price"]), float(rec["quantity"]), 1 if side == "bid" else -1)
        cursor = len(tape)
        bids = [
            (float(p), float(env.LOB.bids.get_price_list(p).volume))
            for p in list(reversed(env.LOB.bids.prices))[:levels]
        ]
        asks = [
            (float(p), float(env.LOB.asks.get_price_list(p).volume))
            for p in list(env.LOB.asks.prices)[:levels]
        ]
        b.sample(bids, asks)
        if term["__all__"] or trunc["__all__"]:
            break
    return b.build(label or f"sim{seed}")


__all__ = [
    "Builder",
    "SIM_ENV",
    "Series",
    "from_events",
    "from_recording",
    "from_replay_csv",
    "simulate",
]
