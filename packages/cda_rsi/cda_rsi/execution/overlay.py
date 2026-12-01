"""The risk and execution overlay (plan §7.1.5): between a policy's action and the order.

The trained module (the *alpha*) still produces gym-CDA's action: five heads, `category`,
`order_slot`, `price`, `price_offset` and `size`. The overlay rewrites that action before it
reaches a market, under one parameter set φ:

- **sizing**: `size_mult` (at most 1) scales every order down; `vol_budget` caps an order at
  `vol_budget / sigma` contracts, `sigma` being the standard deviation of the price change per
  step, in ticks, over the last `vol_window` steps;
- **inventory**: past `inv_soft` contracts, orders that add to the position shrink (to zero at
  `max_position`, or as `inv_soft / |position|` without one), and `inv_skew` moves them
  `inv_skew` ticks more passive per `inv_soft` contracts held, and reducing orders as far the
  other way;
- **placement**: `passive_ticks` moves every limit order that many ticks back from the
  reference; `offset_mode` overrides the price-offset head; `market_to_limit` sends a market
  order as a limit order one tick through the reference; `min_rest` holds a cancel or modify
  until the side's last order has rested that many steps; `requote_every` allows a new limit
  order on a side at most once in that many steps; `slice_max` cuts an order larger than that
  and sends the rest, a slice at a time, on the following steps the alpha passes;
- **limits**: `max_position` (contracts, counting resting orders on the adding side),
  `max_notional` (a multiple of capital), `max_loss` (a fraction of capital: past it only
  orders that reduce the position go through) and a drawdown throttle that cuts the size of
  adding orders linearly from `dd_start` to `dd_start + dd_cut` below the peak NAV.

A setting of 0 turns a mechanism off (`size_mult` 1, `requote_every` 1, `offset_mode`
"keep" and `market_to_limit` false are the neutral values). `DEFAULT` is Phase 6's hand-set
limits (`live/risk.py`: a 2% loss stop, no position or notional cap) and no sizing or placement
change: the arm the RQ12 gate compares against.

One implementation, three places: the candidate's seat in the evaluator (`Overlaid`, behind
the evaluator patch that pins this file's hash), Phase 6's shadow runner and Phase 7's service
(`AgentStrategy(overlay=...)`). The overlay sees a `View` (its own account, resting orders, the
reference price and the env's action scales), never the market's other traders, so the same
code runs on a simulator and on a live book. `view_from_env` and `view_from_broker` build it.

The overlay never makes an order larger or opposite in side; it can only shrink, delay,
slice, reprice or drop. It makes an order more aggressive only where φ says so: `offset_mode`,
`market_to_limit`, and `inv_skew` on an order that reduces the position. Cancels go through
once the loss stop is hit, since they only reduce risk.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

# gym-CDA action categories (evaluator/opponents.py).
PASS = 0
_SIDE = {1: "bid", 2: "bid", 3: "bid", 4: "bid", 5: "ask", 6: "ask", 7: "ask", 8: "ask"}
_TYPE = {1: "market", 2: "limit", 3: "modify", 4: "cancel"}
_TYPE.update({k + 4: v for k, v in list(_TYPE.items())})
OFFSET_MODES = ("keep", "passive", "join", "aggressive")

#: φ: name -> (type, low, high, default). `choice` entries list their values in `low`.
SPACE: Dict[str, tuple] = {
    "size_mult": ("float", 0.05, 1.0, 1.0),
    "vol_window": ("int", 4, 64, 16),
    "vol_budget": ("float", 0.0, 200.0, 0.0),
    "inv_soft": ("int", 0, 2000, 0),
    "inv_skew": ("float", 0.0, 3.0, 0.0),
    "passive_ticks": ("int", 0, 5, 0),
    "offset_mode": ("choice", OFFSET_MODES, None, "keep"),
    "market_to_limit": ("choice", (False, True), None, False),
    "min_rest": ("int", 0, 20, 0),
    "requote_every": ("int", 1, 20, 1),
    "slice_max": ("int", 0, 500, 0),
    "max_position": ("int", 0, 5000, 0),
    "max_notional": ("float", 0.0, 10.0, 0.0),
    "max_loss": ("float", 0.0, 0.2, 0.02),
    "dd_start": ("float", 0.0, 0.1, 0.0),
    "dd_cut": ("float", 0.0, 0.2, 0.0),
}

#: Phase 6's hand-set limits and no sizing or placement change.
DEFAULT: Dict[str, Any] = {k: v[3] for k, v in SPACE.items()}

#: What an all-neutral φ looks like: the overlay changes no action (`test_neutral_is_identity`).
NEUTRAL: Dict[str, Any] = dict(DEFAULT, max_loss=0.0)


class InvalidPhi(ValueError):
    pass


def validate(phi: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """A complete φ: `DEFAULT` with `phi`'s keys over it, each checked against `SPACE`."""
    phi = dict(phi or {})
    unknown = set(phi) - set(SPACE)
    if unknown:
        raise InvalidPhi(f"unknown overlay settings {sorted(unknown)}; known: {sorted(SPACE)}")
    out = dict(DEFAULT)
    for k, v in phi.items():
        kind, lo, hi, _ = SPACE[k]
        if kind == "choice":
            if v not in lo:
                raise InvalidPhi(f"{k} must be one of {list(lo)}, got {v!r}")
            out[k] = v
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise InvalidPhi(f"{k} must be a number, got {v!r}")
        if kind == "int" and float(v) != int(v):
            raise InvalidPhi(f"{k} must be a whole number, got {v!r}")
        if not lo <= v <= hi:
            raise InvalidPhi(f"{k} must be in [{lo}, {hi}], got {v!r}")
        out[k] = int(v) if kind == "int" else float(v)
    return out


