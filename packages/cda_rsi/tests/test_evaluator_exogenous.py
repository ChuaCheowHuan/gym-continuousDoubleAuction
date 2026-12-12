"""The evaluator in gym-CDA's exogenous market: background traders, settlement, replay."""

import copy
import os
import shutil

import pytest

from cda_rsi.evaluator import opponents, panel as panel_mod, score as score_mod
from cda_rsi.evaluator.play import final_nav, make_env, play_episode

EXO = {"exogenous": {"enabled": True}, "terminal_valuation": "settlement"}


def _base(max_step=60):
    p = panel_mod.load_panel()
    return dict(p["protocol"]["env"], max_step=max_step)


def _random_seats(n=4):
    return [opponents.Random() for _ in range(n)]


def test_background_traders_keep_the_ledger():
    # Background traders start with their own cash (1e7, 1e8), not init_cash: conservation
    # must sum each trader's own starting cash.
    rec = play_episode(dict(_base(), **EXO), _random_seats(), seed=5)
    assert rec["invariants"].ok, rec["invariants"].to_dict()
    assert rec["steps"] == 60


def test_settlement_values_the_position_at_the_fundamental():
    from gym_continuousDoubleAuction.envs.exchg import terminal_value

    cfg = dict(_base(), **EXO, num_of_agents=2)
    env = make_env(cfg)
    env.reset(seed=11)
    seats = _random_seats(2)
    for i, s in enumerate(seats):
        s.reset(i)
    for _ in range(30):
        env.step({a: seats[env.possible_agents.index(a)].act(env, 0, None) for a in env.agents})
    held = [i for i in range(2) if env.traders[i].acc.net_position != 0]
    assert held, "no position to value"
    for i in held:
        want = float(terminal_value.settlement_nav(env.traders[i], env.exogenous.value))
        assert final_nav(env, i, 0.5) == pytest.approx(want, rel=0, abs=1e-6)


def test_settlement_score_differs_from_the_mark():
    rec = play_episode(dict(_base(), **EXO), _random_seats(), seed=5)
    seat = next(s for s in rec["seats"] if s["final_position"] != 0)
    assert seat["nav_return"] != seat["marked_return"]


def test_shipped_panel_has_exogenous_regimes_in_both_splits():
    p = panel_mod.load_panel()
    for split in panel_mod.SPLITS:
        exo = [r for r in panel_mod.regimes(p, split) if r["env"].get("exogenous")]
        assert exo, split
        for r in exo:
            # A market with an informed trader pays at the fundamental; panel version 6's
            # noise markets (no informed trader, nothing to find) value at the book.
            informed = (r["env"]["exogenous"].get("informed_traders") or {}).get("count", 1)
            if informed:
                assert r["env"]["terminal_valuation"] == "settlement", r["name"]
            else:
                assert r["role"] == "no_harm", r["name"]


def test_replay_regime_reads_the_bundled_book_and_checks_its_hash():
    p = panel_mod.load_panel()
    reg = next(r for r in p["regimes"] if r.get("replay_sha256"))
    env = panel_mod.env_for(p, reg)
    path = env["exogenous"]["replay"]["path"]
    assert os.path.isabs(path) and os.path.exists(path)
    rec = play_episode(env, _random_seats(), seed=2)
    assert rec["invariants"].ok, rec["invariants"].to_dict()
    assert rec["steps"] == env["max_step"]


def test_a_changed_replay_file_is_refused(tmp_path):
    p = copy.deepcopy(panel_mod.load_panel())
    reg = next(r for r in p["regimes"] if r.get("replay_sha256"))
    src = panel_mod.env_for(p, reg)["exogenous"]["replay"]["path"]
    copy_path = tmp_path / "book.csv"
    shutil.copy(src, copy_path)
    with open(copy_path, "a") as fh:
        fh.write("\n")
    reg["env"]["exogenous"]["replay"]["path"] = str(copy_path)
    with pytest.raises(ValueError, match="replay"):
        panel_mod.env_for(p, reg)


def test_idle_scores_zero_in_every_validation_cell():
    p = copy.deepcopy(panel_mod.load_panel())
    p["protocol"]["episodes_per_cell"] = 1
    p["protocol"]["env"]["max_step"] = 30
    rec = score_mod.score({"name": "idle", "kind": "idle"}, panel=p)
    assert rec["status"] == "ok", rec["invariants"]
    assert rec["score"] == 0.0
    n_opp = len(panel_mod.opponent_specs(p, "validation"))
    assert len(rec["cells"]) == n_opp * len(panel_mod.regimes(p, "validation"))
