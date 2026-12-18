"""Phase 6: book parsers, the shadow broker and both fill models, the sim adapter against
gym-CDA's own observation, baselines, the risk manager, live metrics, pre-registration, the
shadow runner on a synthetic recording (V0), the broker interface, the V2 paper check on a fake
broker, and the IBKR connector on a fake `ib_async`. No network, no exchange, no IB Gateway."""

from __future__ import annotations

import gzip
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from cda_rsi.live import metrics, paper_check, registry, risk, shadow_run, strategies
from cda_rsi.live.adapter import InstrumentMap, MirrorAdapter
from cda_rsi.live.book import (
    BinanceParser,
    CoinbaseParser,
    KrakenParser,
    L2Book,
    MarketEvent,
    parser_for,
)
from cda_rsi.live.broker import FakeBroker, NotPaperAccount, RateLimiter, reconcile
from cda_rsi.live.shadow import FillModel, Intent, ShadowBroker
from cda_rsi.live.sources import RawMessage

S = 1_000_000_000


def raw(kind, t, data, feed="binance.TEST"):
    return RawMessage(feed, t, kind, json.dumps(data) if not isinstance(data, str) else data)


def book_of(bids, asks, t=0):
    b = L2Book()
    for p, q in bids:
        b.set("bid", p, q)
    for p, q in asks:
        b.set("ask", p, q)
    b.t_ns = t
    return b


def bev(t, bids, asks):
    return MarketEvent(t, "book", book_of(bids, asks, t))


def trade(t, price, size, aggressor):
    return MarketEvent(t, "trade", price=price, size=size, aggressor=aggressor)


# --------------------------------------------------------------------------- parsers


def test_binance_parser_sequence_gap_and_trades():
    p = BinanceParser()
    snap = {"lastUpdateId": 10, "bids": [["100", "1"]], "asks": [["101", "2"]]}
    evs = list(
        p.events(
            [
                raw(
                    "ws",
                    0,
                    {"data": {"e": "depthUpdate", "U": 11, "u": 11, "b": [["100", "5"]], "a": []}},
                ),  # before snapshot
                raw("snapshot", 1, snap),
                raw(
                    "ws",
                    2,
                    {"data": {"e": "depthUpdate", "U": 5, "u": 10, "b": [["100", "9"]], "a": []}},
                ),  # stale
                raw(
                    "ws",
                    3,
                    {
                        "data": {
                            "e": "depthUpdate",
                            "U": 11,
                            "u": 12,
                            "b": [["100", "0"], ["99", "3"]],
                            "a": [],
                        }
                    },
                ),
                raw("ws", 4, {"data": {"e": "trade", "p": "100.5", "q": "0.2", "m": True}}),
                raw(
                    "ws", 5, {"data": {"e": "depthUpdate", "U": 20, "u": 21, "b": [], "a": []}}
                ),  # gap
            ]
        )
    )
    kinds = [e.kind for e in evs]
    assert kinds == ["book", "book", "trade", "gap"]
    assert evs[2].aggressor == "sell" and evs[2].price == 100.5
    assert not p.known and p.book.best_bid() is None


def test_coinbase_and_kraken_parsers():
    c = CoinbaseParser()
    evs = list(
        c.events(
            [
                raw(
                    "ws",
                    1,
                    {"type": "snapshot", "bids": [["100", "1"]], "asks": [["101", "1"]]},
                    "coinbase.X",
                ),
                raw(
                    "ws",
                    2,
                    {"type": "l2update", "changes": [["buy", "100.5", "2"], ["sell", "101", "0"]]},
                    "coinbase.X",
                ),
                raw(
                    "ws",
                    3,
                    {"type": "match", "side": "sell", "price": "101", "size": "0.1"},
                    "coinbase.X",
                ),
            ]
        )
    )
    assert evs[1].book.best_bid() == 100.5 and evs[1].book.best_ask() is None
    assert evs[2].aggressor == "buy"
    k = KrakenParser()
    evs = list(
        k.events(
            [
                raw(
                    "ws",
                    1,
                    {
                        "channel": "book",
                        "type": "snapshot",
                        "data": [
                            {"bids": [{"price": 10, "qty": 1}], "asks": [{"price": 11, "qty": 2}]}
                        ],
                    },
                ),
                raw(
                    "ws",
                    2,
                    {
                        "channel": "book",
                        "type": "update",
                        "data": [{"bids": [{"price": 10, "qty": 0}], "asks": []}],
                    },
                ),
                raw(
                    "ws",
                    3,
                    {"channel": "trade", "data": [{"side": "sell", "price": 10.5, "qty": 1}]},
                ),
                raw("disconnect", 4, "x"),
            ]
        )
    )
    assert [e.kind for e in evs] == ["book", "book", "trade", "gap"]
    assert evs[1].book.best_bid() is None and evs[2].aggressor == "sell"
    assert isinstance(parser_for("kraken.BTCUSD"), KrakenParser)
    with pytest.raises(ValueError):
        parser_for("nowhere.X")