# --------------------------------------------------------------------------- the unit cube


def encode(phi: Mapping[str, Any], keys: Sequence[str]) -> np.ndarray:
    """`phi`'s `keys` as a point of [0, 1]^len(keys), for the search."""
    phi = validate(phi)
    x = []
    for k in keys:
        kind, lo, hi, _ = SPACE[k]
        if kind == "choice":
            n = len(lo)
            x.append((lo.index(phi[k]) + 0.5) / n)
        else:
            x.append((float(phi[k]) - lo) / (hi - lo))
    return np.asarray(x, dtype=float)


def decode(x: Sequence[float], keys: Sequence[str], base: Optional[Mapping] = None) -> Dict:
    """A point of the cube back to a valid φ (ints rounded, choices binned, clipped)."""
    phi = validate(base)
    for k, u in zip(keys, x):
        u = min(1.0, max(0.0, float(u)))
        kind, lo, hi, _ = SPACE[k]
        if kind == "choice":
            phi[k] = lo[min(len(lo) - 1, int(u * len(lo)))]
        elif kind == "int":
            phi[k] = int(round(lo + u * (hi - lo)))
        else:
            phi[k] = float(lo + u * (hi - lo))
    return validate(phi)


# --------------------------------------------------------------------------- the view


@dataclass
class View:
    """What the overlay may see: its own account and the env's action scales (sim units)."""

    position: float
    resting_bid: float
    resting_ask: float
    nav: float
    capital: float
    price: float
    tick: float
    min_size: int
    market_mul: float
    limit_mul: float
    size_low: float
    size_high: float
    k_rows: int
    offset_n: int


def _scales(env) -> Dict[str, Any]:
    act = env._act
    return {
        "tick": float(env.min_tick),
        "min_size": int(env.min_size),
        "market_mul": float(env.mkt_size_mul),
        "limit_mul": float(env.limit_size_mul),
        "size_low": float(act["size_low"]),
        "size_high": float(act["size_high"]),
        "k_rows": int(env.k_rows),
        "offset_n": int(act["price_offset_n"]),
    }


