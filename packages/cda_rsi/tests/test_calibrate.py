"""Phase 1b: the simulator calibration (plan §7.1.2)."""

from __future__ import annotations

import gzip
import json
import os

import numpy as np
import pytest

from cda_rsi.calibrate import cli
from cda_rsi.calibrate import fit as F
from cda_rsi.calibrate import series as SR
from cda_rsi.calibrate import stats as ST
from cda_rsi.calibrate.distance import CAP, Target, compare, largest
from cda_rsi.curriculum import regimes as R
from cda_rsi.curriculum import state as S
from cda_rsi.live.adapter import InstrumentMap
from cda_rsi.live.sources import RawMessage

S_NS = 1_000_000_000
DAY0 = 1_767_225_600 * S_NS  # 2026-01-01T00:00:00Z


# --------------------------------------------------------------------------- series


def _book_msg(feed, t, uid, bids, asks):
    data = {"data": {"e": "depthUpdate", "U": uid, "u": uid, "b": bids, "a": asks}}
    return RawMessage(feed, t, "ws", json.dumps(data)).to_json()


def write_two_day_recording(root, feed="binance.TEST"):
    """A Binance recording: 10 s before midnight, a disconnect, 10 s after it, with trades."""
    lines = {"20251231": [], "20260101": []}
    for day, t0 in (("20251231", DAY0 - 10 * S_NS), ("20260101", DAY0)):
        snap = {"lastUpdateId": 1, "bids": [["99", "5"], ["98", "4"]], "asks": [["101", "5"]]}
        lines[day].append(RawMessage(feed, t0, "snapshot", json.dumps(snap)).to_json())
        uid = 1
        for s in range(1, 10):
            uid += 1
            t = t0 + s * S_NS
            # The touch bid's size grows by one each second.
            lines[day].append(_book_msg(feed, t, uid, [["99", str(5 + s)]], []))
            trade = {"data": {"e": "trade", "p": "101", "q": "2", "m": False}}
            lines[day].append(RawMessage(feed, t + 1, "ws", json.dumps(trade)).to_json())
        if day == "20251231":
            lines[day].append(RawMessage(feed, t0 + 9 * S_NS + 2, "disconnect", "").to_json())
    for day, ls in lines.items():
        d = os.path.join(root, feed, day)
        os.makedirs(d, exist_ok=True)
        with gzip.open(os.path.join(d, "00.jsonl.gz"), "wt") as fh:
            fh.write("\n".join(ls) + "\n")
    return feed


def test_a_recording_becomes_one_series_per_utc_day_in_ticks_and_contracts(tmp_path):
    feed = write_two_day_recording(str(tmp_path))
    inst = InstrumentMap(real_tick=0.5, size_per_contract=0.5, levels=3)
    days = SR.from_recording(str(tmp_path), feed, inst, interval_s=1.0)
    assert sorted(days) == ["20251231", "20260101"]
    s = days["20260101"]
    # Samples at t0+1 .. t0+9: the trade 1 ns after the last update closes the sample at t0+9.
    assert len(s) == 9
    assert s.bid_px[0, 0] == 99 / 0.5 and s.ask_px[0, 0] == 101 / 0.5
    # Sample i, at t0+1+i, holds the update made at that instant.
    assert s.bid_sz[0, 0] == 6 / 0.5
    assert s.bid_sz[8, 0] == 14 / 0.5
    assert np.isnan(s.ask_px[0, 1])
    # A trade at t0+s+1ns belongs to the sample at t0+s+1 (index s); the last is still open.
    assert list(s.trade_i) == list(range(1, 9))
    assert np.allclose(s.trade_sz, 4.0) and np.all(s.trade_sign == 1)
    assert len(set(s.segment)) == 1


def test_excluded_windows_are_cut_like_gaps(tmp_path):
    feed = write_two_day_recording(str(tmp_path))
    inst = InstrumentMap(real_tick=1.0, size_per_contract=1.0, levels=3)
    window = (DAY0 + 3 * S_NS, DAY0 + 6 * S_NS)
    s = SR.from_recording(str(tmp_path), feed, inst, exclude=[window])["20260101"]
    full = SR.from_recording(str(tmp_path), feed, inst)["20260101"]
    # Samples at t0+1 and t0+2 before the window; sampling restarts one interval after the
    # first update past it (t0+6), so t0+7 .. t0+9: two segments, five samples.
    assert len(full) == 9 and len(s) == 5
    assert list(s.segment) == [0, 0, 1, 1, 1]