# --------------------------------------------------------------------------- shadow broker


def test_resting_bid_conservative_queue_vs_optimistic():
    res = {}
    for cons in (True, False):
        b = ShadowBroker(10_000, FillModel(cons, latency_ms=10, taker_fee=0.001, maker_fee=0.0))
        bk = book_of([(100, 5)], [(101, 5)])
        b.submit(Intent("place", "bid", "limit", 100, 2), 0, bk)
        b.on_event(MarketEvent(5_000_000, "book", bk))  # 5 ms: not live yet
        assert not b.orders[1].live
        b.on_event(MarketEvent(20_000_000, "book", bk))  # live, 5 ahead (conservative)
        b.on_event(trade(30_000_000, 100, 4, "sell"))  # at the price, 4 printed
        res[cons] = b.position
    assert res[True] == 0.0  # 4 of the 5 ahead traded, nothing for us
    assert res[False] == 2.0  # optimistic: no queue


def test_through_print_and_marketable_walk_with_fees():
    b = ShadowBroker(10_000, FillModel(True, latency_ms=0, taker_fee=0.01))
    bk = book_of([(100, 5)], [(101, 1), (102, 3)])
    b.submit(Intent("place", "bid", "limit", 99, 1), 0, bk)
    b.on_event(MarketEvent(0, "book", bk))
    b.on_event(trade(1, 98.5, 3, "sell"))  # through 99
    assert b.position == 1 and b.fills[-1].passive
    b.submit(Intent("place", "bid", "market", None, 2), 2, bk)
    b.on_event(MarketEvent(3, "book", bk))
    assert b.position == 3
    walked = [(f.price, f.qty) for f in b.fills[1:]]
    assert walked == [(101, 1), (102, 1)]
    assert b.fees == pytest.approx(0.01 * (101 + 102))
    assert b.cash == pytest.approx(10_000 - 99 - 101 - 102 - b.fees)


def test_cancel_modify_and_cash_check():
    b = ShadowBroker(1_000, FillModel(True, latency_ms=0))
    bk = book_of([(100, 1)], [(101, 1)])
    assert b.submit(Intent("place", "bid", "limit", 100, 20), 0, bk) is None and b.rejected == 1
    b.submit(Intent("place", "bid", "limit", 99, 1), 0, bk)
    b.submit(Intent("place", "bid", "limit", 98, 1), 0, bk)
    b.on_event(MarketEvent(1, "book", bk))
    b.submit(Intent("modify", "bid", "limit", 97, 1, slot=0), 2, bk)
    b.submit(Intent("cancel", "bid", slot=1), 2, bk)
    b.on_event(MarketEvent(3, "book", bk))
    assert [(o.price) for o in b.resting("bid")] == [97]
    kinds = [e["kind"] for e in b.events]
    assert kinds == ["place", "place", "modify", "cancel"]


def test_position_accounting_and_liquidation():
    b = ShadowBroker(10_000, FillModel(True, latency_ms=0, taker_fee=0.0))
    b._book_fill(2, 100)
    b._book_fill(-1, 110)
    assert b.position == 1 and b.realised == pytest.approx(10) and b.entry_vwap == 100
    b._book_fill(-3, 120)  # flip to short 2 at 120
    assert b.position == -2 and b.entry_vwap == 120 and b.realised == pytest.approx(30)
    b2 = ShadowBroker(1_000, FillModel(True, latency_ms=0, taker_fee=0.0))
    b2.position, b2.cash = 3.0, 700.0
    bk = book_of([(100, 1), (99, 1)], [(101, 1)])
    assert b2.liquidation_value(bk, haircut=0.5) == pytest.approx(700 + 100 + 99 + 99 * 0.5)


