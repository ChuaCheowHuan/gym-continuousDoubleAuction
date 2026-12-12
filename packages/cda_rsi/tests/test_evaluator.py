"""The frozen evaluator: freeze, panel, scripted play, invariants, liquidation value, ratings."""

import copy
import json
import os
import shutil

import numpy as np
import pytest

from cda_rsi.evaluator import crossplay, freeze, opponents, panel as panel_mod, score as score_mod
from cda_rsi.evaluator.invariants import InvariantLog, check_step
from cda_rsi.evaluator.play import liquidation_value, make_env, play_episode


def small_panel(episodes=1, max_step=40):
    """The shipped panel cut down to run in seconds: same opponents, regimes and rules."""
    p = copy.deepcopy(panel_mod.load_panel())
    p["protocol"]["episodes_per_cell"] = episodes
    p["protocol"]["env"]["max_step"] = max_step
    return p


# --- freeze ----------------------------------------------------------------------------


def test_shipped_evaluator_matches_its_freeze():
    # A change to any evaluator file must come with a reviewed re-freeze in the same commit.
    assert freeze.differences() == {}
    assert len(freeze.verify()) == 64


def test_verify_refuses_a_changed_file(tmp_path, monkeypatch):
    work = tmp_path / "evaluator"
    shutil.copytree(freeze.HERE, work, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(freeze, "HERE", str(work))
    monkeypatch.setattr(freeze, "FROZEN_FILE", str(work / "FROZEN.sha256"))
    freeze.verify()
    with open(work / "panel.json", "a") as fh:
        fh.write("\n")
    with pytest.raises(freeze.EvaluatorChanged, match="panel.json"):
        freeze.verify()
    (work / "extra.py").write_text("x = 1\n")
    assert freeze.differences() == {"extra.py": "added", "panel.json": "changed"}
    freeze.write()
    freeze.verify()


def test_score_checks_the_freeze_first(monkeypatch):
    def boom():
        raise freeze.EvaluatorChanged("changed")

    monkeypatch.setattr(freeze, "verify", boom)
    with pytest.raises(freeze.EvaluatorChanged):
        score_mod.score({"name": "idle", "kind": "idle"}, panel=small_panel())


# --- panel -----------------------------------------------------------------------------


def test_panel_has_both_splits_and_disjoint_names():
    p = panel_mod.load_panel()
    for group in ("opponents", "regimes"):
        splits = {e["split"] for e in p[group]}
        assert splits == {"validation", "test"}, group
        names = [e["name"] for e in p[group]]
        assert len(names) == len(set(names))
    for o in p["opponents"]:
        opponents.scripted(o["kind"], o.get("params"))  # every entry builds


def test_bad_split_is_refused(tmp_path):
    p = panel_mod.load_panel()
    p["regimes"][0]["split"] = "train"
    path = tmp_path / "panel.json"
    path.write_text(json.dumps(p))
    with pytest.raises(ValueError, match="split"):
        panel_mod.load_panel(str(path))


def test_seeds_depend_on_names_not_order():
    a = panel_mod.cell_seed(1, "mm", "base", episode=0)
    assert a == panel_mod.cell_seed(1, "mm", "base", episode=0)
    assert a != panel_mod.cell_seed(1, "mm", "base", episode=1)
    assert a != panel_mod.cell_seed(1, "base", "mm", episode=0)
    assert 0 <= a < 2**31


def test_test_split_is_sealed(tmp_path, monkeypatch):
    monkeypatch.setattr(score_mod, "TEST_ACCESS_LOG", str(tmp_path / "log.jsonl"))
    with pytest.raises(score_mod.SealedSplit):
        score_mod.score({"name": "idle", "kind": "idle"}, "test", panel=small_panel())
    rec = score_mod.score(
        {"name": "idle", "kind": "idle"}, "test", unseal_test="unit test", panel=small_panel()
    )
    assert {c["opponent"] for c in rec["cells"]} == {"mm_4tick", "momentum_24", "meanrev_48"}
    (line,) = (tmp_path / "log.jsonl").read_text().splitlines()
    assert json.loads(line)["reason"] == "unit test"


# --- play ------------------------------------------------------------------------------


def _env_cfg(p):
    return panel_mod.env_for(p, p["regimes"][0])


@pytest.mark.parametrize("kind", sorted(opponents.SCRIPTED))
def test_scripted_policies_act_validly_and_repeat(kind):
    p = small_panel(max_step=60)
    params = next((o.get("params") for o in p["opponents"] if o["kind"] == kind), None)

    def run():
        seats = [opponents.scripted(kind, params) for _ in range(3)] + [opponents.Random()]
        return play_episode(_env_cfg(p), seats, seed=7)

    a, b = run(), run()
    assert a["invariants"].ok, a["invariants"].to_dict()
    assert a["steps"] == 60
    assert [s["nav_return"] for s in a["seats"]] == [s["nav_return"] for s in b["seats"]]
    space = make_env(dict(_env_cfg(p), num_of_agents=1)).action_spaces["agent_0"]
    env = make_env(dict(_env_cfg(p), num_of_agents=2))
    env.reset(seed=1)
    pol = opponents.scripted(kind, params)
    pol.reset(1)
    for _ in range(20):
        assert space.contains(pol.act(env, 0, None))
        env.step({a: opponents.action(0) for a in env.agents})


def test_scripted_rules_trade_against_noise_flow():
    # Two noise traders: one alone never trades (self-match prevention), so the price never
    # moves and the price-following rules never fire.
    p = small_panel(max_step=200)
    for kind in ("market_maker", "momentum", "mean_reversion"):
        params = next(o.get("params") for o in p["opponents"] if o["kind"] == kind)
        seats = [opponents.scripted(kind, params) for _ in range(2)] + [
            opponents.Random(),
            opponents.Random(),
        ]
        rec = play_episode(_env_cfg(p), seats, seed=3)
        assert sum(s["trades"] for s in rec["seats"][:2]) > 0, kind


def test_idle_scores_exactly_zero():
    rec = score_mod.score({"name": "idle", "kind": "idle"}, panel=small_panel())
    assert rec["status"] == "ok"
    assert rec["score"] == 0.0 and rec["marked_score"] == 0.0
    assert rec["activity"]["pass_fraction"] == 1.0
    p = small_panel()
    cells = len(panel_mod.opponent_specs(p, "validation")) * len(panel_mod.regimes(p, "validation"))
    assert len(rec["cells"]) == cells


def test_a_record_carries_each_cell_s_role_and_the_role_means():
    # Panel version 4: edge cells carry information, no-harm cells do not.
    rec = score_mod.score({"name": "random", "kind": "random"}, panel=small_panel())
    roles = {c["regime"]: c["role"] for c in rec["cells"]}
    assert roles["dial_settlement"] == "edge" and roles["base"] == "no_harm"
    for role, key in (("edge", "edge_score"), ("no_harm", "no_harm_score")):
        vals = [c["return_mean"] for c in rec["cells"] if c["role"] == role]
        assert rec[key] == pytest.approx(float(np.mean(vals)))
    assert rec["no_harm_margin"] == 1e-4


def test_score_is_reproducible_and_parallel_equals_serial():
    spec = {"name": "random", "kind": "random"}
    p = small_panel()
    a = score_mod.score(spec, panel=p)
    b = score_mod.score(spec, panel=p, workers=2)
    assert a["score"] == b["score"]
    assert [c["return_mean"] for c in a["cells"]] == [c["return_mean"] for c in b["cells"]]


def test_invariant_hits_reject_the_candidate(monkeypatch):
    def broken(env, step, log):
        log.steps_checked += 1
        if step == 3:
            log.record("nav", step, "forced")

    import cda_rsi.evaluator.play as play

    monkeypatch.setattr(play, "check_step", broken)
    p = small_panel()
    rec = score_mod.score({"name": "random", "kind": "random"}, panel=p)
    assert rec["status"] == "rejected"
    # One forced hit per episode, and one episode per cell.
    assert rec["invariants"]["hits"]["nav"] == len(list(panel_mod.iter_cells(p, "validation")))


def test_check_step_sees_a_broken_ledger():
    env = make_env({"num_of_agents": 2, "max_step": 10})
    env.reset(seed=0)
    log = InvariantLog()
    check_step(env, 1, log)
    assert log.ok
    from decimal import Decimal

    env.traders[0].acc.nav += Decimal(1)
    check_step(env, 2, log)
    assert log.hits["nav"] == 1 and not log.ok


def test_a_step_that_raises_is_recorded():
    class Bad(opponents.Policy):
        kind = "bad"

        def act(self, env, index, obs):
            return {"category": 99}

    rec = play_episode({"max_step": 10}, [Bad(), opponents.Idle()], seed=0)
    assert rec["invariants"].hits["raised"] == 1


# --- liquidation value -----------------------------------------------------------------


def _book_env():
    """Trader 1 rests bids of 10 @ 50 and 10 @ 49; trader 0 is long 30 at the mark."""
    env = make_env(
        {
            "num_of_agents": 3,
            "max_step": 10,
            "init_cash": 10**6,
            "initial_price_min": 50,
            "initial_price_max": 50,
        }
    )
    env.reset(seed=0)
    from decimal import Decimal

    for price in (50, 49):
        env.LOB.process_order(
            {
                "type": "limit",
                "side": "bid",
                "quantity": Decimal(10),
                "price": Decimal(price),
                "trade_id": 1,
            },
            False,
            False,
        )
    env.traders[0].acc.net_position = 30
    return env


def test_liquidation_walks_the_book_then_haircuts_the_rest():
    env = _book_env()
    # 10 @ 50 + 10 @ 49, then 10 left at the deepest price (49) halved.
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx(500 + 490 + 245)
    assert liquidation_value(env, 0, haircut=0.0) == pytest.approx(500 + 490 + 490)
    env.traders[0].acc.net_position = 15
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx(500 + 5 * 49)


def test_liquidation_skips_own_orders_and_short_pays():
    env = _book_env()
    env.traders[0].acc.net_position = 0
    env.traders[1].acc.net_position = 5
    # Trader 1's own bids are not liquidity for it: no bids left, so mark x (1 - haircut).
    mark = float(env.mark_price() or env.last_price)
    assert liquidation_value(env, 1, haircut=0.5) == pytest.approx(5 * mark * 0.5)
    env.traders[2].acc.net_position = -4  # no asks: pays mark x 1.5
    assert liquidation_value(env, 2, haircut=0.5) == pytest.approx(-4 * mark * 1.5)
    assert liquidation_value(env, 0, haircut=0.5) == 0.0


def test_taker_fee_lowers_a_long_and_raises_a_short_close():
    # The fee is a cost either way: a long receives less, a short pays more.
    env = _book_env()
    env.taker_fee_bps = 100
    env.traders[0].acc.net_position = 15
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx((500 + 5 * 49) * 0.99)
    env.traders[0].acc.net_position = 0
    env.traders[2].acc.net_position = -4
    mark = float(env.mark_price() or env.last_price)
    assert liquidation_value(env, 2, haircut=0.5) == pytest.approx(-4 * mark * 1.5 * 1.01)


def test_holders_on_one_side_share_the_book_pro_rata():
    """gym-CDA #392/#394: two longs of 10 facing trader 1's bids of 10 @ 50 and 10 @ 49 each
    close 5 at 50 and 5 at 49, not all 10 into the same bids."""
    env = _book_env()
    env.traders[0].acc.net_position = 10
    env.traders[2].acc.net_position = 10
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx(5 * 50 + 5 * 49)
    assert liquidation_value(env, 2, haircut=0.5) == pytest.approx(5 * 50 + 5 * 49)


def test_the_book_is_shared_by_position_size():
    env = _book_env()
    env.traders[0].acc.net_position = 30
    env.traders[2].acc.net_position = 10
    # 20 visible: 15 to the 30-lot long, 5 to the 10-lot long; the rest at 49 x 0.5.
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx(7.5 * 50 + 7.5 * 49 + 15 * 24.5)
    assert liquidation_value(env, 2, haircut=0.5) == pytest.approx(2.5 * 50 + 2.5 * 49 + 5 * 24.5)


def test_a_holder_does_not_share_its_own_orders():
    """Trader 1's bids are not liquidity for trader 1, so trader 0 takes them whole."""
    env = _book_env()
    env.traders[0].acc.net_position = 20
    env.traders[1].acc.net_position = 5
    mark = float(env.mark_price() or env.last_price)
    assert liquidation_value(env, 0, haircut=0.5) == pytest.approx(500 + 490)
    assert liquidation_value(env, 1, haircut=0.5) == pytest.approx(5 * mark * 0.5)


def test_the_score_matches_gym_cdas_shared_valuation():
    """The evaluator keeps its own float walk; it must agree with gym-CDA's `terminal_navs`
    (`liquidation_sharing: "pro_rata"`), the valuation training uses."""
    from decimal import Decimal

    from gym_continuousDoubleAuction.envs.exchg.terminal_value import terminal_navs

    env = _book_env()
    env.LOB.process_order(
        {
            "type": "limit",
            "side": "ask",
            "quantity": Decimal(6),
            "price": Decimal(52),
            "trade_id": 0,
        },
        False,
        False,
    )
    positions = (12, -9, 7)
    mark = Decimal(str(float(env.mark_price() or env.last_price)))
    for trader, q in zip(env.traders, positions):
        trader.acc.net_position = q
        trader.acc.position_val = abs(q) * mark
        trader.acc.cost_basis = abs(q) * mark
    navs = terminal_navs(env.LOB, env.traders[:3], 0.5, env.taker_fee_bps, "pro_rata")
    for i, q in enumerate(positions):
        acc = env.traders[i].acc
        marked = (
            float(acc.position_val)
            if q > 0
            else 2 * float(acc.cost_basis) - float(acc.position_val)
        )
        want = float(navs[i]) - float(acc.nav) + (marked if q > 0 else -marked)
        assert liquidation_value(env, i, haircut=0.5) == pytest.approx(want, rel=1e-12)


# --- cross-play and ratings --------------------------------------------------------------


def test_nash_average_of_rock_paper_scissors_is_uniform():
    m = np.array([[0, 1, -1], [-1, 0, 1], [1, -1, 0]], float)
    p, r = crossplay.nash_average(m)
    assert np.allclose(p, 1 / 3, atol=1e-4)
    assert np.allclose(r, 0, atol=1e-6)
    assert crossplay.cycles(m, ["r", "p", "s"]) == [["r", "p", "s"]]


def test_nash_average_ignores_copies_of_a_dominated_policy():
    # 'a' beats 'b'; adding copies of 'b' must not change a's rating relative to the Nash mix.
    m2 = np.array([[0, 1], [-1, 0]], float)
    m4 = np.array([[0, 1, 1, 1], [-1, 0, 0, 0], [-1, 0, 0, 0], [-1, 0, 0, 0]], float)
    p2, r2 = crossplay.nash_average(m2)
    p4, r4 = crossplay.nash_average(m4)
    assert np.allclose(p2, [1, 0], atol=1e-6) and np.allclose(p4, [1, 0, 0, 0], atol=1e-6)
    assert r2[0] == pytest.approx(0) and r4[0] == pytest.approx(0)
    assert np.allclose(r4[1:], -1)
    assert crossplay.cycles(m4, list("abcd")) == []


def test_crossplay_matrix_runs_on_scripted_policies():
    specs = [{"name": "idle", "kind": "idle"}, {"name": "random", "kind": "random"}]
    res = crossplay.matrix(specs, panel=small_panel())
    m = np.array(res["matrix"])
    assert m.shape == (2, 2)
    assert m[0, 1] == 0.0  # idle never trades
    assert res["invariant_hits"] == 0
    assert "idle" in crossplay.render(res)


def test_module_hash_changes_with_the_weights(tmp_path):
    root = tmp_path / "learner_group" / "learner" / "rl_module" / "policy_0"
    root.mkdir(parents=True)
    (root / "module_state.pkl").write_bytes(b"a")
    h1 = panel_mod.module_hash(str(tmp_path), "policy_0")
    (root / "module_state.pkl").write_bytes(b"b")
    assert panel_mod.module_hash(str(tmp_path), "policy_0") != h1


# --- the protocol's sizes and recent-trade block (Approvals 2 and 3, 2026-12-04) ----------


def test_the_protocol_plays_at_the_training_sizes_with_a_trade_tape():
    p = panel_mod.load_panel()
    for regime in panel_mod.regimes(p, "validation"):
        env = make_env(panel_mod.env_for(p, regime))
        assert (env.mkt_max_size, env.limit_size_multiple) == (10, 2)
        assert env.trade_history == 16


def _tape_env(trade_history):
    env = make_env(dict(small_panel()["protocol"]["env"], trade_history=trade_history))
    obs, _ = env.reset(seed=4)
    return env, obs["agent_0"]


def test_an_older_module_reads_the_observation_it_was_trained_on():
    env, obs = _tape_env(16)
    plain_env, plain = _tape_env(0)
    stack = env.n_hist * env.snapshot_dim
    obs = obs.copy()
    obs[stack : stack + env.tape_dim] = np.arange(env.tape_dim)  # stand-in prints
    assert np.array_equal(opponents.fit_observation(env, obs, len(plain)), plain)
    fewer = opponents.fit_observation(env, obs, len(plain) + 8 * 3)
    assert np.array_equal(fewer[stack : stack + 24], np.arange(24))  # the newest 8 prints
    assert np.array_equal(fewer[stack + 24 :], plain[stack:])
    assert opponents.fit_observation(env, obs, len(obs)) is obs
    with pytest.raises(ValueError, match="cannot play"):
        opponents.fit_observation(env, obs, len(plain) + 1)
    with pytest.raises(ValueError, match="cannot play"):
        opponents.fit_observation(env, obs, len(obs) + 3)


def test_a_module_seat_is_fed_its_own_width(monkeypatch):
    import types

    import gymnasium as gym
    from gym_continuousDoubleAuction.train import evaluate

    env, obs = _tape_env(16)
    width = len(obs) - env.tape_dim
    module = types.SimpleNamespace(
        observation_space=gym.spaces.Box(-1, 1, shape=(width,)), is_stateful=lambda: False
    )
    seen = []
    monkeypatch.setattr(evaluate, "act", lambda m, o, *a, **k: seen.append(o) or {})
    opponents.Module(module).act(env, 0, obs)
    assert len(seen[0]) == width


@pytest.mark.skipif(
    not os.environ.get("CDA_RSI_CHECKPOINT"),
    reason="set CDA_RSI_CHECKPOINT to an iter_<n> directory",
)
def test_a_trained_module_scores():  # pragma: no cover - needs a training run
    spec = {
        "name": "c",
        "kind": "module",
        "checkpoint": os.environ["CDA_RSI_CHECKPOINT"],
        "module_id": "policy_0",
    }
    rec = score_mod.score(spec, panel=small_panel())
    assert rec["status"] == "ok" and rec["score"] is not None


# --- panel version 5 (2026-12-06) ----------------------------------------------------------


def test_v6_edge_markets_are_the_dial_markets_with_and_without_the_size_tell():
    # Version 5's four dial markets as they were (the informed trader sends 20 lots), and each
    # again with sizes drawn 1 to 10 like a noise trader (the 2026-12-11 stress test).
    p = panel_mod.load_panel()
    assert p["version"] == 6
    edge = [r for r in panel_mod.regimes(p, "validation") if r["role"] == "edge"]
    assert [r["name"] for r in edge][0] == "dial_settlement"
    tell = {r["name"]: r for r in edge if not r["name"].endswith("_u")}
    drawn = {r["name"][:-2]: r for r in edge if r["name"].endswith("_u")}
    assert len(tell) == 4 and set(drawn) == set(tell)
    for name, r in tell.items():
        exo = r["env"]["exogenous"]
        assert exo["enabled"] and r["env"]["terminal_valuation"] == "settlement"
        assert exo["fundamental"] == {"volatility_ticks": 2.0, "jump_ticks": 16.0}
        assert exo["informed_traders"] == {"lag_steps": 4}
        twin = json.loads(json.dumps(drawn[name]["env"]))
        assert twin["exogenous"]["informed_traders"] == {
            "lag_steps": 4,
            "size_mode": "uniform",
            "max_size": 10,
        }
        twin["exogenous"]["informed_traders"] = {"lag_steps": 4}
        assert twin == r["env"]


def test_v6_test_split_is_fresh_and_every_test_regime_has_a_role():
    # Huan approved panel version 6 (2026-12-12): a sealed test no arm has seen, with a size
    # scale (1 to 15 for informed and noise traders) validation never uses.
    p = panel_mod.load_panel()
    val, test = panel_mod.regimes(p, "validation"), panel_mod.regimes(p, "test")
    assert {r["name"] for r in val}.isdisjoint(r["name"] for r in test)  # new cell seeds
    v5 = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "panel_v5.json")))
    spent = {r["name"] for r in v5["regimes"] if r["split"] == "test"}
    assert spent.isdisjoint(r["name"] for r in test)
    val_opps = {o["name"] for o in panel_mod.opponent_specs(p, "validation")}
    test_opps = {o["name"] for o in panel_mod.opponent_specs(p, "test")}
    assert test_opps and val_opps.isdisjoint(test_opps)
    # The opponents of the spent version 4 and version 5 test splits are gone.
    used = {"mm_wide", "momentum_slow", "meanrev_slow", "mm_mid", "momentum_mid", "meanrev_mid"}
    assert test_opps.isdisjoint(used)
    roles = {r["name"]: r.get("role") for r in test}
    assert set(roles.values()) == {"edge", "no_harm"}
    for r in test:
        exo = r["env"].get("exogenous") or {}
        if r["role"] == "edge":
            assert exo["informed_traders"]["size_mode"] == "uniform"
            assert exo["informed_traders"]["max_size"] == exo["noise_traders"]["max_size"] == 15
        else:
            pro_rata = r["env"].get("matching_rule") == "pro_rata"
            noise_only = exo.get("enabled") and exo["informed_traders"]["count"] == 0
            assert pro_rata or noise_only, r["name"]
    assert all(r["env"].get("matching_rule", "fifo") != "pro_rata" for r in val)


def test_a_test_split_record_carries_the_test_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(score_mod, "TEST_ACCESS_LOG", str(tmp_path / "access.jsonl"))
    p = small_panel(max_step=20)
    rec = score_mod.score(
        {"name": "idle", "kind": "idle"},
        "test",
        unseal_test="unit test",
        panel=p,
        check_freeze=False,
    )
    roles = {c["regime"]: c["role"] for c in rec["cells"]}
    assert roles["dial_lag6_vol25"] == "edge" and roles["pro_rata_taker_8bps"] == "no_harm"
    assert rec["edge_score"] == 0.0 and rec["no_harm_score"] == 0.0