def test_registry_exclusions_cut_unscored_windows_only(tmp_path):
    for name, scored in (("open", False), ("done", True)):
        doc = {"start_utc": "2026-01-01T00:00:00Z", "hours": 2.0, "scoring": []}
        if scored:
            doc["scoring"] = [{"utc": "x", "reason": "first"}]
        (tmp_path / f"{name}.json").write_text(json.dumps(doc))
    assert F.registry_exclusions(str(tmp_path)) == [(DAY0, DAY0 + 2 * 3600 * S_NS)]
    assert F.registry_exclusions(str(tmp_path / "missing")) == []


def test_a_replay_csv_has_no_trades(tmp_path):
    from cda_rsi.market.convert import SAMPLE, from_imbalance_csv, write_replay

    with pytest.raises(ValueError, match="not a replay CSV"):
        SR.from_replay_csv(SAMPLE, InstrumentMap(1.0, 0.01))
    path = str(tmp_path / "r.csv")
    write_replay(from_imbalance_csv(SAMPLE, 10, 1.0), path, 10)
    s = SR.from_replay_csv(path, InstrumentMap(1.0, 0.01, levels=10))
    assert len(s) == 64 and not s.has_trades
    st = ST.compute(s)
    for k in ST.NEEDS_TRADES:
        assert st[k] is None
    assert st["spread_mean"] is not None and st["add_1"] is not None


# --------------------------------------------------------------------------- statistics


def _series(bids, asks, trades=(), segment=None):
    b = SR.Builder(levels=3, tick=1.0, size_unit=1.0)
    for i, (bd, ak) in enumerate(zip(bids, asks)):
        for j, px, sz, sign in trades:
            if j == i:
                b.trade(px, sz, sign)
        if segment and i in segment:
            b.gap()
        b.sample(bd, ak)
    return b.build()


def test_statistics_on_a_book_with_known_answers():
    # The mid alternates 100, 101, 100, 101: spread 2, one level each side at size 10.
    bids, asks = [], []
    for i in range(8):
        m = 100 + (i % 2)
        bids.append([(m - 1, 10.0), (m - 2, 4.0)])
        asks.append([(m + 1, 10.0)])
    s = _series(bids, asks, trades=[(2, 101.0, 3.0, 1), (5, 101.0, 1.0, 1)])
    st = ST.compute(s)
    assert st["spread_mean"] == 2 and st["spread_p90"] == 2
    assert st["depth_1"] == 10 and st["depth_2"] == 2  # bids 4, asks missing as 0
    assert st["gap_mean"] == 1
    assert st["ret_std_1"] == pytest.approx(np.std([1, -1, 1, -1, 1, -1, 1]))
    assert st["ret_acf_1"] == pytest.approx(-1.0)
    assert st["trade_rate"] == pytest.approx(2 / 8)
    assert st["volume_rate"] == pytest.approx(4 / 8)
    assert st["trade_size_mean"] == 2
    # The mid's change is +1 when the touch moves up (positive OFI) and -1 when down.
    assert st["ofi_corr_0"] == pytest.approx(1.0)


def test_order_flow_separates_adds_cancels_and_trades():
    bids = [[(99, 10.0)], [(99, 14.0)], [(99, 6.0)], [(99, 6.0)]]
    asks = [[(101, 5.0)], [(101, 5.0)], [(101, 5.0)], [(101, 2.0)]]
    # Step 2: the bid falls 8, 3 of it traded (a seller hit it): 5 cancelled.
    # Step 3: the ask falls 3, all traded (a buyer lifted it): nothing cancelled.
    s = _series(bids, asks, trades=[(2, 99.0, 3.0, -1), (3, 101.0, 3.0, 1)])
    st = ST.compute(s)
    assert st["add_1"] == pytest.approx(4 / 3)
    assert st["cancel_1"] == pytest.approx(5 / 3)


def test_no_statistic_spans_a_gap():
    bids = [[(99, 1.0)], [(109, 1.0)], [(99, 1.0)], [(109, 1.0)]]
    asks = [[(101, 1.0)], [(111, 1.0)], [(101, 1.0)], [(111, 1.0)]]
    s = _series(bids, asks, segment={1, 2, 3})  # every sample its own segment
    st = ST.compute(s)
    assert st["ret_std_1"] is None and st["add_1"] is None


def test_the_simulated_market_repeats_under_a_seed_and_defines_every_statistic():
    a = SR.simulate({}, 120, seed=3)
    b = SR.simulate({}, 120, seed=3)
    assert len(a) == 120 and a.has_trades
    assert np.array_equal(a.bid_px, b.bid_px, equal_nan=True)
    assert np.array_equal(a.trade_sz, b.trade_sz)
    st = ST.compute(a)
    assert st["spread_mean"] >= 2 and st["trade_rate"] > 0
    # gym-CDA's market makers quote 3 levels of 20 by default.
    assert st["depth_4"] == 0 and st["depth_2"] == pytest.approx(20, abs=3)