def view_from_env(env, index: int) -> View:
    """The view of seat `index` in a gym-CDA env (the evaluator's seat)."""
    trader = env.traders[index]
    rest = {}
    for side, tree in (("bid", env.LOB.bids), ("ask", env.LOB.asks)):
        rest[side] = float(
            sum(int(o.quantity) for o in tree.order_map.values() if o.trade_id == trader.ID)
        )
    price = float(env.reference_price()) if hasattr(env, "reference_price") else 0.0
    return View(
        position=float(trader.acc.net_position),
        resting_bid=rest["bid"],
        resting_ask=rest["ask"],
        nav=float(trader.acc.nav),
        capital=float(env.init_cash),
        price=price or float(env.last_price),
        **_scales(env),
    )


def view_from_broker(env, broker, inst, mid: float) -> View:
    """The view of a live or shadow account, in the mirror env's units (`live/adapter.py`).

    `env` is the adapter's mirror env (it holds the action scales the agent trained with),
    `inst` its `InstrumentMap`, `broker` the shadow broker, ledger or paper account."""
    rest = {s: sum(inst.contracts(o.remaining) for o in broker.resting(s)) for s in ("bid", "ask")}
    return View(
        position=float(inst.contracts(broker.position)),
        resting_bid=float(rest["bid"]),
        resting_ask=float(rest["ask"]),
        nav=float(broker.nav(mid)),
        capital=float(broker.capital),
        price=float(inst.to_sim_price(mid)),
        **_scales(env),
    )


# --------------------------------------------------------------------------- the overlay

COUNTERS = (
    "actions",
    "unchanged",
    "resized",
    "repriced",
    "blocked",
    "held",
    "sliced",
    "slices_sent",
    "loss_stop_steps",
)


def _act(category, slot, price, offset, size) -> Dict[str, Any]:
    return {
        "category": np.int64(category),
        "order_slot": np.int64(slot),
        "price": np.int64(price),
        "price_offset": np.int64(offset),
        "size": np.array([size], dtype=np.float32),
    }


def _scalar(v, default=0):
    if v is None:
        return default
    return np.asarray(v).reshape(-1)[0].item()