# --------------------------------------------------------------------------- adapter

INST = InstrumentMap(real_tick=0.5, size_per_contract=0.01)


def test_instrument_map_round_trip():
    assert INST.price_scale == 2.0 and INST.to_real_price(INST.to_sim_price(100.5)) == 100.5
    assert INST.contracts(0.05) == pytest.approx(5) and INST.real_qty(5) == pytest.approx(0.05)


def test_adapter_private_block_matches_gym_cda_when_flat():
    ad = MirrorAdapter(INST)
    bk = book_of([(50.0, 1.0), (49.5, 2.0)], [(50.5, 1.0), (51.0, 3.0)])
    obs = ad.public_obs(bk)
    env = ad.env
    assert (
        obs.shape == env.observation_space.shape
        if hasattr(env, "observation_space") and env.observation_space is not None
        else True
    )
    br = ShadowBroker(float(env.init_cash), FillModel())
    br.last_mid = bk.mid()
    mine = ad.private_block(br, bk.mid())
    theirs = env.set_private_state(env.traders[0])
    skip = {8}  # time_left: held constant live
    for i in range(len(mine)):
        if i not in skip:
            assert mine[i] == pytest.approx(theirs[i], abs=1e-6), (i, env.private_fields[i])


def test_adapter_public_obs_tracks_the_book_and_decodes_actions():
    from cda_rsi.evaluator.opponents import BUY_LIMIT, JOIN, PASS, SELL_MARKET, SELL_CANCEL, action

    ad = MirrorAdapter(INST)
    o1 = ad.public_obs(book_of([(50.0, 1.0)], [(50.5, 1.0)]))
    o2 = ad.public_obs(book_of([(60.0, 1.0)], [(60.5, 1.0)]))
    assert not np.allclose(o1, o2)
    R = ad.env.reference_price() / INST.price_scale  # real
    it = ad.decode(action(BUY_LIMIT, 2, JOIN, 0.0))
    assert it.kind == "place" and it.side == "bid" and it.type == "limit"
    assert it.price == pytest.approx(R - 2 * INST.real_tick) and it.qty == pytest.approx(
        INST.real_qty(1)
    )
    assert ad.decode(action(PASS)).kind == "none"
    m = ad.decode(action(SELL_MARKET, 0, JOIN, 1.0))
    assert m.type == "market" and m.price is None and m.qty > it.qty
    assert ad.decode(action(SELL_CANCEL)).slot == -1  # slot 0 cancels all, as in gym-CDA
    br = ShadowBroker(float(ad.env.init_cash) / 100, FillModel())
    obs = ad.observe(book_of([(60.0, 1.0)], [(60.5, 1.0)]), br)
    assert obs.shape == o1.shape and np.all(obs <= ad.env.obs_high + 1e-6)


def test_the_adapter_removes_its_temp_directory(tmp_path, monkeypatch):
    """#436: every adapter left a cda-rsi-mirror-* directory behind, in the working tree where
    the temp directory was not writable. Closed or collected, it is gone; one never started
    makes none."""
    import gc
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    dirs = lambda: sorted(tmp_path.glob("cda-rsi-mirror-*"))  # noqa: E731
    MirrorAdapter(INST)
    gc.collect()
    assert dirs() == []
    bk = book_of([(50.0, 1.0)], [(50.5, 1.0)])
    ad = MirrorAdapter(INST)
    ad.public_obs(bk)
    assert len(dirs()) == 1
    ad.close()
    assert dirs() == []
    ad.close()  # twice is harmless
    ad = MirrorAdapter(INST)
    ad.public_obs(bk)
    del ad
    gc.collect()
    assert dirs() == []


# --------------------------------------------------------------------------- baselines


def test_avellaneda_stoikov_quotes_and_skews_with_inventory():
    bk = book_of([(100, 1)], [(101, 1)])
    flat, longb = ShadowBroker(1e6, FillModel()), ShadowBroker(1e6, FillModel())
    longb.position = 5.0
    a1, a2 = (
        strategies.AvellanedaStoikov(1, 0.5, gamma=0.5),
        strategies.AvellanedaStoikov(1, 0.5, gamma=0.5),
    )
    for s, br in ((a1, flat), (a2, longb)):
        for m in (100, 101, 99.5, 100.5, 100):
            s.mids.append(m)
    q1 = {i.side: i.price for i in a1.decide(0, bk, flat)}
    q2 = {i.side: i.price for i in a2.decide(0, bk, longb)}
    assert q1["bid"] <= 100 and q1["ask"] >= 101
    assert q2["ask"] <= q1["ask"] and q2["bid"] <= q1["bid"]  # long: quotes move down
    capped = strategies.AvellanedaStoikov(1, 0.5, max_position=5)
    assert all(i.side == "ask" for i in capped.decide(0, bk, longb) if i.kind == "place")


