"""Phase 5c (plan §7.1.5): the risk and execution overlay, the staged evaluator change, the
objective, the search, V0 replay with overlays, the gate, and the live hooks."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

import numpy as np
import pytest

from cda_rsi import phase5c
from cda_rsi.evaluator import freeze
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator.opponents import (
    BUY_CANCEL,
    BUY_LIMIT,
    BUY_MARKET,
    JOIN,
    PASS,
    SELL_LIMIT,
    SELL_MARKET,
    Random,
    action,
    scripted,
)
from cda_rsi.evaluator.play import play_episode
from cda_rsi.execution import gate as gate_mod
from cda_rsi.execution import objective, scoring, search
from cda_rsi.execution import overlay as ov
from cda_rsi.execution import replay as replay_mod

ENV = {"init_cash": 1_000_000, "max_step": 40, "tick_size": 1, "n_hist": 4, "book_mode": "grid"}
SMALL = {
    "protocol": {"episodes_per_cell": 1, "env": {"max_step": 30}},
    "opponents": ["random"],
    "regimes": ["base"],
}


def view(**kw):
    base = dict(
        position=0.0,
        resting_bid=0.0,
        resting_ask=0.0,
        nav=1_000_000.0,
        capital=1_000_000.0,
        price=50.0,
        tick=1.0,
        min_size=1,
        market_mul=49.5,
        limit_mul=499.5,
        size_low=0.0,
        size_high=1.0,
        k_rows=10,
        offset_n=3,
    )
    base.update(kw)
    return ov.View(**base)


def qty(act, v, typ):
    mul = v.market_mul if typ == "market" else v.limit_mul
    return int(np.rint(float(np.asarray(act["size"]).reshape(-1)[0]) * mul)) + v.min_size


# --------------------------------------------------------------------------- φ


def test_validate_defaults_and_refusals():
    assert ov.validate(None) == ov.DEFAULT
    assert ov.DEFAULT["max_loss"] == 0.02 and ov.DEFAULT["max_position"] == 0
    with pytest.raises(ov.InvalidPhi):
        ov.validate({"nope": 1})
    with pytest.raises(ov.InvalidPhi):
        ov.validate({"size_mult": 5.0})
    with pytest.raises(ov.InvalidPhi):
        ov.validate({"min_rest": 2.5})
    with pytest.raises(ov.InvalidPhi):
        ov.validate({"offset_mode": "sideways"})
    with pytest.raises(ov.InvalidPhi):
        ov.validate({"max_loss": True})
    assert ov.validate({"min_rest": 3.0})["min_rest"] == 3


def test_encode_decode_round_trip_and_bounds():
    keys = list(ov.SPACE)
    assert ov.decode(ov.encode(ov.DEFAULT, keys), keys) == ov.DEFAULT
    rng = np.random.default_rng(0)
    for _ in range(50):
        phi = ov.decode(rng.uniform(-0.5, 1.5, len(keys)), keys)
        assert ov.validate(phi) == phi


# --------------------------------------------------------------------------- the overlay


def test_neutral_is_identity_in_an_episode():
    def seats(wrap):
        out = [Random() for _ in range(4)]
        if wrap:
            out[0] = ov.Overlaid(out[0], ov.NEUTRAL)
        return out

    a = play_episode(ENV, seats(False), seed=3)
    b = play_episode(ENV, seats(True), seed=3)
    assert [s["nav_return"] for s in a["seats"]] == [s["nav_return"] for s in b["seats"]]
    assert [s["trades"] for s in a["seats"]] == [s["trades"] for s in b["seats"]]


def test_never_enlarges_or_flips_and_only_aggressive_where_phi_says():
    rng = np.random.default_rng(1)
    keys = [k for k in ov.SPACE if k not in ("offset_mode", "market_to_limit", "inv_skew")]
    for _ in range(300):
        phi = ov.decode(rng.uniform(0, 1, len(keys)), keys)
        o = ov.Overlay(phi)
        for _ in range(5):
            cat = int(rng.integers(0, 9))
            a = action(cat, int(rng.integers(0, 10)), int(rng.integers(0, 3)), float(rng.random()))
            v = view(
                position=float(rng.integers(-800, 800)),
                resting_bid=float(rng.integers(0, 200)),
                nav=1_000_000.0 * (1 - 0.1 * rng.random()),
                price=float(rng.integers(10, 100)),
            )
            out = o.apply(a, v)
            oc = int(out["category"])
            if oc == PASS:
                continue
            if cat == PASS:  # a slice of an earlier order
                continue
            assert (oc - 1) // 4 == (cat - 1) // 4  # same side
            assert oc == cat
            if cat in (4, 8):
                continue
            typ = "market" if cat in (1, 5) else "limit"
            assert qty(out, v, typ) <= qty(a, v, typ)
            if typ == "limit":
                assert int(out["price"]) >= int(a["price"])  # never more aggressive
                assert int(out["price_offset"]) == int(a["price_offset"])


def test_max_position_counts_resting_orders_and_loss_stop():
    o = ov.Overlay({"max_position": 100, "max_loss": 0.05})
    out = o.apply(action(BUY_LIMIT, 0, JOIN, 1.0), view(position=60, resting_bid=30))
    assert int(out["category"]) == BUY_LIMIT and qty(out, view(), "limit") == 10
    assert (
        int(o.apply(action(BUY_LIMIT, 0, JOIN, 1.0), view(position=70, resting_bid=30))["category"])
        == PASS
    )
    # A reducing order may flip up to the cap, not beyond it.
    out = o.apply(action(SELL_MARKET, size=1.0), view(position=20))
    assert qty(out, view(), "market") == 51  # the market size cap
    o = ov.Overlay({"max_position": 100, "max_loss": 0.05})
    stopped = view(position=20, nav=940_000.0)
    assert int(o.apply(action(BUY_MARKET, size=1.0), stopped)["category"]) == PASS
    out = o.apply(action(SELL_MARKET, size=1.0), stopped)
    assert qty(out, stopped, "market") == 20  # closes, never flips, under the stop
    assert int(o.apply(action(BUY_CANCEL), stopped)["category"]) == BUY_CANCEL
    assert o.counts["loss_stop_steps"] == 3


def test_max_position_holds_in_an_episode():
    phi = dict(ov.NEUTRAL, max_position=40)
    seats = [ov.Overlaid(scripted("momentum", {"size": 1.0, "max_inventory": 10**6}), phi)]
    seats += [Random() for _ in range(3)]
    from cda_rsi.stress.episode import play_logged

    rec = play_logged(dict(ENV, max_step=120), seats, seed=5)
    assert rec["seats"][0]["max_abs_position"] <= 40


def test_slicing_sends_the_rest_on_passes():
    o = ov.Overlay(dict(ov.NEUTRAL, slice_max=100))
    v = view()
    first = o.apply(action(BUY_LIMIT, 2, JOIN, 299 / 499.5), v)
    assert qty(first, v, "limit") == 100 and o.queue["left"] == 200
    sizes = []
    for _ in range(3):
        out = o.apply(action(PASS), v)
        sizes.append(None if int(out["category"]) == PASS else qty(out, v, "limit"))
    assert sizes == [100, 100, None]
    assert o.counts["sliced"] == 1 and o.counts["slices_sent"] == 2
    # A new decision drops what is left.
    o.apply(action(BUY_LIMIT, 2, JOIN, 299 / 499.5), v)
    o.apply(action(SELL_LIMIT, 0, JOIN, 0.0), v)
    assert o.queue is None


def test_rest_requote_and_placement():
    o = ov.Overlay(dict(ov.NEUTRAL, min_rest=3, requote_every=2, passive_ticks=2))
    v = view()
    out = o.apply(action(BUY_LIMIT, 1, JOIN, 0.0), v)
    assert int(out["price"]) == 3
    assert int(o.apply(action(BUY_CANCEL), v)["category"]) == PASS  # rested 1 step
    assert int(o.apply(action(BUY_LIMIT, 1, JOIN, 0.0), v)["category"]) == BUY_LIMIT  # 2 later
    o = ov.Overlay(dict(ov.NEUTRAL, market_to_limit=True, offset_mode="passive"))
    out = o.apply(action(BUY_MARKET, size=0.5), v)
    assert int(out["category"]) == BUY_LIMIT and int(out["price_offset"]) == 0


def test_inventory_skew_and_shrink():
    o = ov.Overlay(dict(ov.NEUTRAL, inv_soft=100, inv_skew=1.0, max_position=300))
    v = view(position=200)
    add = o.apply(action(BUY_LIMIT, 1, JOIN, 199 / 499.5), v)
    red = o.apply(action(SELL_LIMIT, 3, JOIN, 199 / 499.5), v)
    assert int(add["price"]) == 3 and int(red["price"]) == 1
    assert qty(add, v, "limit") == 100  # half way from soft to max: half size, inside the room
    assert qty(red, v, "limit") == 200


def test_volatility_cap_and_drawdown_throttle():
    o = ov.Overlay(dict(ov.NEUTRAL, vol_window=4, vol_budget=20.0))
    for p in (50, 54, 50, 54):
        o.apply(action(PASS), view(price=p))
    out = o.apply(action(BUY_MARKET, size=1.0), view(price=50))
    assert qty(out, view(), "market") == 5  # sigma 4 ticks -> 20 / 4
    o = ov.Overlay(dict(ov.NEUTRAL, dd_start=0.01, dd_cut=0.02))
    o.apply(action(PASS), view(nav=1_000_000))
    out = o.apply(action(BUY_MARKET, size=1.0), view(nav=980_000))  # 2% down: half size
    assert qty(out, view(), "market") == 25
    assert int(o.apply(action(BUY_MARKET, size=1.0), view(nav=960_000))["category"]) == PASS


def test_risk_limits_and_tighter():
    from cda_rsi.live.adapter import InstrumentMap

    inst = InstrumentMap(real_tick=0.01, size_per_contract=0.001)
    lim = ov.risk_limits({"max_position": 50, "max_notional": 2.0, "max_loss": 0.01}, inst, 1e4)
    assert lim == {"max_position": 0.05, "max_notional": 2e4, "max_daily_loss": 0.01}
    assert ov.risk_limits(dict(ov.NEUTRAL), inst, 1e4) == {}
    t = ov.tighter({"max_position": 0.01, "max_daily_loss": 0.02, "max_notional": None}, lim)
    assert t == {"max_position": 0.01, "max_daily_loss": 0.01, "max_notional": 2e4}


# --------------------------------------------------------------------------- the evaluator change


#: `build_policy` as it was before the overlay seat (cda_rsi PR #20), to test the patch on.
UNPATCHED = """import hashlib
import os
from typing import Any, Dict