# --------------------------------------------------------------------------- distance


def test_target_scales_by_the_spread_across_days_with_a_floor():
    t = Target({"d1": {"a": 1.0, "b": 10.0}, "d2": {"a": 3.0, "b": 10.0}})
    assert t.centre == {"a": 2.0, "b": 10.0}
    assert t.scale["a"] == pytest.approx(np.std([1, 3], ddof=1))
    assert t.scale["b"] == pytest.approx(1.0)  # 10% of the centre
    z = t.residuals({"a": 2.0, "b": 12.0})
    assert z == {"a": 0.0, "b": pytest.approx(2.0)}
    assert t.distance({"a": 2.0, "b": 10.0}) == 0.0
    # A missing statistic costs the full cap, more than any finite miss.
    assert t.distance({"a": 2.0, "b": None}) == pytest.approx(CAP / np.sqrt(2))
    assert t.distance({"a": 2.0, "b": 40.0}) < t.distance({"a": 2.0, "b": None})
    assert largest(t.residuals({"a": 2.0, "b": None}), 1) == [("b", None)]


def test_gate_a_compares_statistic_by_statistic():
    t = Target({"d": {"a": 1.0, "b": 1.0, "c": 1.0}})
    res = compare(t, {"a": 1.0, "b": 1.0, "c": 1.5}, {"a": 2.0, "b": 2.0, "c": 1.0})
    assert res["passed"] and res["closer"] == 2 and res["worse"] == ["c"]
    res = compare(t, {"a": 1.5, "b": 2.0, "c": 2.0}, {"a": 1.0, "b": 1.0, "c": 1.0})
    assert not res["passed"]


# --------------------------------------------------------------------------- the search space


def test_encode_and_decode_stay_in_bounds_and_keep_integers():
    names = F.keys()
    assert set(names) == set(R.KEYS)
    d = R.defaults()
    assert F.decode(F.encode(d, names), names) == {k: R._cast(k, d[k]) for k in names}
    x = F.decode([2.0] * len(names), names)
    for k, v in x.items():
        lo, hi, integer = R.KEYS[k]
        assert v == (int(hi) if integer else hi)
        assert isinstance(v, int) == integer
    with pytest.raises(KeyError):
        F.keys(["fees"])


def test_every_decoded_point_is_a_valid_gym_cda_market():
    rng = np.random.default_rng(0)
    names = F.keys()
    for _ in range(4):
        p = F.decode(rng.random(len(names)), names)
        s = SR.simulate(F.exogenous(p), 20, seed=1)
        assert len(s) == 20


def test_regimes_carry_calibration_keys_that_mutation_never_moves():
    reg = R.make({"market_makers.level_size": 50, "noise_traders.arrival_prob": 0.7})
    rng = np.random.default_rng(0)
    for _ in range(50):
        reg = R.mutate(reg, rng, changes=3, step=0.5)
        assert reg["params"]["market_makers.level_size"] == 50
    # The draws over SPACE are what they were before EXTRA existed.
    a = R.mutate(R.base(), np.random.default_rng(1), 2, 0.25)
    assert set(a["params"]) <= set(R.SPACE)
    with pytest.raises(KeyError):
        R.make({"fees.maker": 1})


def test_mutation_steps_follow_the_calibrated_spread():
    key = "noise_traders.arrival_prob"
    reg = R.make({key: 0.5 + 1e-3})
    tiny = {k: 1e-9 for k in R.SPACE}
    child = R.mutate(reg, np.random.default_rng(0), changes=len(R.SPACE), scales=tiny)
    assert child["params"].get(key, R.defaults()[key]) == pytest.approx(0.5 + 1e-3, abs=1e-6)


def _fit_result(params):
    return {
        "regime": R.make(params),
        "spread": {"noise_traders.arrival_prob": 0.05, "market_makers.level_size": 3.0},
    }


def test_the_calibrated_centre_roots_phase_2s_generator(monkeypatch, tmp_path):
    from cda_rsi import phase2

    path = tmp_path / "fit.json"
    path.write_text(json.dumps(_fit_result({"noise_traders.arrival_prob": 0.8})))
    reg, scales = R.load_centre(str(path))
    assert reg["name"].startswith("cal_") and reg["params"] == {"noise_traders.arrival_prob": 0.8}
    assert scales == {"noise_traders.arrival_prob": 0.05}  # EXTRA keys are not mutated
    cfg = phase2.settings({"centre": str(path), "proposals": 3})
    anchor, _ = phase2.root(cfg)
    st = S.initial("curriculum", anchor)
    assert st["regimes"][0]["name"] == reg["name"]

    def measure(candidates, *a, **k):
        return [
            {
                "regime": r["name"],
                "agent": -0.05,
                "oracle": 0.01,
                "regret": 0.06,
                "invariant_hits": 0,
            }
            for r in candidates
        ]

    monkeypatch.setattr(phase2, "measure_regimes", measure)
    rec = phase2.regime_step(st, {"kind": "idle"}, cfg, {}, np.random.default_rng(0), 1)
    assert reg["name"] not in rec["kept"]  # the root is kept by weight, not by regret
    assert st["regimes"][0]["name"] == reg["name"]
    assert st["regimes"][0]["weight"] == cfg["base_weight"]
    for child in st["regimes"][1:]:
        assert child["params"].get("noise_traders.arrival_prob") is not None
    assert phase2.root(phase2.settings())[0] == R.base()