def test_ofi_and_twap():
    assert strategies.OFIRule.flow((100, 1, 101, 1), (100, 3, 101, 1)) == 2  # bid size up
    assert strategies.OFIRule.flow((100, 1, 101, 1), (100, 1, 100.5, 2)) == -2
    s = strategies.OFIRule(1, threshold=1.5, max_position=1)
    br = ShadowBroker(1e6, FillModel())
    s.decide(0, book_of([(100, 1)], [(101, 1)]), br)
    out = s.decide(1, book_of([(100, 4)], [(101, 1)]), br)
    assert out and out[0].side == "bid" and out[0].type == "market"
    t = strategies.TWAP(10, horizon_s=10, slices=5)
    total = sum(i.qty for k in range(0, 11) for i in t.decide(k * S, None, br))
    assert total == pytest.approx(10)


# --------------------------------------------------------------------------- risk


def test_risk_limits_log_vs_enforce_and_kill(tmp_path):
    br = ShadowBroker(10_000, FillModel())
    big = Intent("place", "bid", "limit", 100, 50)
    log = risk.RiskManager({"max_order_qty": 10, "max_position": 20}, "log")
    ok, why = log.check(big, 0, br, 100)
    assert ok and set(why) == {"max_order_qty", "max_position"}
    enf = risk.RiskManager({"max_order_qty": 10}, "enforce", state_file=str(tmp_path / "s.json"))
    assert enf.check(big, 0, br, 100)[0] is False
    assert enf.check(Intent("place", "bid", "limit", 130, 1), 0, br, 100)[1] == ["price_band_bps"]
    enf.mark(0, 10_000, 10_000)
    enf.mark(1, 9_700, 10_000)  # -3% in a day
    assert enf.killed
    assert enf.check(Intent("place", "bid", "limit", 100, 1), 2, br, 100)[0] is False
    assert enf.check(Intent("cancel", "bid", slot=-1), 2, br, 100)[0] is True
    again = risk.RiskManager({}, "enforce", state_file=str(tmp_path / "s.json"))
    assert again.killed  # survives a restart
    again.reset_kill()
    assert not again.killed
    kf = tmp_path / "KILL"
    r = risk.RiskManager({}, "enforce", kill_file=str(kf))
    assert r.check(Intent("place", "bid", "limit", 100, 1), 0, br, 100)[0]
    kf.write_text("")
    assert not r.check(Intent("place", "bid", "limit", 100, 1), 1, br, 100)[0]
    with pytest.raises(KeyError):
        risk.RiskManager({"nope": 1})


def test_order_rate_limit():
    r = risk.RiskManager({"max_orders_per_min": 2}, "enforce")
    br = ShadowBroker(1e6, FillModel())
    i = Intent("place", "bid", "limit", 100, 1)
    assert [r.check(i, k * S, br, 100)[0] for k in range(3)] == [True, True, False]
    assert r.check(i, 61 * S, br, 100)[0]


def test_a_modify_is_checked_as_the_order_it_sends():
    # A modify is a cancel and a new order of its quantity (#27): it meets the size and
    # position limits net of the order it replaces, and counts against the order rate.
    r = risk.RiskManager({"max_order_qty": 2, "max_position": 3}, "enforce")
    br = ShadowBroker(1e6, FillModel())
    assert r.check(Intent("modify", "bid", "limit", 100, 100), 0, br, 100) == (True, [])
    br.submit(Intent("place", "bid", "limit", 99, 2), 0, L2Book())
    ok, why = r.check(Intent("modify", "bid", "limit", 100, 100), 0, br, 100)
    assert not ok and why == ["max_order_qty", "max_position"]
    # Replacing the 2 resting with 2 leaves the position within 3: the old order comes off.
    assert r.check(Intent("modify", "bid", "limit", 100, 2), 0, br, 100) == (True, [])
    rate = risk.RiskManager({"max_orders_per_min": 1}, "enforce")
    assert rate.check(Intent("modify", "bid", "limit", 100, 1), 0, br, 100)[0]
    assert not rate.check(Intent("place", "bid", "limit", 100, 1), S, br, 100)[0]