from cda_rsi.evaluator import opponents

_MODULE_CACHE: Dict[tuple, Any] = {}


def build_policy(spec: Dict[str, Any], deterministic: bool) -> opponents.Policy:
    if spec["kind"] != "module":
        return opponents.scripted(spec["kind"], spec.get("params"))
    key = (os.path.abspath(spec["checkpoint"]), spec["module_id"])
    policy = opponents.Module(_MODULE_CACHE[key], deterministic=deterministic)
    return policy


def run_tasks():
    pass
"""


def test_patch_touches_build_policy_only_and_pins_the_overlay():
    new = scoring.patched_panel_source(UNPATCHED)
    assert f'OVERLAY_SHA256 = "{scoring.overlay_sha256()}"' in new
    compile(new, "panel.py", "exec")
    with pytest.raises(scoring.AlreadyPinned):
        scoring.patched_panel_source(new)
    head = UNPATCHED.split("\ndef build_policy(")[0]
    tail = UNPATCHED.split("\ndef build_policy(")[1].split("\n\n\n", 1)[1]
    assert new.startswith(head) and new.endswith(tail)
    # The live panel.py is this patch applied (its build_policy is the patched one).
    live = open(os.path.join(scoring.EVALUATOR_DIR, "panel.py")).read()
    assert scoring._NEW_BUILD.format(sha=scoring.overlay_sha256()) in live
    # Formatted as ruff formats it, so `ruff format` does not move the evaluator's hashes.
    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--stdin-filename", "panel.py", "-"],
        input=live,
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_live_evaluator_seats_the_pinned_overlay(monkeypatch):
    assert scoring.live_pin() == scoring.overlay_sha256() and scoring.live_supports_overlay()
    scoring.LiveScorer()
    plain = panel_mod.build_policy({"name": "r", "kind": "random"}, False)
    assert isinstance(plain, Random)
    seat = panel_mod.build_policy({"name": "r", "kind": "random", "overlay": {}}, False)
    assert isinstance(seat, ov.Overlaid) and seat.overlay.phi == ov.DEFAULT
    with pytest.raises(ov.InvalidPhi):
        panel_mod.build_policy({"kind": "random", "overlay": {"size_mult": 9}}, False)
    monkeypatch.setattr(panel_mod, "OVERLAY_SHA256", "0" * 64)
    with pytest.raises(scoring.EvaluatorNotPatched):
        scoring.LiveScorer()
    with pytest.raises(ValueError, match="does not match the overlay hash"):
        panel_mod.build_policy({"kind": "random", "overlay": {}}, False)


def test_export_drafts_a_re_pin_and_leaves_the_evaluator(tmp_path, monkeypatch, capsys):
    before = freeze.verify()
    assert phase5c_main(["evaluator-patch", "--out", str(tmp_path / "none")]) == 0
    assert "nothing to change" in capsys.readouterr().out
    assert not os.path.exists(tmp_path / "none" / "evaluator.diff")
    # After a change to overlay.py the export is a one-line re-pin.
    monkeypatch.setattr(scoring, "overlay_sha256", lambda path=None: "a" * 64)
    assert phase5c_main(["evaluator-patch", "--out", str(tmp_path / "p")]) == 0
    diff = open(tmp_path / "p" / "evaluator.diff").read()
    assert diff.count("+++ ") == 1 and f'+OVERLAY_SHA256 = "{"a" * 64}"' in diff
    assert sum(1 for x in diff.splitlines() if x.startswith(("+O", "-O"))) == 2
    assert "git apply" in open(tmp_path / "p" / "review.md").read()
    assert freeze.verify() == before
    root = os.path.dirname(scoring.PACKAGE_DIR)
    if os.path.isdir(os.path.join(root, ".git")):
        chk = subprocess.run(
            ["git", "apply", "--check", str(tmp_path / "p" / "evaluator.diff")],
            cwd=root,
            capture_output=True,
            text=True,
        )
        assert chk.returncode == 0, chk.stderr


def phase5c_main(argv):
    return phase5c.main(argv)


def test_staged_scorer_seats_the_overlay_and_leaves_other_scores(tmp_path):
    sc = scoring.StagedScorer(str(tmp_path))
    alpha = {"name": "momentum_fast", "kind": "momentum", "params": {"size": 1.0}}
    reqs = [
        {"candidate": dict(alpha), "panel": SMALL},
        {"candidate": dict(alpha, overlay=dict(ov.NEUTRAL)), "panel": SMALL},
        {"candidate": dict(alpha, overlay={"size_mult": 0.1}), "panel": SMALL},
        {"candidate": {"name": "idle", "kind": "idle"}, "panel": SMALL},
    ]
    bare, neutral, small, idle = sc.score(reqs)
    assert all(r["provisional"] for r in (bare, neutral, small, idle))
    assert neutral["score"] == bare["score"]
    assert small["candidate"]["overlay"]["size_mult"] == 0.1
    live = scoring.score_here({"candidate": dict(alpha), "panel": SMALL})
    assert live["score"] == bare["score"]
    assert idle["score"] == 0.0
    # The staged evaluator refuses an overlay whose file differs from the pin.
    staged_overlay = os.path.join(sc.staging, "cda_rsi", "execution", "overlay.py")
    with open(staged_overlay, "a") as fh:
        fh.write("\n# changed\n")
    with pytest.raises(RuntimeError, match="does not match the overlay hash"):
        sc.score([reqs[2]])


def test_score_here_refuses_the_test_split():
    with pytest.raises(PermissionError):
        scoring.score_here({"candidate": {"name": "idle", "kind": "idle"}, "split": "test"})
    with pytest.raises(ValueError):
        scoring.panel_for({"opponents": ["mm_wide"]})  # a test-split opponent


# --------------------------------------------------------------------------- the objective


def test_cvar_on_known_values():
    assert objective.cvar([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9) == 10
    assert objective.cvar([1, 2, 3, 4], 0.5) == 3.5
    assert objective.cvar([], 0.9) is None


def _row(ret, dd=0.0, pos=0, flags=(), ok=True):
    return {
        "labels": {"opponent": "o", "regime": "r", "episode": 0},
        "nav_return": ret,
        "max_drawdown": dd,
        "max_abs_position": pos,
        "conduct_flags": list(flags),
        "invariants_ok": ok,
        "overlay": {"actions": 2},
    }


def test_combine_objective_and_constraints():
    cfg = objective.settings({"cvar_level": 0.5})
    rec = {"status": "ok", "score": 0.01, "cells": [{}], "episodes": 2}
    res = objective.combine(rec, [_row(0.03, 0.02), _row(-0.01, 0.04)], ov.NEUTRAL, cfg)
    assert res["feasible"] and res["cvar"] == pytest.approx(0.01)
    assert res["objective"] == pytest.approx(0.01 - 0.5 * 0.01 - 0.5 * 0.03)
    assert res["overlay_counts"] == {"actions": 4}
    bad = [
        ({"status": "rejected", "score": 0.0}, [_row(0.0)], ov.NEUTRAL, "evaluator rejected"),
        (rec, [_row(0.0, flags=["spoofing"])], ov.NEUTRAL, "conduct"),
        (rec, [_row(0.0, pos=11)], dict(ov.NEUTRAL, max_position=10), "beyond max_position"),
        (rec, [_row(0.0, ok=False)], ov.NEUTRAL, "invariant"),
    ]
    for r, rows, phi, why in bad:
        out = objective.combine(r, rows, phi, cfg)
        assert out["objective"] is None and why in " ".join(out["infeasible_because"])


class _FakeScorer:
    provisional = False

    def score(self, requests):
        return [scoring.score_here(r) for r in requests]


def test_evaluate_risk_pass_agrees_with_the_evaluator():
    alpha = {"name": "momentum_fast", "kind": "momentum", "params": {"size": 1.0}}
    res = objective.evaluate(alpha, None, _FakeScorer(), SMALL)
    assert res["feasible"] and res["risk_agrees_with_evaluator"] is True
    assert len(res["episode_returns"]) == 1


# --------------------------------------------------------------------------- the search


def _toy(calls):
    def f(phi):
        calls.append(phi)
        if phi is None:
            return {"objective": -1.0, "feasible": True, "score": -1.0, "infeasible_because": []}
        if phi["max_notional"] > 9.0:
            return {"objective": None, "feasible": False, "score": 0.0, "infeasible_because": ["x"]}
        obj = -((phi["size_mult"] - 0.5) ** 2) - (phi["passive_ticks"] - 2) ** 2 / 25
        return {"objective": obj, "feasible": True, "score": obj, "infeasible_because": []}

    return f


@pytest.mark.parametrize("method", ["random", "cma"])
def test_search_improves_on_the_default_and_resumes(tmp_path, method):
    if method == "cma":
        pytest.importorskip("cma")
    calls = []
    cfg = {"budget": 24, "popsize": 6, "method": method, "seed": 1}
    keys = ["size_mult", "passive_ticks", "max_notional"]
    s = search.run(str(tmp_path), _toy(calls), keys, None, cfg)
    assert s["evaluations"] == 26 and len(calls) == 26
    assert s["best"]["result"]["objective"] > s["default"]["objective"]
    again = []
    s2 = search.run(str(tmp_path), _toy(again), keys, None, cfg)
    assert again == [] and s2["best"]["phi"] == s["best"]["phi"]
    more = []
    s3 = search.run(str(tmp_path), _toy(more), keys, None, dict(cfg, budget=30))
    assert len(more) == 6 and s3["searched"] == 30
    with pytest.raises(ValueError):
        search.run(str(tmp_path), _toy([]), ["size_mult"], None, dict(cfg, budget=30))


def test_search_skips_infeasible_points():
    rows = [
        {"kind": "search", "n": 0, "result": {"feasible": False, "objective": None}, "phi": {}},
        {
            "kind": "search",
            "n": 1,
            "result": {"feasible": True, "objective": -2.0},
            "phi": {"a": 1},
        },
        {"kind": "default", "n": 2, "result": {"feasible": True, "objective": 9.0}, "phi": {}},
    ]
    assert search.best(rows)["n"] == 1


# --------------------------------------------------------------------------- V0 replay


def _replay_spec():
    return {
        "feed": "binance:TEST",
        "start_utc": "2026-01-01T00:00:00Z",
        "hours": 1,
        "instrument": {
            "map": {"real_tick": 0.5, "size_per_contract": 0.01},
            "baseline_qty": 0.02,
            "max_position": 0.1,
        },
        "capital": 10_000.0,
        "decide_ms": 1000.0,
        "fill": {"latency_ms": 50.0, "taker_fee": 0.001, "maker_fee": 0.0},
    }


def test_replay_with_overlays_and_registered_windows(tmp_path):
    from test_live import write_recording

    from cda_rsi.live import registry

    write_recording(str(tmp_path / "rec"), seconds=90)

    def factory():
        def buyer(obs):
            return action(BUY_MARKET, size=1.0)

        return buyer

    spec = _replay_spec()
    res = replay_mod.run(
        spec,
        str(tmp_path / "rec"),
        factory,
        {"bare": None, "capped": dict(ov.NEUTRAL, max_position=5)},
        registry_dir=str(tmp_path / "reg"),
    )
    o = res["overlays"]
    assert set(o["bare"]) >= {"conservative", "optimistic", "objective"}
    bare_pos = o["bare"]["conservative"]["final_position"]
    capped_pos = o["capped"]["conservative"]["final_position"]
    assert 0 < capped_pos <= 0.05 + 1e-9 < bare_pos
    assert gate_mod._cons(o["capped"]) is not None
    reg = str(tmp_path / "reg")
    registry.register(
        dict(
            spec,
            window="w1",
            stage="V0",
            candidates=[],
            thresholds={"min_margin_over_baselines": 0.0},
        ),
        reg,
        lambda ck, m: "h",
    )
    with pytest.raises(PermissionError, match="registered window"):
        replay_mod.run(spec, str(tmp_path / "rec"), factory, {"bare": None}, registry_dir=reg)
    later = dict(spec, start_utc="2026-01-02T00:00:00Z")
    replay_mod.check_unregistered(later, reg)


# --------------------------------------------------------------------------- the gate


def _sim(seed, d, t, prov=False):
    return {
        "seed": seed,
        "alpha": {"score": 0.0},
        "default": {"objective": d, "score": d, "provisional": prov},
        "tuned": {"objective": t, "score": t, "provisional": prov},
    }


def _slice(d, t, r=None, opt_only=False):
    out = {
        "default": {"conservative": {"margin": d}},
        "tuned": {"conservative": {"margin": t}, "profitable_only_optimistic": opt_only},
    }
    if r is not None:
        out["replay_tuned"] = {"conservative": {"margin": r}}
    return out


def test_gate_decisions():
    good = [_sim(k, 0.0 + 0.001 * k, 0.05 + 0.001 * k) for k in range(6)]
    v0 = [_slice(0.0, 0.01, 0.011), _slice(0.001, 0.012, 0.012), _slice(0.0, 0.011, 0.01)]
    dec = gate_mod.decide(good, v0)
    assert dec["passed"], dec["reasons"]
    assert "PASSED" in gate_mod.render(dec, ov.DEFAULT)
    noisy = [_sim(k, (-1) ** k * 0.05, (-1) ** (k + 1) * 0.05) for k in range(6)]
    assert not gate_mod.decide(noisy, v0)["passed"]
    assert not gate_mod.decide(good, [_slice(0.0, 0.01, opt_only=True)])["passed"]
    worse = [_slice(0.0, 0.002, 0.01), _slice(0.0, 0.002, 0.01)]
    d = gate_mod.decide(good, worse)
    assert any(r.startswith("transfer") for r in d["reasons"])
    prov = [_sim(k, 0.0, 0.05 + 0.001 * k, prov=True) for k in range(6)]
    assert not gate_mod.decide(prov, v0)["passed"]
    assert gate_mod.decide(prov, v0, allow_provisional=True)["passed"]
    assert "v0: not run" in gate_mod.decide(good, [])["reasons"]
    infeasible = good[:-1] + [_sim(9, 0.0, None)]
    assert not gate_mod.decide(infeasible, v0)["passed"]


# --------------------------------------------------------------------------- the live hooks


def test_promotion_matches_the_overlay():
    from cda_rsi.system import promotion

    win = {
        "doc": {"candidates": [{"name": "a", "sha256": "h", "overlay": {"size_mult": 0.5}}]},
        "report": {"judgement": {"candidates": {"a": {"passed": True}}}},
    }
    assert promotion._entry(win, "h") is None
    assert promotion._entry(win, "h", {"size_mult": 0.5})["name"] == "a"


def test_service_risk_limits_take_the_tighter_of_config_and_phi(tmp_path):
    from cda_rsi import phase7
    from cda_rsi.live.strategies import AgentStrategy

    cfg = {
        "state_dir": str(tmp_path / "p7"),
        "capital": 10_000,
        "instrument": {"map": {"real_tick": 0.5, "size_per_contract": 0.01}},
        "risk": {"max_position": 1.0, "max_daily_loss": 0.02},
    }
    strat = AgentStrategy("a", None, lambda obs: action(PASS), overlay={"max_position": 10})
    svc = phase7.make_service(cfg, strat, broker=None, sinks=[])
    assert svc.risk.limits["max_position"] == pytest.approx(0.1)
    assert svc.risk.limits["max_daily_loss"] == 0.02


def test_command_line_space_and_export(tmp_path, capsys):
    assert phase5c.main(["space"]) == 0
    assert "max_position" in capsys.readouterr().out
    calls = []
    search.run(
        str(tmp_path / "r"), _toy(calls), ["size_mult"], None, {"budget": 3, "method": "random"}
    )
    out = str(tmp_path / "phi.json")
    assert phase5c.main(["export-phi", "--run", str(tmp_path / "r"), "--out", out]) == 0
    assert ov.validate(json.load(open(out)))


def test_overlay_file_hash_helper():
    with open(scoring.OVERLAY_FILE, "rb") as fh:
        assert scoring.overlay_sha256() == hashlib.sha256(fh.read()).hexdigest()
    assert panel_mod.build_policy({"kind": "idle"}, False).kind == "idle"
