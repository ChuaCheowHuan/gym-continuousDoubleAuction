"""Phase 7: the ledger rebuilt from a broker, the strategy service on a fake broker and on a
dry run over a recording (risk in enforce mode, the kill switch and kill file, feed gaps,
reconnects with reconciliation, conduct stopping a spoofer, a non-paper account refused), the
monitor (alerts and cooldown, drawdown, drift against a reference from gym-CDA), the promotion
gate's rules, the go/no-go write-up and the command line. No network, no IB Gateway."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

from cda_rsi import phase7
from cda_rsi.live import registry
from cda_rsi.live.book import L2Book, MarketEvent
from cda_rsi.live.broker import FakeBroker, NotPaperAccount
from cda_rsi.live.risk import RiskManager
from cda_rsi.live.shadow import Intent
from cda_rsi.live.strategies import Strategy
from cda_rsi.system import gonogo, promotion
from cda_rsi.system.ledger import Ledger
from cda_rsi.system.monitor import FeatureDrift, Monitor, reference_from_sim, reference_stats
from cda_rsi.system.service import Service
from test_live import write_recording

S = 1_000_000_000


def book(mid=100.0, t=0):
    b = L2Book()
    b.set("bid", mid - 0.5, 5)
    b.set("ask", mid + 0.5, 5)
    b.t_ns = t
    return b


def bev(t, mid=100.0):
    return MarketEvent(t, "book", book(mid, t))


class Scripted(Strategy):
    """Returns the next list of intents on each decision."""

    name = "scripted"

    def __init__(self, plan):
        self.plan = list(plan)
        self.seen = []

    def decide(self, t_ns, bk, broker):
        self.seen.append((broker.position, len(broker.resting("bid")), len(broker.resting("ask"))))
        return self.plan.pop(0) if self.plan else []


def service(tmp_path, strategy, broker=None, limits=None, settings=None, mon=None):
    broker = broker or FakeBroker()
    sd = str(tmp_path / "state")
    risk = RiskManager(
        limits or {}, "enforce", os.path.join(sd, "KILL"), os.path.join(sd, "risk.json")
    )
    monitor = Monitor(sd, 10_000.0, mon or {"cooldown_s": 0.0}, sinks=[])
    svc = Service(strategy, broker, risk, monitor, 10_000.0, sd, settings or {"decide_ms": 1000})
    return svc, broker


BID = Intent("place", "bid", "limit", 99.5, 1)


# --------------------------------------------------------------------------- ledger


def test_ledger_rebuilds_the_account_from_the_broker():
    b = FakeBroker(taker_fee=0.001)
    b.connect()
    led = Ledger(10_000)
    i1, i2 = Intent("place", "bid", "limit", 100, 2), Intent("place", "ask", "limit", 110, 1)
    o1 = b.place(i1)
    led.placed(o1, i1)
    o2 = b.place(i2)
    led.placed(o2, i2)
    assert set(led.expected_open()) == {o1, o2}  # known before any sync
    b.fill(o1, 2, 100)
    new = led.sync(b, 105)
    assert len(new) == 1 and new[0].passive and led.position == 2
    assert led.cash == pytest.approx(10_000 - 200 - 0.2) and led.nav() == pytest.approx(
        10_000 + 10 - 0.2
    )
    assert [o.id for o in led.resting("ask")] == [o2] and led.resting("bid") == []
    assert led.sync(b, 105) == []  # a fill is applied once
    b.pos = 5.0  # the broker disagrees: it wins, and the break is recorded
    led.sync(b, 105)
    assert led.position == 5.0 and led.position_breaks == [{"ledger": 2.0, "broker": 5.0}]


def test_two_equal_partial_fills_in_one_second_are_both_applied():
    # IBKR stamps executions to the second: two 1-lot fills of one order at one price used to
    # share a key, so the second was dropped and cash went wrong (#28).
    b = FakeBroker(clock=lambda: 1.0)
    b.connect()
    led = Ledger(100_000)
    i = Intent("place", "bid", "limit", 100, 5)
    o = b.place(i)
    led.placed(o, i)
    b.fill(o, 1, 100)
    b.fill(o, 1, 100)
    assert len(led.sync(b, 100)) == 2 and led.sync(b, 100) == []
    assert led.position == 2 and led.position_breaks == []
    assert led.cash == pytest.approx(99_800)


# --------------------------------------------------------------------------- service


def test_service_sends_cancels_modifies_and_refuses_over_limit(tmp_path):
    plan = [
        [BID, Intent("place", "bid", "limit", 99.0, 1)],
        [Intent("place", "bid", "limit", 99.5, 50)],  # over max_order_qty
        [Intent("modify", "bid", "limit", 98.5, 1, slot=0)],
        [Intent("cancel", "bid", slot=-1)],
    ]
    svc, b = service(tmp_path, Scripted(plan), limits={"max_order_qty": 5})
    svc.start()
    for i in range(4):
        svc.on_event(bev(i * S))
    assert svc.counts["refused"] == 1 and svc.counts["sent"] == 4  # intents, not orders
    places = [c for c in b.calls if c.startswith("place")]
    assert len(places) == 3 and "98.5" in places[-1]
    assert b.open_orders() == []
    svc.write_status()
    st = json.load(open(tmp_path / "state" / "status.json"))
    assert st["monitor"]["risk_hits"] == {"max_order_qty": 1}


def test_service_refuses_a_live_account(tmp_path):
    svc, b = service(tmp_path, Scripted([]), broker=FakeBroker(account_no="U123"))
    with pytest.raises(NotPaperAccount):
        svc.start()
    b2 = FakeBroker()
    b2.account_no = "DU1"
    svc, _ = service(tmp_path, Scripted([]), broker=b2, settings={"paper_prefixes": ["DX"]})
    with pytest.raises(NotPaperAccount):
        svc.start()


def test_start_cancels_orders_left_from_before(tmp_path):
    b = FakeBroker()
    b.connect()
    b.place(BID)
    svc, _ = service(tmp_path, Scripted([]), broker=b)
    svc.start()
    assert b.open_orders() == [] and any(a["kind"] == "stale_orders" for a in svc.monitor.alerts)


def test_kill_file_cancels_everything_and_stops_trading(tmp_path):
    strat = Scripted([[BID], [BID], [BID]])
    svc, b = service(tmp_path, strat)
    svc.start()
    svc.on_event(bev(0))
    assert len(b.open_orders()) == 1
    (tmp_path / "state" / "KILL").write_text("manual")
    svc.on_event(bev(S))
    svc.on_event(bev(2 * S))
    assert b.open_orders() == [] and svc.risk.killed and len(strat.seen) == 1
    assert sum(a["kind"] == "kill_switch" for a in svc.monitor.alerts) == 1


def test_daily_loss_trips_the_kill_switch(tmp_path):
    svc, b = service(
        tmp_path,
        Scripted([[Intent("place", "bid", "market", None, 10)]]),
        limits={"max_daily_loss": 0.01},
    )
    svc.start()
    svc.on_event(bev(0, 100))
    b.fill("1", 10, 100.5)
    svc.on_event(bev(S, 80))  # 10 contracts lose ~205 on 10,000: over 1%
    assert svc.risk.killed and "daily loss" in svc.risk.kill_reason


def test_feed_gap_cancels_and_pauses(tmp_path):
    strat = Scripted([[BID], [BID]])
    svc, b = service(tmp_path, strat)
    svc.start()
    svc.on_event(bev(0))
    svc.on_event(MarketEvent(S // 2, "gap"))
    assert b.open_orders() == [] and not svc.known
    svc.decide(S)  # no book: nothing happens
    assert len(strat.seen) == 1
    svc.on_event(bev(2 * S))
    assert len(strat.seen) == 2


def test_reconnect_reconciles_and_cancels_strangers(tmp_path):
    strat = Scripted([[BID], [], []])
    svc, b = service(tmp_path, strat, settings={"decide_ms": 1000, "max_reconnects_per_day": 1})
    svc.start()
    svc.on_event(bev(0))
    b.drop()
    b.connected = True
    stranger = b.place(Intent("place", "ask", "limit", 101, 1))  # placed by someone else
    b.drop()
    svc.on_event(bev(S))
    assert b.orders[stranger].status == "cancelled" and svc.counts["unknown_cancelled"] == 1
    assert svc.counts["reconnects"] == 1 and len(b.open_orders()) == 1
    b.drop()
    svc.on_event(bev(2 * S))  # a second reconnect today: over the limit
    assert svc.risk.killed and "reconnects" in svc.risk.kill_reason


def test_conduct_flags_stop_a_spoofer(tmp_path):
    plan = []
    for _ in range(40):  # place far from the touch, cancel at once: no trades
        plan += [[Intent("place", "bid", "limit", 99.0, 1)], [Intent("cancel", "bid", slot=-1)]]
    svc, b = service(tmp_path, Scripted(plan), settings={"decide_ms": 1000, "conduct_every": 80})
    svc.start()
    for i in range(80):
        svc.on_event(bev(i * S))
    assert svc.risk.killed and "conduct" in svc.risk.kill_reason
    assert svc.conduct_last["flags"]


def test_dry_run_on_a_recording_through_the_cli(tmp_path):
    write_recording(str(tmp_path / "rec"), seconds=60)
    cfg = {
        "state_dir": str(tmp_path / "p7"),
        "feed": "binance:TEST",
        "capital": 10_000,
        "instrument": {
            "map": {"real_tick": 0.5, "size_per_contract": 0.01},
            "baseline_qty": 1,
            "max_position": 3,
        },
        "risk": {"max_position": 3},
        "broker": {"kind": "ibkr", "contract": {}},
    }
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    assert (
        phase7.main(
            [
                "run",
                "--config",
                str(tmp_path / "c.json"),
                "--replay",
                str(tmp_path / "rec"),
                "--baseline",
                "avellaneda_stoikov",
            ]
        )
        == 0
    )
    st = json.load(open(tmp_path / "p7" / "status.json"))
    assert st["account"] == "DU-SIM" and st["counts"]["decisions"] > 50 and st["counts"]["sent"] > 0
    assert not st["running"] and st["monitor"]["fills"] > 0
    assert phase7.main(["status", "--state-dir", str(tmp_path / "p7")]) == 0
    text = gonogo.render(str(tmp_path / "p7"))
    assert "{{" not in text and "DU-SIM" in text and "avellaneda_stoikov" in text
    assert phase7.main(["kill", "--state-dir", str(tmp_path / "p7")]) == 0
    assert phase7.main(["reset-kill", "--state-dir", str(tmp_path / "p7")]) == 2
    assert phase7.main(["reset-kill", "--state-dir", str(tmp_path / "p7"), "--confirm"]) == 0
    assert not os.path.exists(tmp_path / "p7" / "KILL")


def test_agent_strategy_runs_in_the_service_and_feeds_drift(tmp_path):
    from cda_rsi.evaluator.opponents import BUY_LIMIT, JOIN, action

    write_recording(str(tmp_path / "rec"), seconds=20)
    cfg = {
        "state_dir": str(tmp_path / "p7"),
        "feed": "binance:TEST",
        "capital": 10_000,
        "instrument": {
            "map": {"real_tick": 0.5, "size_per_contract": 0.01},
            "baseline_qty": 1,
            "max_position": 3,
        },
        "broker": {"kind": "sim"},
        "monitor": {"drift_every": 5, "cooldown_s": 0.0},
    }
    agent = {"name": "a", "checkpoint": "/x", "module_id": "policy_0", "sha256": "h"}
    os.makedirs(cfg["state_dir"])
    json.dump(agent, open(promotion.active_path(cfg["state_dir"]), "w"))
    strat = phase7.make_strategy(cfg, act_fn=lambda obs: action(BUY_LIMIT, 1, JOIN, 0.0))
    n = 233  # grid-mode observation
    cfg["reference"] = str(tmp_path / "ref.json")
    json.dump({"n": 10, "mean": [0.0] * n, "std": [1e-3] * n}, open(cfg["reference"], "w"))
    broker = phase7.make_broker(cfg, True)
    svc = phase7.make_service(cfg, strat, broker, sinks=[])
    svc.start()
    phase7.replay(svc, broker, cfg, str(tmp_path / "rec"))
    svc.stop()
    assert strat.last_obs is not None and strat.last_obs.shape == (233,)
    assert svc.counts["sent"] > 0
    assert any(a["kind"] == "feature_drift" for a in svc.monitor.alerts)


# --------------------------------------------------------------------------- monitor


def test_monitor_alerts_cooldown_drawdown_and_sinks(tmp_path):
    t = [0.0]
    got = []
    m = Monitor(
        str(tmp_path),
        1000.0,
        {"cooldown_s": 60, "drawdown_alert": 0.05},
        sinks=[got.append],
        clock=lambda: t[0],
    )
    m.mark(0, 1000, 0, 100)
    m.mark(S, 940, 0, 100)
    m.mark(2 * S, 930, 0, 100)  # within the cooldown
    assert [a["kind"] for a in got] == ["drawdown"]
    t[0] = 100
    m.mark(3 * S, 920, 0, 100)
    assert len(got) == 2
    m.alert("critical", "x", "a")
    m.alert("critical", "x", "b")  # critical alerts are never held back
    assert len(got) == 4 and len(open(tmp_path / "alerts.jsonl").readlines()) == 4
    m.heartbeat(0)
    m.heartbeat(100 * S)
    assert got[-1]["kind"] == "stale_feed"
    with pytest.raises(KeyError):
        Monitor(str(tmp_path), 1, {"nope": 1})


def test_feature_drift_on_known_shifts():
    ref = reference_stats(np.random.default_rng(0).normal(0, 1, (1000, 4)))
    d = FeatureDrift(ref, window=100, effect=1.0)
    for x in np.random.default_rng(1).normal(0, 1, (100, 4)):
        d.update(x)
    assert d.report()["share"] == 0.0
    for x in np.random.default_rng(2).normal([3, 0, 0, 0], 1, (100, 4)):
        d.update(x)
    r = d.report()
    assert r["share"] == 0.25 and r["top"][0][0] == 0
    const = FeatureDrift({"mean": [1.0], "std": [0.0]}, 10, 1.0)
    const.update(np.array([2.0]))
    assert const.report()["share"] == 1.0
    with pytest.raises(ValueError):
        d.update(np.zeros(3))


def test_reference_from_gym_cda():
    ref = reference_from_sim(steps=30, seed=0)
    assert ref["n"] == 30 and len(ref["mean"]) == 233


# --------------------------------------------------------------------------- promotion


def _window(reg, reports, name, stage, start, cands):
    """cands: [(name, sha, passed, conservative return)]"""
    doc = {
        "window": name,
        "stage": stage,
        "feed": "binance:X",
        "instrument": {},
        "start_utc": start,
        "hours": 24,
        "thresholds": {},
        "candidates": [
            {"name": n, "checkpoint": "/c", "module_id": "m", "sim_score": 0.01} for n, *_ in cands
        ],
    }
    registry.register(doc, reg, hasher=lambda ck, m, it=iter([c[1] for c in cands]): next(it))
    os.makedirs(os.path.join(reports, name))
    judg = {
        n: {"passed": p, "failed_on": [] if p else ["margin"], "conservative": {"return": r}}
        for n, _s, p, r in cands
    }
    json.dump(
        {"judgement": {"candidates": judg}}, open(os.path.join(reports, name, "report.json"), "w")
    )


def test_promotion_gate(tmp_path):
    reg, rep, sd = str(tmp_path / "reg"), str(tmp_path / "rep"), str(tmp_path / "sd")
    new = {
        "name": "new",
        "checkpoint": "/c",
        "module_id": "m",
        "sha256": "N",
        "trained_utc": "2026-12-01T00:00:00Z",
    }
    _window(
        reg, rep, "old-v0", "V0", "2026-11-01T00:00:00Z", [("new", "N", True, 0.01)]
    )  # stale data
    _window(
        reg, rep, "p7", "P7", "2026-12-05T00:00:00Z", [("new", "N", True, 0.05)]
    )  # not evidence
    d = promotion.decide(new, sd, rep, reg)
    assert not d["promote"] and {i["window"] for i in d["ignored"]} == {"old-v0", "p7"}
    _window(reg, rep, "v0", "V0", "2026-12-02T00:00:00Z", [("new", "N", True, 0.01)])
    _window(reg, rep, "v1", "V1", "2026-12-03T00:00:00Z", [("new", "N", True, 0.02)])
    d = promotion.decide(new, sd, rep, reg)
    assert d["promote"], d["reasons"]
    with pytest.raises(PermissionError):
        promotion.promote(d, sd, approved_by=" ")
    promotion.promote(d, sd, approved_by="Huan")
    assert promotion.active(sd)["sha256"] == "N"
    # A second agent must beat the running one in a shared V1 window.
    nxt = dict(new, name="next", sha256="X", trained_utc="2026-12-04T00:00:00Z")
    _window(reg, rep, "v0b", "V0", "2026-12-05T00:00:00Z", [("next", "X", True, 0.02)])
    _window(
        reg,
        rep,
        "v1b",
        "V1",
        "2026-12-06T00:00:00Z",
        [("next", "X", True, 0.01), ("cur", "N", True, 0.03)],
    )
    d = promotion.decide(nxt, sd, rep, reg)
    assert not d["promote"] and any("beat" in r for r in d["reasons"])
    _window(
        reg,
        rep,
        "v1c",
        "V1",
        "2026-12-07T00:00:00Z",
        [("next", "X", True, 0.04), ("cur", "N", True, 0.03)],
    )
    d = promotion.decide(nxt, sd, rep, reg)
    assert not d["promote"]  # it must beat it in every shared window, v1b included
    with pytest.raises(PermissionError):
        promotion.promote(d, sd, "Huan")
    with pytest.raises(PermissionError):
        promotion.bootstrap(nxt, sd, "Huan", rep, reg)  # one is already running


def test_promote_cli_and_retrain_plan(tmp_path, capsys):
    reg, rep, sd = str(tmp_path / "reg"), str(tmp_path / "rep"), str(tmp_path / "sd")
    _window(reg, rep, "v0", "V0", "2026-12-02T00:00:00Z", [("a", "A", True, 0.01)])
    _window(reg, rep, "v1", "V1", "2026-12-03T00:00:00Z", [("a", "A", False, -0.01)])
    common = [
        "--name",
        "a",
        "--checkpoint",
        "/c",
        "--module",
        "m",
        "--sha256",
        "A",
        "--trained-utc",
        "2026-12-01T00:00:00Z",
        "--reports",
        rep,
        "--registry",
        reg,
        "--state-dir",
        sd,
    ]
    assert phase7.main(["promote", "check", *common]) == 3
    assert phase7.main(["promote", "bootstrap", *common, "--approved-by", "Huan"]) == 3
    assert promotion.active(sd) is None
    capsys.readouterr()
    assert (
        phase7.main(
            [
                "retrain-plan",
                "--name",
                "b",
                "--out",
                "runs/r",
                "--feed",
                "binance:X",
                "--start-utc",
                "2026-12-14T00:00:00Z",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "noise_floor train" in out and "--stage V1" in out and "--approved-by" in out