# --------------------------------------------------------------------------- metrics


def test_metrics_known_values():
    day = 86400 * S
    navs = [(0, 100.0), (day // 2, 101.0), (day + 1, 103.0), (2 * day + 1, 102.0)]
    assert metrics.daily_pnl(navs) == {"1970-01-01": 1.0, "1970-01-02": 2.0, "1970-01-03": -1.0}
    assert metrics.max_drawdown([100, 120, 90, 130]) == pytest.approx(-0.25)
    assert metrics.sharpe([1.0, 1.0]) is None
    r = list(np.random.default_rng(0).normal(0.002, 0.01, 250))
    one, many = metrics.deflated_sharpe(r, 1), metrics.deflated_sharpe(r, 100)
    assert 0 <= many < one <= 1
    assert metrics.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    fills = [
        SimpleNamespace(t_ns=0, side="bid", mid=100.0),
        SimpleNamespace(t_ns=0, side="ask", mid=100.0),
    ]
    mo = metrics.markouts(fills[:1], [(0, 100.0), (2 * S, 101.0), (70 * S, 99.0)])
    assert mo == {"1s": 1.0, "10s": -1.0, "60s": -1.0}


# --------------------------------------------------------------------------- registry


def _spec(window="w1", **kw):
    spec = {
        "window": window,
        "stage": "V0",
        "feed": "binance:TEST",
        "instrument": {
            "map": {"real_tick": 0.5, "size_per_contract": 0.01},
            "baseline_qty": 0.01,
            "max_position": 0.05,
        },
        "candidates": [
            {"name": "a", "checkpoint": "/ck", "module_id": "policy_0", "sim_score": 0.01},
            {"name": "b", "checkpoint": "/ck", "module_id": "policy_1", "sim_score": 0.02},
        ],
        "capital": 10_000.0,
        "start_utc": "2026-01-01T00:00:00Z",
        "hours": 1.0,
        "decide_ms": 1000.0,
        "fill": {"latency_ms": 50.0, "taker_fee": 0.001},
        "thresholds": {},
    }
    spec.update(kw)
    return spec


def test_registry_once_and_score_once(tmp_path):
    reg = str(tmp_path)
    hasher = lambda ck, m: f"h-{m}"  # noqa: E731
    registry.register(_spec(), reg, hasher)
    with pytest.raises(registry.RegistryError):
        registry.register(_spec(), reg, hasher)
    doc = registry.load("w1", reg)
    assert (
        doc["candidates"][0]["sha256"] == "h-policy_0"
        and doc["thresholds"]["min_deflated_sharpe"] == 0.95
    )
    assert registry.verify_candidates(doc, hasher) == []
    assert registry.verify_candidates(doc, lambda ck, m: "changed") == ["a", "b"]
    registry.claim_scoring("w1", reg)
    with pytest.raises(registry.RegistryError):
        registry.claim_scoring("w1", reg)
    assert len(registry.claim_scoring("w1", reg, rescore_reason="bug fix")["scoring"]) == 2
    for bad in ("", "../x", ".hidden"):
        with pytest.raises(registry.RegistryError):
            registry.path_for(bad, reg)
    with pytest.raises(registry.RegistryError):
        registry.register({"window": "x"}, reg, hasher)


# --------------------------------------------------------------------------- the shadow runner (V0)


def write_recording(root, seconds=120, seed=0, feed="binance.TEST", t0=1_767_225_600 * S):
    """A synthetic Binance recording: a snapshot, a random-walk book, and trades."""
    rng = np.random.default_rng(seed)
    d = os.path.join(root, feed, "20260101")
    os.makedirs(d, exist_ok=True)
    mid, uid = 100.0, 10
    lines = [
        RawMessage(
            feed,
            t0,
            "snapshot",
            json.dumps(
                {
                    "lastUpdateId": uid,
                    "bids": [[str(mid - 0.5 * k), "1"] for k in range(1, 6)],
                    "asks": [[str(mid + 0.5 * k), "1"] for k in range(1, 6)],
                }
            ),
        ).to_json()
    ]
    prev = mid
    for s in range(1, seconds * 4):
        t = t0 + s * S // 4
        mid = prev + 0.5 * rng.choice([-1, 0, 1])
        bids = [[str(prev - 0.5 * k), "0"] for k in range(1, 6)] + [
            [str(mid - 0.5 * k), str(1 + rng.integers(3))] for k in range(1, 6)
        ]
        asks = [[str(prev + 0.5 * k), "0"] for k in range(1, 6)] + [
            [str(mid + 0.5 * k), str(1 + rng.integers(3))] for k in range(1, 6)
        ]
        uid += 1
        lines.append(
            RawMessage(
                feed,
                t,
                "ws",
                json.dumps(
                    {"data": {"e": "depthUpdate", "U": uid, "u": uid, "b": bids, "a": asks}}
                ),
            ).to_json()
        )
        side = rng.choice(["buy", "sell"])
        px = mid + 0.5 if side == "buy" else mid - 0.5
        lines.append(
            RawMessage(
                feed,
                t + 1,
                "ws",
                json.dumps({"data": {"e": "trade", "p": str(px), "q": "2", "m": side == "sell"}}),
            ).to_json()
        )
        prev = mid
    with gzip.open(os.path.join(d, "00.jsonl.gz"), "wt") as fh:
        fh.write("\n".join(lines) + "\n")
    return feed


def test_shadow_runner_end_to_end_on_a_recording(tmp_path):
    from cda_rsi.evaluator.opponents import BUY_LIMIT, SELL_LIMIT, JOIN, action

    write_recording(str(tmp_path / "rec"))
    reg = str(tmp_path / "reg")
    registry.register(_spec(), reg, lambda ck, m: "h")
    doc = registry.claim_scoring("w1", reg)
    k = {"n": 0}

    def quoter(obs):  # alternates passive bids and asks at the touch
        k["n"] += 1
        return action(BUY_LIMIT if k["n"] % 2 else SELL_LIMIT, 0, JOIN, 0.0)

    runner = shadow_run.runner_for(doc, {"a": quoter, "b": lambda obs: action(0)})
    runner.run(shadow_run.replay_events(doc, str(tmp_path / "rec")))
    rep = shadow_run.save_report(str(tmp_path / "out"), "w1", runner, doc)
    names = {(r["name"], r["model"]) for r in rep["lanes"]}
    assert ("a", "conservative") in names and ("baseline:avellaneda_stoikov", "optimistic") in names
    lane = {(r["name"], r["model"]): r for r in rep["lanes"]}
    assert lane[("a", "conservative")]["orders"] > 0 and lane[("b", "conservative")]["orders"] == 0
    # The lanes diverge (fills change cash and position, so later orders differ): only check
    # that both models filled something.
    assert lane[("a", "optimistic")]["fills"] > 0 and lane[("a", "conservative")]["fills"] > 0
    assert lane[("baseline:do_nothing", "conservative")]["return"] == 0.0
    j = rep["judgement"]["candidates"]["a"]
    assert set(j) >= {"conservative", "optimistic", "passed", "failed_on", "sim_to_live"}
    assert rep["events"] > 900 and rep["gaps"] == 0
    md = open(tmp_path / "out" / "w1" / "report.md").read()
    assert "RQ7" in md and "baseline:ofi" in md
    assert shadow_run.main(["report", "--window", "w1", "--out", str(tmp_path / "out")]) == 0


def test_register_command(tmp_path):
    assert (
        shadow_run.main(
            [
                "--registry",
                str(tmp_path),
                "register",
                "--window",
                "w9",
                "--stage",
                "V1",
                "--feed",
                "binance:BTCUSDT",
                "--tick",
                "0.01",
                "--size-per-contract",
                "0.0001",
                "--hours",
                "24",
                "--start-utc",
                "2026-12-07T00:00:00Z",
                "--baseline-qty",
                "0.001",
                "--max-position",
                "0.01",
            ]
        )
        == 0
    )
    doc = registry.load("w9", str(tmp_path))
    assert doc["instrument"]["map"]["real_tick"] == 0.01 and doc["candidates"] == []


def test_judge_fails_a_candidate_that_only_wins_optimistically():
    lanes = []
    for name, ret_c, ret_o in (("a", -0.01, 0.02), ("baseline:do_nothing", 0.0, 0.0)):
        for model, ret in (("conservative", ret_c), ("optimistic", ret_o)):
            lanes.append(
                {
                    "name": name,
                    "model": model,
                    "return": ret,
                    "deflated_sharpe": 0.99,
                    "conduct": {"flags": []},
                    "risk": {"killed": False},
                }
            )
    doc = {
        "thresholds": dict(registry.DEFAULT_THRESHOLDS),
        "candidates": [{"name": "a", "sim_score": 0.01}],
    }
    j = shadow_run.judge(lanes, doc)["candidates"]["a"]
    assert (
        not j["passed"]
        and j["profitable_only_optimistic"]
        and j["sim_to_live"] == pytest.approx(-1.0)
    )


# --------------------------------------------------------------------------- brokers and V2


def test_fake_broker_paper_check_passes():
    b = FakeBroker()
    steps = paper_check.run_check(b, price=5000, qty=1, settle=lambda: None)
    assert [s["ok"] for s in steps] == [True] * len(steps), steps
    assert any("cancel" in c for c in b.calls) and b.calls[-1] == "disconnect"


def test_paper_check_refuses_a_live_account_and_reports_a_lost_order():
    steps = paper_check.run_check(FakeBroker(account_no="U1234567"), 5000, 1, settle=lambda: None)
    assert steps[0]["ok"] is False and "U1234567" in steps[0]["detail"]

    def lossy_reconnect(b):  # the gateway forgets the order across the reconnect
        b.connect()
        for o in b.open_orders():
            o.status = "cancelled"

    steps = paper_check.run_check(
        FakeBroker(), 5000, 1, settle=lambda: None, reconnect=lossy_reconnect
    )
    assert {s["step"]: s["ok"] for s in steps}["reconnect and reconcile"] is False


def test_rate_limiter_and_reconcile():
    t = [0.0]
    slept = []
    rl = RateLimiter(
        2.0, clock=lambda: t[0], sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s))
    )
    rl.wait()
    rl.wait()
    assert slept == [pytest.approx(0.5)]
    b = FakeBroker()
    b.connect()
    oid = b.place(Intent("place", "bid", "limit", 1, 2))
    b.fill(oid, 1, 1)
    assert reconcile({oid: 1.0, "zz": 1.0}, b) == {
        "missing_at_broker": ["zz"],
        "unknown_at_broker": [],
        "qty_mismatch": [],
    }
    assert b.position() == 1 and b.account()["cash"] == pytest.approx(100_000 - 1)