class Overlay:
    """φ applied to a stream of actions. `reset()` at the start of an episode or window."""

    def __init__(self, phi: Optional[Mapping[str, Any]] = None):
        self.phi = validate(phi)
        self.counts: Dict[str, int] = {}
        self.reset()

    def reset(self) -> None:
        p = self.phi
        self.t = 0
        self.prices: deque = deque(maxlen=int(p["vol_window"]) + 1)
        self.peak: Optional[float] = None
        self.last_place = {"bid": -(10**9), "ask": -(10**9)}
        self.queue: Optional[Dict[str, Any]] = None  # {"act", "left"} of a sliced order
        self.counts = {k: 0 for k in COUNTERS}

    # -- pieces ----------------------------------------------------------------------------

    def _sigma_ticks(self, tick: float) -> Optional[float]:
        if len(self.prices) < self.prices.maxlen:
            return None
        d = np.diff(np.asarray(self.prices, dtype=float)) / (tick or 1.0)
        return float(d.std())

    @staticmethod
    def _qty(frac: float, typ: str, v: View) -> int:
        mul = v.market_mul if typ == "market" else v.limit_mul
        f = min(v.size_high, max(v.size_low, float(frac)))
        return int(np.rint(f * mul)) + int(v.min_size)

    @staticmethod
    def _frac(qty: int, typ: str, v: View) -> float:
        mul = v.market_mul if typ == "market" else v.limit_mul
        return (int(qty) - int(v.min_size)) / mul if mul else 0.0

    def _adds(self, side: str, v: View) -> bool:
        return (side == "bid" and v.position >= 0) or (side == "ask" and v.position <= 0)

    def _cap(self, v: View) -> float:
        """The largest position, in contracts, the limits allow (inf without one)."""
        p = self.phi
        cap = math.inf
        if p["max_position"]:
            cap = min(cap, float(p["max_position"]))
        if p["max_notional"] and v.price > 0:
            cap = min(cap, p["max_notional"] * v.capital / v.price)
        return cap

    def _room(self, side: str, adds: bool, stopped: bool, v: View) -> float:
        """Contracts an order on `side` may have. An adding order fills the room left under
        the cap, counting the side's resting orders. A reducing order may close the position
        and, unless the loss stop is on, open the other way up to the cap."""
        rest = v.resting_bid if side == "bid" else v.resting_ask
        cap = self._cap(v)
        if adds:
            return cap - abs(v.position) - rest
        return abs(v.position) + (0.0 if stopped else max(0.0, cap - rest))

    def _size_factor(self, adds: bool, v: View) -> float:
        p = self.phi
        f = float(p["size_mult"])
        if not adds:
            return f
        a = abs(v.position)
        if p["inv_soft"] and a > p["inv_soft"]:
            if p["max_position"] and p["max_position"] > p["inv_soft"]:
                f *= max(0.0, (p["max_position"] - a) / (p["max_position"] - p["inv_soft"]))
            else:
                f *= p["inv_soft"] / a
        if p["dd_cut"] and self.peak and v.capital:
            dd = (self.peak - v.nav) / v.capital
            f *= min(1.0, max(0.0, 1.0 - (dd - p["dd_start"]) / p["dd_cut"]))
        return f

    def _stopped(self, v: View) -> bool:
        p = self.phi
        return bool(p["max_loss"]) and (v.capital - v.nav) / v.capital >= p["max_loss"]

    # -- the call ----------------------------------------------------------------------------

    def apply(self, action: Mapping[str, Any], v: View) -> Dict[str, Any]:
        """The action to send instead of `action`, given the view before this step."""
        self.t += 1
        self.prices.append(float(v.price))
        self.peak = v.nav if self.peak is None else max(self.peak, v.nav)
        self.counts["actions"] += 1
        stopped = self._stopped(v)
        if stopped:
            self.counts["loss_stop_steps"] += 1
        cat = int(_scalar(action.get("category"), PASS))
        if cat == PASS:
            if self.queue is not None:
                return self._send_slice(v, stopped)
            self.counts["unchanged"] += 1
            return dict(action)
        self.queue = None  # a new decision replaces what was left of a sliced order
        side, typ = _SIDE[cat], _TYPE[cat]
        slot = int(_scalar(action.get("order_slot"), 0))
        if typ == "cancel":
            if not stopped and self.t - self.last_place[side] < self.phi["min_rest"]:
                return self._hold()
            self.counts["unchanged"] += 1
            return dict(action)
        price = int(_scalar(action.get("price"), 0))
        offset = int(_scalar(action.get("price_offset"), v.offset_n // 2))
        qty = self._qty(float(_scalar(action.get("size"), 0.0)), typ, v)
        return self._place(
            side, typ, slot, price, offset, qty, v, stopped, allow_slice=True, orig=action
        )

    def _hold(self) -> Dict[str, Any]:
        self.counts["held"] += 1
        return _act(PASS, 0, 0, 1, 0.0)

    def _block(self) -> Dict[str, Any]:
        self.counts["blocked"] += 1
        return _act(PASS, 0, 0, 1, 0.0)

    def _send_slice(self, v: View, stopped: bool) -> Dict[str, Any]:
        q = self.queue
        size = min(q["left"], self.phi["slice_max"])
        q["left"] -= size
        if q["left"] <= 0:
            self.queue = None
        self.counts["slices_sent"] += 1
        out = self._place(
            q["side"], q["type"], 0, q["price"], q["offset"], size, v, stopped, allow_slice=False
        )
        return out

    def _place(self, side, typ, slot, price, offset, qty, v, stopped, allow_slice, orig=None):
        p = self.phi
        changed = False
        if typ == "market" and p["market_to_limit"]:
            typ, price, offset, changed = "limit", 0, v.offset_n - 1, True
        passive_order = typ in ("limit", "modify")
        since = self.t - self.last_place[side]
        if typ == "modify" and not stopped and since < p["min_rest"]:
            return self._hold()
        if passive_order and since < p["requote_every"]:
            return self._hold()
        adds = self._adds(side, v)
        if stopped and adds:
            return self._block()
        want = qty
        target = qty * self._size_factor(adds, v)
        sigma = self._sigma_ticks(v.tick) if p["vol_budget"] else None
        if sigma is not None:
            target = min(target, p["vol_budget"] / max(sigma, 0.5))
        target = min(target, self._room(side, adds, stopped, v))
        qty = int(math.floor(min(target, want) + 1e-9))
        if allow_slice and p["slice_max"] and qty > p["slice_max"]:
            self.queue = {
                "side": side,
                "type": typ,
                "price": price,
                "offset": offset,
                "left": qty - p["slice_max"],
            }
            qty = int(p["slice_max"])
            self.counts["sliced"] += 1
        if qty < v.min_size:
            return self._block()
        if qty != want:
            self.counts["resized"] += 1
            changed = True
        if passive_order or typ == "limit":
            j = price + int(p["passive_ticks"])
            if p["inv_soft"] and p["inv_skew"]:
                s = int(round(p["inv_skew"] * abs(v.position) / p["inv_soft"]))
                j = j + s if adds else j - s
            j = min(v.k_rows - 1, max(0, j))
            if p["offset_mode"] != "keep":
                new_off = {"passive": 0, "join": v.offset_n // 2, "aggressive": v.offset_n - 1}[
                    p["offset_mode"]
                ]
            else:
                new_off = offset
            if (j, new_off) != (price, offset):
                self.counts["repriced"] += 1
                changed = True
            price, offset = j, new_off
        self.last_place[side] = self.t
        if not changed:
            self.counts["unchanged"] += 1
            if orig is not None:
                return dict(orig)
        base = {"market": 1, "limit": 2, "modify": 3}[typ]
        cat = base if side == "bid" else base + 4
        return _act(cat, slot, price, offset, self._frac(qty, typ, v))


# --------------------------------------------------------------------------- seats and limits


class Overlaid:
    """An evaluator seat (`evaluator.opponents.Policy`) with the overlay after it."""

    def __init__(self, inner, phi: Optional[Mapping[str, Any]] = None):
        self.inner = inner
        self.overlay = Overlay(phi)
        self.kind = getattr(inner, "kind", "policy")

    def reset(self, seed: int) -> None:
        self.inner.reset(seed)
        self.overlay.reset()

    def act(self, env, index: int, obs) -> Dict[str, Any]:
        return self.overlay.apply(self.inner.act(env, index, obs), view_from_env(env, index))


def risk_limits(phi: Mapping[str, Any], inst, capital: float) -> Dict[str, Optional[float]]:
    """φ's limits as `live.risk.RiskManager` limits, in the instrument's real units."""
    p = validate(phi)
    out: Dict[str, Optional[float]] = {}
    if p["max_position"]:
        out["max_position"] = float(inst.real_qty(p["max_position"]))
    if p["max_notional"]:
        out["max_notional"] = float(p["max_notional"] * capital)
    if p["max_loss"]:
        out["max_daily_loss"] = float(p["max_loss"])
    return out


def tighter(a: Optional[Mapping[str, Any]], b: Mapping[str, Any]) -> Dict[str, Any]:
    """Limits `a` with each of `b`'s that is tighter (a None in `a` is no limit)."""
    out = dict(a or {})
    for k, v in b.items():
        if v is None:
            continue
        out[k] = v if out.get(k) is None else min(out[k], v)
    return out


def summary(overlays: Sequence[Overlay]) -> Dict[str, int]:
    """Counters summed over several overlays (episodes or lanes)."""
    tot: Dict[str, int] = {k: 0 for k in COUNTERS}
    for o in overlays:
        for k, n in o.counts.items():
            tot[k] += n
    return tot


__all__: List[str] = [
    "SPACE",
    "DEFAULT",
    "NEUTRAL",
    "validate",
    "encode",
    "decode",
    "View",
    "view_from_env",
    "view_from_broker",
    "Overlay",
    "Overlaid",
    "risk_limits",
    "tighter",
]
