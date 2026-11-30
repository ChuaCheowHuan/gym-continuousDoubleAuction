"""The strategy service (plan §11.7): one long-running process that trades a frozen agent on
the paper account.

On every book update it keeps the book; on the decision clock (`decide_ms`, as in the shadow
runner) it:

1. makes sure the broker is connected (reconnecting with reconciliation, below);
2. syncs the ledger from the broker's fills and open orders;
3. marks the risk manager (daily loss) and the monitor (NAV, position);
4. if the kill switch is on, cancels everything once and does nothing more;
5. asks the strategy for intents, checks each with the risk manager in `enforce` mode, and
   sends the allowed ones (a modify is a cancel and a new order);
6. every `conduct_every` decisions, runs the conduct checks on its own order log; a flag trips
   the kill switch (spoofing or layering patterns are never acceptable on a real venue).

A feed gap (sequence break or disconnect) makes the book unknown: resting orders are cancelled
and no decision is taken until a fresh snapshot arrives.

Reconnects: on a lost broker connection the service reconnects and reconciles its open orders
with the broker's. Orders the broker has that the service does not know are cancelled;
orders the service expected that are gone are dropped from its view. More than
`max_reconnects` per day trips the kill switch.

The broker must report a paper account (`DU...` at IBKR, `DU-SIM` in a dry run); the service
refuses to start otherwise.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional

from cda_rsi import conduct
from cda_rsi.live.book import L2Book, MarketEvent
from cda_rsi.live.broker import Broker, BrokerError, NotPaperAccount, reconcile
from cda_rsi.live.risk import RiskManager
from cda_rsi.live.shadow import Intent
from cda_rsi.live.strategies import Strategy
from cda_rsi.system.ledger import Ledger
from cda_rsi.system.monitor import Monitor

DEFAULTS = {
    "decide_ms": 1000.0,
    "cancel_on_gap": True,
    "max_reconnects_per_day": 5,
    "conduct_every": 200,
    "conduct": {"window": 5.0, "fleeting_window": 1.0},
    "status_every": 10,
    "paper_prefixes": ["DU"],
}


class Service:
    def __init__(
        self,
        strategy: Strategy,
        broker: Broker,
        risk: RiskManager,
        monitor: Monitor,
        capital: float,
        state_dir: str,
        settings: Optional[Dict[str, Any]] = None,
        clock: Callable[[], float] = time.time,
    ):
        unknown = set(settings or {}) - set(DEFAULTS)
        if unknown:
            raise KeyError(f"unknown service settings {sorted(unknown)}")
        if risk.mode != "enforce":
            raise ValueError("the service runs its risk manager in enforce mode")
        self.s = dict(DEFAULTS, **(settings or {}))
        self.strategy, self.broker, self.risk, self.monitor = strategy, broker, risk, monitor
        self.capital = float(capital)
        self.ledger = Ledger(capital)
        self.dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.clock = clock
        self.book: Optional[L2Book] = None
        self.known = False
        self.decide_ns = int(float(self.s["decide_ms"]) * 1e6)
        self.next_decision: Optional[int] = None
        self.order_log: List[Dict[str, Any]] = []
        self.counts = {
            "events": 0,
            "gaps": 0,
            "decisions": 0,
            "sent": 0,
            "refused": 0,
            "broker_errors": 0,
            "reconnects": 0,
            "unknown_cancelled": 0,
        }
        self.reconnects_today: Dict[str, int] = {}
        self.killed_handled = False
        self.started = False
        self.stopped = False
        self.conduct_last: Dict[str, Any] = {}

    # -- lifecycle -----------------------------------------------------------------------

    def start(self) -> None:
        self.broker.connect()
        acct = self.broker.account_id()
        if not any(acct.startswith(p) for p in self.s["paper_prefixes"]):
            self.broker.disconnect()
            raise NotPaperAccount(f"account {acct!r} is not a paper account")
        # Orders left by an earlier run are not ours to manage: cancel them.
        n = self.broker.cancel_all()
        if n:
            self.monitor.alert("warn", "stale_orders", f"cancelled {n} orders left from before")
        self.ledger.position = self.broker.position()
        self.started = True
        self._log({"kind": "start", "account": acct, "position": self.ledger.position})
        self.write_status()

    def stop(self, reason: str = "stop") -> None:
        if self.stopped:
            return
        self.stopped = True
        try:
            if self.broker.is_connected():
                self.broker.cancel_all()
                self.broker.disconnect()
        except BrokerError as e:
            self.monitor.alert("critical", "stop_failed", f"could not cancel on stop: {e}")
        self._log({"kind": "stop", "reason": reason})
        self.write_status()

    # -- events --------------------------------------------------------------------------

    def on_event(self, ev: MarketEvent) -> None:
        self.counts["events"] += 1
        self.monitor.heartbeat(ev.t_ns)
        if ev.kind == "gap":
            self.counts["gaps"] += 1
            self.known = False
            self.monitor.alert("warn", "feed_gap", "market data gap: book unknown")
            if self.s["cancel_on_gap"]:
                self._cancel_everything("feed gap")
            return
        if ev.kind != "book" or ev.book is None:
            return
        self.book, self.known = ev.book, True
        if ev.book.mid() is None or ev.book.crossed():
            return
        if self.next_decision is None:
            self.next_decision = ev.t_ns
        if ev.t_ns >= self.next_decision:
            self.decide(ev.t_ns)
            while self.next_decision <= ev.t_ns:
                self.next_decision += self.decide_ns

    def decide(self, t_ns: int) -> None:
        if not self.known or self.book is None or self.stopped:
            return
        if not self._ensure_connected(t_ns):
            return
        mid = self.book.mid()
        try:
            for f in self.ledger.sync(self.broker, mid):
                self.monitor.on_fill(f)
                self.order_log.append(
                    {
                        "t": f.t_ns / 1e9,
                        "kind": "fill",
                        "side": f.side,
                        "order": str(f.order),
                        "qty": f.qty,
                        "partial": any(str(o.id) == str(f.order) for o in self.ledger.open),
                    }
                )
        except BrokerError as e:
            self._broker_error(e)
            return
        if self.ledger.position_breaks:
            b = self.ledger.position_breaks.pop()
            self.monitor.alert(
                "critical", "position_break", f"ledger {b['ledger']} vs broker {b['broker']}"
            )
        nav = self.ledger.nav(mid)
        self.monitor.on_risk(self.risk.mark(t_ns, nav, self.capital))
        self.monitor.mark(t_ns, nav, self.ledger.position, mid)
        self.counts["decisions"] += 1
        if self.risk.is_killed():
            if not self.killed_handled:
                self.monitor.alert("critical", "kill_switch", self.risk.kill_reason)
                self._cancel_everything("kill switch")
                self.killed_handled = True
            self._maybe_status()
            return
        self.killed_handled = False
        for intent in self.strategy.decide(t_ns, self.book, self.ledger):
            ok, why = self.risk.check(intent, t_ns, self.ledger, mid)
            if why:
                self.monitor.on_risk(why)
            if not ok:
                self.counts["refused"] += 1
                continue
            self._send(intent, t_ns)
        self.monitor.observe(getattr(self.strategy, "last_obs", None))
        if self.counts["decisions"] % int(self.s["conduct_every"]) == 0:
            self.check_conduct()
        self._maybe_status()

    # -- orders --------------------------------------------------------------------------

    def _send(self, intent: Intent, t_ns: int) -> None:
        t = t_ns / 1e9
        try:
            if intent.kind == "place":
                oid = self.broker.place(intent)
                self.ledger.placed(oid, intent)
                marketable = intent.type == "market" or self.ledger._crosses(
                    intent.side, intent.price, self.book
                )
                self.order_log.append(
                    {
                        "t": t,
                        "kind": "place",
                        "side": intent.side,
                        "order": str(oid),
                        "marketable": marketable,
                        "qty": intent.qty,
                        "price": intent.price,
                    }
                )
                self._log({"kind": "place", "order": oid, "intent": intent.__dict__})
            elif intent.kind in ("cancel", "modify"):
                targets = self.ledger.resting(intent.side)
                if intent.kind == "cancel":
                    chosen = targets if intent.slot < 0 else targets[intent.slot : intent.slot + 1]
                else:
                    chosen = targets[intent.slot : intent.slot + 1] if intent.slot >= 0 else []
                for o in chosen:
                    self.broker.cancel(str(o.id))
                    self.ledger.open = [x for x in self.ledger.open if x.id != o.id]
                    self.order_log.append(
                        {"t": t, "kind": "cancel", "side": o.side, "order": str(o.id)}
                    )
                    self._log({"kind": "cancel", "order": o.id})
                if intent.kind == "modify" and chosen and intent.price is not None:
                    new = Intent(
                        "place",
                        intent.side,
                        "limit",
                        intent.price,
                        intent.qty or chosen[0].remaining,
                    )
                    oid = self.broker.place(new)
                    self.ledger.placed(oid, new)
                    self.order_log.append(
                        {
                            "t": t,
                            "kind": "place",
                            "side": intent.side,
                            "order": str(oid),
                            "marketable": False,
                            "qty": new.qty,
                            "price": new.price,
                        }
                    )
                    self._log({"kind": "modify", "old": chosen[0].id, "order": oid})
            else:
                return
            self.counts["sent"] += 1
        except BrokerError as e:
            self._broker_error(e)

    def _cancel_everything(self, why: str) -> None:
        try:
            if self.broker.is_connected():
                n = self.broker.cancel_all()
                self.ledger.open = []
                self._log({"kind": "cancel_all", "reason": why, "n": n})
        except BrokerError as e:
            self._broker_error(e)

    def _broker_error(self, e: Exception) -> None:
        self.counts["broker_errors"] += 1
        self.monitor.alert("warn", "broker_error", str(e))
        self._log({"kind": "broker_error", "error": str(e)})

    def _ensure_connected(self, t_ns: int) -> bool:
        if self.broker.is_connected():
            return True
        day = time.strftime("%Y-%m-%d", time.gmtime(t_ns / 1e9))
        self.reconnects_today[day] = self.reconnects_today.get(day, 0) + 1
        self.counts["reconnects"] += 1
        if self.reconnects_today[day] > int(self.s["max_reconnects_per_day"]):
            self.risk.kill(f"more than {self.s['max_reconnects_per_day']} reconnects on {day}")
            return False
        try:
            if hasattr(self.broker, "ensure_connected"):
                self.broker.ensure_connected()
            else:
                self.broker.connect()
            rec = reconcile(self.ledger.expected_open(), self.broker)
        except BrokerError as e:
            self.monitor.alert("critical", "reconnect_failed", str(e))
            return False
        for oid in rec["unknown_at_broker"]:
            self.broker.cancel(oid)
            self.counts["unknown_cancelled"] += 1
        self.monitor.alert("warn", "reconnected", f"reconnected; reconciliation {rec}")
        self._log({"kind": "reconnect", "reconcile": rec})
        return True

    # -- conduct and status --------------------------------------------------------------

    def check_conduct(self) -> Dict[str, Any]:
        if len(self.order_log) > 50_000:  # bounded: the checks look at recent behaviour
            self.order_log = self.order_log[-50_000:]
        m = conduct.metrics(self.order_log, self.s["conduct"])
        self.conduct_last = m
        if m["flags"]:
            self.risk.kill(f"conduct flags {m['flags']}")
            self.monitor.alert(
                "critical", "conduct", f"conduct flags {m['flags']}: trading stopped"
            )
        return m

    def _log(self, rec: Dict[str, Any]) -> None:
        rec = dict(rec, wall=self.clock())
        with open(os.path.join(self.dir, "service.jsonl"), "a") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")

    def _maybe_status(self) -> None:
        if self.counts["decisions"] % int(self.s["status_every"]) == 0:
            self.write_status()

    def status(self) -> Dict[str, Any]:
        return {
            "wall": self.clock(),
            "running": self.started and not self.stopped,
            "account": self.broker.account_id() if self.started else None,
            "strategy": getattr(self.strategy, "name", "?"),
            "connected": self.broker.is_connected(),
            "book_known": self.known,
            "killed": self.risk.killed,
            "kill_reason": self.risk.kill_reason,
            "counts": dict(self.counts),
            "open_orders": len(self.ledger.open),
            "conduct": {
                k: self.conduct_last.get(k)
                for k in ("orders", "order_to_trade", "cancel_rate", "flags")
            },
            "risk": self.risk.summary(),
            "monitor": self.monitor.snapshot(),
        }

    def write_status(self) -> None:
        path = os.path.join(self.dir, "status.json")
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.status(), fh, indent=2, default=str)
        os.replace(tmp, path)