class _FakeIB:
    def __init__(self, accounts):
        self.accounts, self.connected, self.placed, self.cancelled = accounts, False, [], []
        self.trades = []

    def connect(self, host, port, clientId):
        self.connected = True

    def disconnect(self):
        self.connected = False

    def isConnected(self):
        return self.connected

    def managedAccounts(self):
        return self.accounts

    def qualifyContracts(self, c):
        c.conId = 42
        return [c]

    def placeOrder(self, contract, order):
        order.orderId = len(self.placed) + 1
        self.placed.append(order)
        t = SimpleNamespace(
            order=order, orderStatus=SimpleNamespace(status="Submitted", filled=0.0)
        )
        self.trades.append(t)
        return t

    def cancelOrder(self, order):
        self.cancelled.append(order.orderId)
        for t in self.trades:
            if t.order is order:
                t.orderStatus.status = "Cancelled"

    def openTrades(self):
        return [t for t in self.trades if t.orderStatus.status == "Submitted"]

    def positions(self, account):
        return [SimpleNamespace(contract=SimpleNamespace(conId=42), position=3.0)]

    def accountSummary(self, account):
        return [SimpleNamespace(tag="NetLiquidation", value="1000000", currency="USD")]

    def fills(self):
        return []


def _fake_lib(accounts):
    ib = _FakeIB(accounts)

    class Order(SimpleNamespace):
        pass

    return SimpleNamespace(
        IB=lambda: ib,
        Contract=lambda **kw: SimpleNamespace(**kw),
        LimitOrder=lambda action, qty, price: Order(
            action=action, totalQuantity=qty, lmtPrice=price, orderType="LMT"
        ),
        MarketOrder=lambda action, qty: Order(
            action=action, totalQuantity=qty, lmtPrice=0.0, orderType="MKT"
        ),
    ), ib