# --------------------------------------------------------------------------- the fit


def test_the_fit_moves_toward_a_market_with_known_parameters():
    truth = {"noise_traders.arrival_prob": 0.9, "noise_traders.max_size": 25}
    days = {
        f"d{s}": ST.compute(SR.simulate(F.exogenous(truth), 150, seed=50 + s)) for s in range(2)
    }
    target = Target(days)
    cfg = {"evals": 25, "popsize": 6, "episodes": 1, "steps": 150, "seed": 0}
    res = F.fit(target, cfg, names=list(truth))
    assert res["distance"] < res["default"]["distance"]
    assert res["evals"] >= 25 and set(res["spread"]) == set(truth)
    assert res["params"]["noise_traders.max_size"] > R.defaults()["noise_traders.max_size"]
    ck = F.check(res, target)
    assert ck["seeds"][0] == F.CHECK_SEED and set(ck["rows"]) == set(target.names)


def test_split_days():
    days = {"a": {}, "b": {}, "c": {}}
    assert F.split_days(days) == (["a", "b", "c"], [])
    assert F.split_days(days, last=1) == (["a", "b"], ["c"])
    assert F.split_days(days, holdout=["a"]) == (["b", "c"], ["a"])
    with pytest.raises(KeyError):
        F.split_days(days, holdout=["z"])
    with pytest.raises(ValueError):
        F.split_days(days, last=3)


# --------------------------------------------------------------------------- command line


def test_the_command_line_end_to_end_on_the_bundled_sample(tmp_path, capsys):
    from cda_rsi.market.convert import SAMPLE, from_imbalance_csv, write_replay

    snaps = list(from_imbalance_csv(SAMPLE, 10, 1.0))
    a, b = str(tmp_path / "a.csv"), str(tmp_path / "b.csv")
    write_replay(snaps[:32], a, 10)
    write_replay(snaps[32:], b, 10)
    out = str(tmp_path / "cal")
    stats_path = str(tmp_path / "stats.json")
    inst = ["--real-tick", "1", "--size-per-contract", "0.01"]
    assert cli.main(["stats", "--replay", a, "--replay", b, *inst, "--out", stats_path]) == 0
    args = ["fit", "--stats", stats_path, "--holdout", "b", "--out", out]
    args += ["--evals", "7", "--popsize", "6", "--episodes", "1", "--steps", "60"]
    assert cli.main(args) == 0
    for f in ("stats", "fit", "check", "panel", "report"):
        assert os.path.exists(os.path.join(out, cli.FILES[f])), f
    panel = json.load(open(os.path.join(out, cli.FILES["panel"])))
    assert panel["split"] == "validation" and panel["env"]["exogenous"]["enabled"] is True
    text = open(os.path.join(out, cli.FILES["report"])).read()
    assert "Gate (a)" in text and "Not measured yet" in text

    capsys.readouterr()
    assert cli.main(["train-args", "--out", out]) == 0
    line = capsys.readouterr().out
    assert "--set terminal_valuation=settlement" in line and "exogenous=" in line

    for arm, vals in (("cal", [0.02, 0.03, 0.025]), ("dft", [-0.01, 0.0, -0.005])):
        for i, v in enumerate(vals):
            doc = {"regimes": {"replay_x": {"mean": v}, "unseen_y": {"mean": -1.0}}}
            (tmp_path / f"{arm}{i}.json").write_text(json.dumps(doc))
    g = ["gate-b", "--calibrated", str(tmp_path / "cal*.json")]
    g += ["--default", str(tmp_path / "dft*.json"), "--out", out]
    assert cli.main(g) == 0
    gb = json.load(open(os.path.join(out, cli.FILES["gate_b"])))
    assert gb["summary_calibrated"]["mean"] == pytest.approx(0.025)  # replay regimes only
    assert gb["passed"]
    assert "Gate (b): replayed real books" in open(os.path.join(out, cli.FILES["report"])).read()
