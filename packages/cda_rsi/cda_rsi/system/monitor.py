"""Monitoring (plan §11.7): P&L, positions, markouts, risk-limit hits, feature drift against
the training distribution, and alerts.

Alerts go to `alerts.jsonl` in the state directory and to every sink (stderr by default; a
command such as `notify-send` or a mail script can be added). One alert kind repeats at most
once per `cooldown_s`.

Drift: the live observations the agent sees are compared with a reference drawn from the
simulator it was trained in (`reference_from_sim`). Per feature, the shift is
|live mean - reference mean| / reference sd over the last `drift_window` decisions; the alert
fires when more than `drift_share` of the features shift by more than `drift_effect`. A large
drift does not stop trading by itself: it says the market is outside what the agent learned.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi.live import metrics

DEFAULTS = {
    "cooldown_s": 300.0,
    "drawdown_alert": 0.01,  # fraction of capital below the high-water mark
    "position_alert": None,  # absolute position; None: off
    "stale_feed_s": 30.0,
    "drift_window": 500,
    "drift_every": 100,
    "drift_effect": 1.0,
    "drift_share": 0.2,
    "markout_alert": None,  # mean 10 s markout below this (in price units) alerts
}

LEVELS = ("info", "warn", "critical")


def stderr_sink(alert: Dict[str, Any]) -> None:
    print(f"[{alert['level']}] {alert['kind']}: {alert['message']}", file=sys.stderr, flush=True)


def command_sink(cmd: Sequence[str]) -> Callable[[Dict[str, Any]], None]:
    """Run `cmd + [message]` for warn and critical alerts (a local notifier)."""

    def sink(alert: Dict[str, Any]) -> None:
        if alert["level"] != "info":
            subprocess.run(
                list(cmd) + [f"{alert['level']}: {alert['kind']}: {alert['message']}"],
                check=False,
                timeout=10,
            )

    return sink


def reference_stats(obs: np.ndarray) -> Dict[str, Any]:
    obs = np.asarray(obs, float)
    return {"n": int(obs.shape[0]), "mean": obs.mean(0).tolist(), "std": obs.std(0).tolist()}


def reference_from_sim(
    env_config: Optional[Dict[str, Any]] = None, steps: int = 2000, seed: int = 0
) -> Dict[str, Any]:
    """Observations of `agent_0` in gym-CDA under random play, as the drift reference."""
    from cda_rsi.evaluator.play import make_env

    cfg = dict(env_config or {})
    cfg.setdefault("num_of_agents", 4)
    env = make_env(cfg)
    obs, _ = env.reset(seed=seed)
    rows = []
    for _ in range(steps):
        rows.append(np.asarray(obs["agent_0"], float))
        acts = {
            a: env.action_space[a].sample()
            if isinstance(env.action_space, dict)
            else env.action_space.sample()
            for a in obs
        }
        obs, _, term, trunc, _ = env.step(acts)
        if term.get("__all__") or trunc.get("__all__"):
            obs, _ = env.reset()
        if "agent_0" not in obs:
            obs, _ = env.reset()
    ref = reference_stats(np.stack(rows))
    ref["source"] = {"env_config": cfg, "steps": steps, "seed": seed}
    return ref


class FeatureDrift:
    def __init__(self, reference: Dict[str, Any], window: int, effect: float):
        self.mean = np.asarray(reference["mean"], float)
        self.std = np.asarray(reference["std"], float)
        self.window: deque = deque(maxlen=int(window))
        self.effect = float(effect)

    def update(self, obs: np.ndarray) -> None:
        obs = np.asarray(obs, float)
        if obs.shape != self.mean.shape:
            raise ValueError(f"observation shape {obs.shape} vs reference {self.mean.shape}")
        self.window.append(obs)

    def report(self) -> Dict[str, Any]:
        if not self.window:
            return {"n": 0, "share": None, "top": []}
        live = np.mean(np.stack(self.window), 0)
        # A feature constant in training that moves live is maximally drifted.
        scale = np.where(self.std > 1e-9, self.std, np.nan)
        shift = np.abs(live - self.mean) / scale
        shift = np.where(
            np.isnan(shift), np.where(np.abs(live - self.mean) > 1e-6, np.inf, 0.0), shift
        )
        order = np.argsort(-shift)[:5]
        return {
            "n": len(self.window),
            "share": float(np.mean(shift > self.effect)),
            "top": [[int(i), float(shift[i])] for i in order],
        }


class Monitor:
    def __init__(
        self,
        state_dir: str,
        capital: float,
        settings: Optional[Dict[str, Any]] = None,
        reference: Optional[Dict[str, Any]] = None,
        sinks: Optional[List[Callable[[Dict[str, Any]], None]]] = None,
        clock: Callable[[], float] = time.time,
    ):
        unknown = set(settings or {}) - set(DEFAULTS)
        if unknown:
            raise KeyError(f"unknown monitor settings {sorted(unknown)}")
        self.s = dict(DEFAULTS, **(settings or {}))
        self.dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.capital = float(capital)
        self.sinks = [stderr_sink] if sinks is None else sinks
        self.clock = clock
        self.drift = (
            FeatureDrift(reference, self.s["drift_window"], self.s["drift_effect"])
            if reference
            else None
        )
        self.last_alert: Dict[str, float] = {}
        self.alerts: List[Dict[str, Any]] = []
        self.navs: List[tuple] = []
        self.mids: List[tuple] = []
        self.fills: list = []
        self.high = float(capital)
        self.position = 0.0
        self.risk_hits: Dict[str, int] = {}
        self.decisions = 0
        self.last_event_t: Optional[float] = None
        self.drift_last: Dict[str, Any] = {}

    # -- alerts --------------------------------------------------------------------------

    def alert(self, level: str, kind: str, message: str, **data: Any) -> bool:
        if level not in LEVELS:
            raise ValueError(level)
        now = self.clock()
        if level != "critical" and now - self.last_alert.get(kind, -1e18) < self.s["cooldown_s"]:
            return False
        self.last_alert[kind] = now
        a = {"t": now, "level": level, "kind": kind, "message": message, **data}
        self.alerts.append(a)
        with open(os.path.join(self.dir, "alerts.jsonl"), "a") as fh:
            fh.write(json.dumps(a, default=str) + "\n")
        for sink in self.sinks:
            try:
                sink(a)
            except Exception as e:  # a broken notifier must not stop the service
                print(f"alert sink failed: {e!r}", file=sys.stderr)
        return True

    # -- inputs --------------------------------------------------------------------------

    def heartbeat(self, t_ns: int) -> None:
        t = t_ns / 1e9
        if self.last_event_t is not None and t - self.last_event_t > self.s["stale_feed_s"]:
            self.alert("warn", "stale_feed", f"no market data for {t - self.last_event_t:.0f} s")
        self.last_event_t = t

    def on_fill(self, fill) -> None:
        self.fills.append(fill)
        with open(os.path.join(self.dir, "fills.jsonl"), "a") as fh:
            fh.write(json.dumps(fill.__dict__, default=str) + "\n")

    def on_risk(self, limits: Sequence[str]) -> None:
        for lim in limits:
            self.risk_hits[lim] = self.risk_hits.get(lim, 0) + 1
            self.alert("warn", f"risk:{lim}", f"risk limit {lim} hit")

    def observe(self, obs) -> None:
        if self.drift is None or obs is None:
            return
        self.drift.update(obs)
        if self.decisions % int(self.s["drift_every"]) == 0:
            self.drift_last = self.drift.report()
            share = self.drift_last["share"]
            if share is not None and share > self.s["drift_share"]:
                self.alert(
                    "warn",
                    "feature_drift",
                    f"{share:.0%} of features beyond {self.s['drift_effect']} sd of training",
                    top=self.drift_last["top"],
                )

    def mark(self, t_ns: int, nav: float, position: float, mid: Optional[float]) -> None:
        self.decisions += 1
        self.navs.append((t_ns, nav))
        if mid is not None:
            self.mids.append((t_ns, mid))
        with open(os.path.join(self.dir, "navs.jsonl"), "a") as fh:
            fh.write(
                json.dumps({"t_ns": t_ns, "nav": nav, "position": position, "mid": mid}) + "\n"
            )
        self.position = position
        self.high = max(self.high, nav)
        dd = (self.high - nav) / self.capital
        if self.s["drawdown_alert"] is not None and dd > self.s["drawdown_alert"]:
            self.alert("warn", "drawdown", f"{dd:.2%} below the high-water mark")
        lim = self.s["position_alert"]
        if lim is not None and abs(position) > lim:
            self.alert("warn", "position", f"position {position} beyond {lim}")
        if self.s["markout_alert"] is not None and self.decisions % 100 == 0:
            m10 = metrics.markouts(self.fills[-200:], self.mids).get("10s")
            if m10 is not None and m10 < self.s["markout_alert"]:
                self.alert("warn", "adverse_selection", f"10 s markout {m10:.4g}")

    # -- output --------------------------------------------------------------------------

    def snapshot(self) -> Dict[str, Any]:
        nav = self.navs[-1][1] if self.navs else self.capital
        return {
            "nav": nav,
            "return": (nav - self.capital) / self.capital,
            "position": self.position,
            "drawdown": (self.high - nav) / self.capital,
            "decisions": self.decisions,
            "fills": len(self.fills),
            "daily_pnl": metrics.daily_pnl(self.navs),
            "max_drawdown": metrics.max_drawdown([v for _, v in self.navs]),
            "markouts": metrics.markouts(self.fills, self.mids),
            "risk_hits": dict(self.risk_hits),
            "drift": self.drift_last,
            "alerts": {lv: sum(a["level"] == lv for a in self.alerts) for lv in LEVELS},
            "last_event_t": self.last_event_t,
        }