def test_ibkr_connector_on_a_fake_ib():
    from cda_rsi.live.ibkr import IBKRBroker

    lib, ib = _fake_lib(["DU123"])
    b = IBKRBroker({"secType": "FUT", "symbol": "MES"}, lib=lib, sleep=lambda s: None)
    b.connect()
    assert b.account_id() == "DU123" and b.contract.conId == 42
    oid = b.place(Intent("place", "bid", "limit", 5000.25, 1))
    assert (
        ib.placed[0].action == "BUY"
        and ib.placed[0].tif == "DAY"
        and ib.placed[0].account == "DU123"
    )
    assert [o.id for o in b.open_orders()] == [oid] and b.open_orders()[0].price == 5000.25
    b.cancel(oid)
    assert b.open_orders() == [] and b.position() == 3.0 and b.account()["NetLiquidation"] == 1e6
    lib2, _ = _fake_lib(["U999"])
    with pytest.raises(NotPaperAccount):
        IBKRBroker({"symbol": "X"}, lib=lib2, sleep=lambda s: None).connect()
    lib3, ib3 = _fake_lib(["DU1"])
    flaky = IBKRBroker({"symbol": "X"}, lib=lib3, sleep=lambda s: None)
    calls = {"n": 0}
    real = ib3.connect

    def connect(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionRefusedError
        real(*a, **k)

    ib3.connect = connect
    flaky.ensure_connected()
    assert flaky.is_connected() and calls["n"] == 3


def _kraken_book(typ, bids=(), asks=(), checksum=None):
    """A Kraken v2 book message with numbers written as given (text keeps trailing zeros)."""
    levels = lambda xs: ",".join(f'{{"price":{p},"qty":{q}}}' for p, q in xs)  # noqa: E731
    entry = f'"bids":[{levels(bids)}],"asks":[{levels(asks)}]'
    if checksum is not None:
        entry += f',"checksum":{checksum}'
    text = f'{{"channel":"book","type":"{typ}","data":[{{"symbol":"BTC/USD",{entry}}}]}}'
    return RawMessage("kraken.BTCUSD", 1, "ws", text)


def test_kraken_checksum_on_a_hand_computed_string():
    import zlib

    from cda_rsi.live.book import kraken_checksum

    # Asks low to high, then bids high to low; "." removed, leading zeros stripped, the text as
    # sent: 0.00100000 -> "100000", 45285.2 -> "452852".
    want = zlib.crc32(b"452852" + b"100000" + b"452800" + b"15")
    assert kraken_checksum([("45285.2", "0.00100000")], [("45280.0", "1.5")]) == want


def test_kraken_book_is_cut_to_its_depth_and_checks_its_checksum():
    from cda_rsi.live.book import kraken_checksum

    k = KrakenParser(depth=2)
    k.parse(_kraken_book("snapshot", bids=[("10.0", "1.0"), ("9.0", "1.0")], asks=[("11.0", "2")]))
    # A better bid pushes 9.0 below the depth; Kraken sends no delete for it.
    k.parse(_kraken_book("update", bids=[("10.5", "3.00")]))
    assert sorted(k.book.bids) == [10.0, 10.5]
    # Price moves down: 10.5 and 10.0 deleted. The cut level must not come back.
    k.parse(_kraken_book("update", bids=[("10.5", "0"), ("10.0", "0")]))
    assert k.book.best_bid() is None

    good = kraken_checksum([("11.0", "2")], [("8.0", "1.50")])
    (ev,) = k.parse(_kraken_book("update", bids=[("8.0", "1.50")], checksum=good))
    assert ev.kind == "book" and (k.checksum_ok, k.checksum_bad) == (1, 0)
    (ev,) = k.parse(_kraken_book("update", bids=[("7.0", "1")], checksum=good))
    assert ev.kind == "book" and k.checksum_bad == 1  # "count": the book is kept

    strict = KrakenParser(checksum="strict")
    strict.parse(_kraken_book("snapshot", bids=[("10.0", "1")], asks=[("11.0", "1")]))
    (ev,) = strict.parse(_kraken_book("update", bids=[("9.0", "1")], checksum=123))
    assert ev.kind == "gap" and not strict.known
    assert strict.parse(_kraken_book("update", bids=[("9.5", "1")])) == []  # unknown until snap
    with pytest.raises(ValueError):
        KrakenParser(checksum="maybe")
    assert parser_for("kraken.BTCUSD", depth=10).depth == 10
