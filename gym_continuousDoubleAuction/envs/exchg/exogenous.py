"""The `exogenous` config key: a hidden fundamental and traders that do not learn (docs/31).

A league of learning agents trading only with each other is a closed zero-sum game: there is
no value for the book to discover and no flow from outside, so the only "information" in the
book is the other agents' behaviour (docs/13 section 1, cda_rsi's research plan section 4).
This module adds what such a market lacks, behind one key that is off by default:

* a **fundamental** value per step, hidden from every observation: a mean-reverting price
  with jumps (`ou_jump`), or the mid of a recorded book (`replay`);
* **background traders**, each an ordinary `Trader` with its own account after the agents in
  ID order, so the ledger, the cash checks, liquidation and NAV conservation all cover them:
  noise takers, informed takers who see the fundamental late and noisy, and market makers
  whose quotes move against their inventory (Kyle's price impact);
* a **replay** trader that reposts a recorded order book every step (`replay.path`).

`terminal_valuation: "settlement"` pays an open position at the fundamental on the last
step, which is how a cash-settled future expires.

Every draw comes from one generator seeded from the env's at reset, and only when the key is
enabled, so a run with it off draws exactly what it drew before.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from functools import lru_cache
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np

from ..agent.trader import Trader

#: Accepted values of `exogenous.fundamental.process`.
PROCESSES = ("ou_jump", "replay")
#: Accepted values of `exogenous.replay.start`.
REPLAY_STARTS = ("random", "first")
#: The background trader kinds, in the order their IDs are assigned.
KINDS = ("market_makers", "informed_traders", "noise_traders")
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


# ----------------------------------------------------------------------------- replay data


@dataclass(frozen=True)
class BookFrames:
    """A recorded book: `levels` price and size columns per side, one row per step.

    Prices are in the recording's units, best first; a level the recording lacks is NaN.
    """

    bid_px: np.ndarray
    bid_sz: np.ndarray
    ask_px: np.ndarray
    ask_sz: np.ndarray

    def __len__(self) -> int:
        return int(self.bid_px.shape[0])

    def mid(self, row: int) -> float:
        """The recorded mid of `row`: the touch midpoint, else whichever side exists."""
        bid, ask = self.bid_px[row, 0], self.ask_px[row, 0]
        if np.isfinite(bid) and np.isfinite(ask):
            return float((bid + ask) / 2)
        if np.isfinite(bid):
            return float(bid)
        if np.isfinite(ask):
            return float(ask)
        raise ValueError(f"replay row {row} has an empty book.")


@lru_cache(maxsize=8)
def load_frames(path: str, levels: int) -> BookFrames:
    """Read a replay CSV (docs/31 section 4): `bid_px_k`, `bid_sz_k`, `ask_px_k`, `ask_sz_k`.

    k runs from 1; levels beyond what the file has are NaN, and an empty cell is NaN. Other
    columns (a timestamp, say) are ignored. Cached per path, since every reset of every env
    in a process reads the same file.
    """
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"replay file {path} has no rows.")
    columns = set(rows[0])
    if "bid_px_1" not in columns or "ask_px_1" not in columns:
        raise ValueError(f"replay file {path} needs bid_px_1 and ask_px_1 columns.")

    def table(name: str) -> np.ndarray:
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

    frames = BookFrames(table("bid_px"), table("bid_sz"), table("ask_px"), table("ask_sz"))
    for row in range(len(frames)):
        frames.mid(row)  # raises on an empty row, at load rather than mid-episode
    return frames


# ----------------------------------------------------------------------------- prices


def _on_grid(price: float, tick: Decimal, rounding: str) -> Decimal:
    """`price` on the tick grid, rounded down (`ROUND_FLOOR`) or up, at least one tick."""
    snapped = (Decimal(repr(float(price))) / tick).to_integral_value(rounding=rounding) * tick
    return max(snapped, tick)


@dataclass
class _Seat:
    kind: str
    trader: Trader


class ExogenousMarket:
    """The fundamental and the background traders of one env (docs/31).

    Built once with the env; `reset` starts an episode and `before_actions` runs each step
    before the agents' orders, returning the takers' orders for the step's shuffle.
    """

    def __init__(self, cfg: Mapping[str, Any], first_id: int, fees: Tuple[Any, Any, bool]):
        self.cfg = cfg
        maker_fee, taker_fee, multiple = fees
        self.seats: List[_Seat] = []
        groups = [(kind, cfg[kind]["count"], cfg[kind]["cash"]) for kind in KINDS]
        if cfg["replay"]["path"]:
            groups.append(("replay", 1, cfg["replay"]["cash"]))
        next_id = first_id
        for kind, count, cash in groups:
            for _ in range(count):
                trader = Trader(next_id, cash, maker_fee, taker_fee, multiple)
                self.seats.append(_Seat(kind, trader))
                next_id += 1
        self.cash: Dict[int, Any] = {
            s.trader.ID: (cfg["replay"]["cash"] if s.kind == "replay" else cfg[s.kind]["cash"])
            for s in self.seats
        }
        self.frames: Optional[BookFrames] = (
            load_frames(cfg["replay"]["path"], cfg["replay"]["levels"])
            if cfg["replay"]["path"]
            else None
        )
        self.rng = np.random.default_rng(0)
        self.size_rng = np.random.default_rng(0)
        self.anchor = 0.0
        self.path: List[float] = []
        self.row0 = 0
        self.mm_anchor: Dict[int, float] = {}

    @property
    def traders(self) -> List[Trader]:
        return [s.trader for s in self.seats]

    # ------------------------------------------------------------------ the fundamental

    @property
    def value(self) -> float:
        """The fundamental at the step being completed (the last one drawn)."""
        return self.path[-1]

    def _replay_value(self, env: Any, step: int) -> float:
        assert self.frames is not None
        row = min(self.row0 + step, len(self.frames) - 1)
        return self.frames.mid(row) * self.cfg["replay"]["price_scale"]

    def _advance(self, env: Any) -> None:
        fun = self.cfg["fundamental"]
        if fun["process"] == "replay":
            self.path.append(self._replay_value(env, len(self.path)))
            return
        tick = float(env.min_tick)
        v = self.path[-1]
        v += fun["mean_reversion"] * (self.anchor - v)
        v += fun["volatility_ticks"] * tick * float(self.rng.standard_normal())
        if self.rng.random() < fun["jump_prob"]:
            v += fun["jump_ticks"] * tick * float(self.rng.standard_normal())
        self.path.append(max(v, tick))

    def expected_settlement(self, env: Any, seen: float) -> float:
        """What the settlement value is expected to be, given the fundamental is `seen` now.

        The fundamental reverts to the anchor at `mean_reversion` per step, so by the end of
        the episode a deviation has decayed by `(1 - mean_reversion) ** steps_left`; the
        jumps and the noise have mean zero. A replayed fundamental has no model: `seen`.
        """
        fun = self.cfg["fundamental"]
        if fun["process"] == "replay":
            return seen
        steps_left = max(0, int(env.episode_horizon) - len(self.path) + 1)
        decay = (1 - fun["mean_reversion"]) ** steps_left
        return self.anchor + (seen - self.anchor) * decay

    # ------------------------------------------------------------------ the episode

    def reset(self, env: Any) -> None:
        """Start an episode: seed, draw the replay start, set the anchor, post the quotes."""
        seed = int(env.np_random.integers(2**63))
        self.rng = np.random.default_rng(seed)
        # Informed sizes under size_mode "uniform" come from their own stream, so the
        # fundamental and the other traders draw exactly what they draw under "max".
        self.size_rng = np.random.default_rng([seed, 1])
        if self.frames is not None:
            n = len(self.frames)
            horizon = int(env.episode_horizon)
            last = max(0, n - horizon - 1)
            self.row0 = (
                int(self.rng.integers(last + 1)) if self.cfg["replay"]["start"] == "random" else 0
            )
            mid = self.frames.mid(self.row0) * self.cfg["replay"]["price_scale"]
            env.last_price = float(_on_grid(mid, Decimal(str(env.min_tick)), "ROUND_HALF_UP"))
        self.anchor = float(env.last_price)
        if self.cfg["fundamental"]["process"] == "replay":
            self.path = [self._replay_value(env, 0)]
        else:
            self.path = [self.anchor]
        self.mm_anchor = {s.trader.ID: self.anchor for s in self.seats}
        self._quote(env, step=0)

    def before_actions(self, env: Any) -> List[Dict[str, Any]]:
        """Advance the fundamental, requote the makers, and return the takers' orders.

        Called at the top of `step` (whose index is `env.t_step`): the makers and the replay
        book refresh first, as fast liquidity does, then the takers' market orders join the
        agents' in the step's shuffle.
        """
        self._advance(env)
        self._quote(env, step=env.t_step + 1)
        orders: List[Dict[str, Any]] = []
        for seat in self.seats:
            if seat.kind == "noise_traders":
                orders.extend(self._noise(seat.trader))
            elif seat.kind == "informed_traders":
                orders.extend(self._informed(env, seat.trader))
        return orders

    # ------------------------------------------------------------------ the traders

    def _quote(self, env: Any, step: int) -> None:
        for seat in self.seats:
            if seat.kind == "market_makers":
                self._make(env, seat.trader)
            elif seat.kind == "replay":
                self._replay(env, seat.trader, step)
        env.invalidate_snapshot()

    def _make(self, env: Any, trader: Trader) -> None:
        """Requote `levels` a side around the anchor moved against inventory (Kyle's lambda)."""
        mm = self.cfg["market_makers"]
        tick = Decimal(str(env.min_tick))
        inventory = int(trader.acc.net_position)
        centre = self.mm_anchor[trader.ID] - mm["inventory_skew_ticks"] * float(tick) * inventory
        trader.cancel_all_orders(env.LOB)
        half = mm["half_spread_ticks"]
        best_bid = _on_grid(centre - half * float(tick), tick, ROUND_FLOOR)
        best_ask = _on_grid(centre + half * float(tick), tick, ROUND_CEILING)
        if best_ask <= best_bid:
            best_ask = best_bid + tick
        for k in range(mm["levels"]):
            self._post(env, trader, "bid", mm["level_size"], best_bid - k * tick)
            self._post(env, trader, "ask", mm["level_size"], best_ask + k * tick)

    def _replay(self, env: Any, trader: Trader, step: int) -> None:
        """Cancel the replay trader's book and post row `row0 + step` of the recording."""
        assert self.frames is not None
        rep = self.cfg["replay"]
        tick = Decimal(str(env.min_tick))
        row = min(self.row0 + step, len(self.frames) - 1)
        trader.cancel_all_orders(env.LOB)
        f = self.frames
        for side, px, sz, rounding in (
            ("bid", f.bid_px, f.bid_sz, ROUND_FLOOR),
            ("ask", f.ask_px, f.ask_sz, ROUND_CEILING),
        ):
            for k in range(rep["levels"]):
                p, q = px[row, k], sz[row, k]
                if not (np.isfinite(p) and np.isfinite(q)):
                    continue
                size = int(round(q * rep["size_scale"]))
                if size >= 1:
                    self._post(
                        env, trader, side, size, _on_grid(p * rep["price_scale"], tick, rounding)
                    )

    @staticmethod
    def _post(env: Any, trader: Trader, side: str, size: int, price: Decimal) -> None:
        if price <= 0:
            return
        trader.place_order("limit", side, int(size), float(price), env.LOB, env.traders)

    def _noise(self, trader: Trader) -> List[Dict[str, Any]]:
        cfg = self.cfg["noise_traders"]
        if self.rng.random() >= cfg["arrival_prob"]:
            return []
        side = "bid" if self.rng.random() < 0.5 else "ask"
        size = int(self.rng.integers(1, cfg["max_size"] + 1))
        return [_market(trader, side, size)]

    def _informed(self, env: Any, trader: Trader) -> List[Dict[str, Any]]:
        cfg = self.cfg["informed_traders"]
        tick = float(env.min_tick)
        seen = self.path[max(0, len(self.path) - 1 - cfg["lag_steps"])]
        seen += cfg["signal_noise_ticks"] * tick * float(self.rng.standard_normal())
        signal = self.expected_settlement(env, seen)
        position = int(trader.acc.net_position)
        bid, ask = env.LOB.get_best_bid(), env.LOB.get_best_ask()
        edge = cfg["threshold_ticks"] * tick
        want = cfg["max_size"]
        if cfg["size_mode"] == "uniform":
            want = int(self.size_rng.integers(1, cfg["max_size"] + 1))
        if ask is not None and signal - float(ask) >= edge:
            room = cfg["max_position"] - position
            size = min(want, room, int(env.LOB.asks.get_price_list(ask).volume))
            if size >= 1:
                return [_market(trader, "bid", size)]
        if bid is not None and float(bid) - signal >= edge:
            room = cfg["max_position"] + position
            size = min(want, room, int(env.LOB.bids.get_price_list(bid).volume))
            if size >= 1:
                return [_market(trader, "ask", size)]
        return []


def _market(trader: Trader, side: str, size: int) -> Dict[str, Any]:
    """A market order in the decoded-action shape `do_actions` takes."""
    return {
        "ID": f"agent_{trader.ID}",
        "type": "market",
        "side": side,
        "size": int(size),
        "price": -1.0,
        "slot": 0,
    }
