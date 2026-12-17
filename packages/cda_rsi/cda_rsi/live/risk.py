"""The risk manager (plan §11.3): hard limits and a kill switch, between a strategy and a broker.

Limits (all optional, in the instrument's units): `max_position` (absolute), `max_notional`
(position x mid), `max_order_qty`, `max_orders_per_min`, `max_daily_loss` (a fraction of
capital, from the day's opening NAV, UTC days), `price_band_bps` (a limit order farther than this
from the mid is refused, a fat-finger check).

Two modes:

- `log` (shadow, V1): a breach is recorded and the order goes through, so the shadow result is
  the strategy's own and the breach count is part of its report;
- `enforce` (paper, V2 and P7): a breaching order is refused, and a daily-loss breach trips the
  kill switch.

The kill switch, once tripped (by a daily-loss breach, by `kill()`, or by the file named in
`kill_file` existing), refuses every new order and asks the runner to cancel all resting
orders. It stays tripped until `reset_kill()` is called by a person (the runbook), not at the
next day. Its state is saved to `state_file` if given, so a restart does not clear it.
"""

from __future__ import annotations

import json
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from cda_rsi.live.shadow import Intent

DEFAULT_LIMITS: Dict[str, Optional[float]] = {
    "max_position": None,
    "max_notional": None,
    "max_order_qty": None,
    "max_orders_per_min": 60.0,
    "max_daily_loss": 0.02,
    "price_band_bps": 200.0,
}


def _day(t_ns: int) -> str:
    return datetime.fromtimestamp(t_ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%d")


class RiskManager:
    def __init__(
        self,
        limits: Optional[Mapping[str, Any]] = None,
        mode: str = "log",
        kill_file: Optional[str] = None,
        state_file: Optional[str] = None,
    ):
        if mode not in ("log", "enforce"):
            raise ValueError("mode is 'log' or 'enforce'")
        unknown = set(limits or {}) - set(DEFAULT_LIMITS)
        if unknown:
            raise KeyError(f"unknown risk limits {sorted(unknown)}")
        self.limits = dict(DEFAULT_LIMITS, **(limits or {}))
        self.mode = mode
        self.kill_file = kill_file
        self.state_file = state_file
        self.breaches: List[Dict[str, Any]] = []
        self._orders: deque = deque()
        self.day: Optional[str] = None
        self.day_open_nav: Optional[float] = None
        self.killed = False
        self.kill_reason = ""
        self._load()

    # -- persistence ---------------------------------------------------------------------

    def _load(self) -> None:
        if self.state_file and os.path.exists(self.state_file):
            with open(self.state_file) as fh:
                s = json.load(fh)
            self.killed, self.kill_reason = bool(s.get("killed")), s.get("kill_reason", "")
            self.day, self.day_open_nav = s.get("day"), s.get("day_open_nav")

    def _save(self) -> None:
        if not self.state_file:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.state_file)), exist_ok=True)
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(
                {
                    "killed": self.killed,
                    "kill_reason": self.kill_reason,
                    "day": self.day,
                    "day_open_nav": self.day_open_nav,
                    "saved": time.time(),
                },
                fh,
            )
        os.replace(tmp, self.state_file)

    # -- the switch ----------------------------------------------------------------------

    def kill(self, reason: str) -> None:
        if not self.killed:
            self.killed, self.kill_reason = True, reason
            self.breaches.append({"t": time.time(), "limit": "kill_switch", "detail": reason})
            self._save()

    def reset_kill(self) -> None:
        self.killed, self.kill_reason = False, ""
        self._save()

    def is_killed(self) -> bool:
        if self.kill_file and os.path.exists(self.kill_file):
            self.kill(f"kill file {self.kill_file} exists")
        return self.killed

    # -- checks --------------------------------------------------------------------------

    def _breach(self, t_ns: int, limit: str, detail: str, out: List[str]) -> None:
        out.append(limit)
        self.breaches.append({"t": t_ns / 1e9, "limit": limit, "detail": detail})

    def mark(self, t_ns: int, nav: float, capital: float) -> List[str]:
        """Called on every decision: rolls the day and checks the daily loss."""
        out: List[str] = []
        d = _day(t_ns)
        if d != self.day:
            self.day, self.day_open_nav = d, nav
            self._save()
        lim = self.limits["max_daily_loss"]
        if lim is not None and self.day_open_nav is not None:
            loss = (self.day_open_nav - nav) / capital
            if loss > lim:
                self._breach(t_ns, "max_daily_loss", f"loss {loss:.4f} > {lim}", out)
                if self.mode == "enforce":
                    self.kill(f"daily loss {loss:.4f} over {lim}")
        return out

    def check(
        self, intent: Intent, t_ns: int, broker, mid: Optional[float]
    ) -> Tuple[bool, List[str]]:
        """Whether `intent` may go to the broker, and which limits it breaches."""
        if intent.kind in ("none", "cancel"):
            return True, []  # reducing risk is always allowed
        out: List[str] = []
        if self.is_killed():
            self._breach(t_ns, "kill_switch", self.kill_reason, out)
            return False, out
        L = self.limits
        resting = list(broker.resting(intent.side))
        qty = intent.qty
        if intent.kind == "modify":
            # A modify is sent as a cancel of the chosen order and a new order of `intent.qty`
            # (its remaining quantity when 0), so it is checked as a place of that quantity with
            # the replaced order taken off what is pending (#27).
            chosen = resting[intent.slot] if 0 <= intent.slot < len(resting) else None
            if chosen is None or intent.price is None:
                return True, []  # nothing to modify: the broker does nothing
            resting = [o for o in resting if o is not chosen]
            qty = intent.qty or chosen.remaining
        if intent.kind in ("place", "modify"):
            signed = qty if intent.side == "bid" else -qty
            pending = sum(o.remaining for o in resting) * (1 if intent.side == "bid" else -1)
            after = broker.position + pending + signed
            if L["max_order_qty"] is not None and qty > L["max_order_qty"]:
                self._breach(t_ns, "max_order_qty", f"{qty} > {L['max_order_qty']}", out)
            if (
                L["max_position"] is not None
                and abs(after) > L["max_position"]
                and abs(after) > abs(broker.position)
            ):
                self._breach(t_ns, "max_position", f"{after} beyond {L['max_position']}", out)
            if (
                L["max_notional"] is not None
                and mid
                and abs(after) * mid > L["max_notional"]
                and abs(after) > abs(broker.position)
            ):
                self._breach(
                    t_ns, "max_notional", f"{abs(after) * mid:.2f} > {L['max_notional']}", out
                )
            w = 60e9
            while self._orders and t_ns - self._orders[0] > w:
                self._orders.popleft()
            if (
                L["max_orders_per_min"] is not None
                and len(self._orders) + 1 > L["max_orders_per_min"]
            ):
                self._breach(t_ns, "max_orders_per_min", f"{len(self._orders) + 1} in 60 s", out)
        if (
            intent.type == "limit"
            and intent.price is not None
            and mid
            and L["price_band_bps"] is not None
            and abs(intent.price - mid) / mid * 1e4 > L["price_band_bps"]
        ):
            self._breach(t_ns, "price_band_bps", f"{intent.price} vs mid {mid}", out)
        allowed = not out or self.mode == "log"
        if allowed and intent.kind in ("place", "modify"):
            self._orders.append(t_ns)
        return allowed, out

    def summary(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {}
        for b in self.breaches:
            counts[b["limit"]] = counts.get(b["limit"], 0) + 1
        return {
            "mode": self.mode,
            "breaches": counts,
            "killed": self.killed,
            "kill_reason": self.kill_reason,
        }
