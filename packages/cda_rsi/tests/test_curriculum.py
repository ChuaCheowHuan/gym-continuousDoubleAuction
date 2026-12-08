"""Phase 2's curriculum: the regime space, the state file, the env wrapper, the meta-game and
the learnability score. No training: the loop end to end is `test_phase2.py`'s slow test."""

from __future__ import annotations

import os
import time

import numpy as np
import pytest

from cda_rsi.curriculum import extension, learnability, meta
from cda_rsi.curriculum import regimes as R
from cda_rsi.curriculum import state as S
from cda_rsi.evaluator import opponents

SMALL_ENV = {
    "num_of_agents": 4,
    "max_step": 32,
    "episode_length_mode": "fixed",
    "init_cash": 1000000,
    "tick_size": 1,
    "initial_price_min": 50,
    "initial_price_max": 100,
    "exogenous": {"enabled": True},
    "terminal_valuation": "settlement",
    "is_render": False,
}


def make_env(config=None):
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )

    return continuousDoubleAuctionEnv(dict(config or SMALL_ENV))


# --------------------------------------------------------------------------- regimes


def test_base_regime_is_gym_cda_exogenous_defaults():
    base = R.base()
    assert base["name"] == R.BASE_NAME and base["params"] == {}
    assert R.env_overrides(base) == {
        "exogenous": {"enabled": True},
        "terminal_valuation": "settlement",
    }
    assert set(R.defaults()) == set(R.KEYS) == set(R.SPACE) | set(R.EXTRA)


def test_mutation_stays_in_bounds_and_repeats_under_a_seed():
    a = [R.mutate(R.base(), np.random.default_rng(7), changes=3, step=2.0) for _ in range(2)]
    assert a[0] == a[1]
    rng = np.random.default_rng(0)
    regime = R.base()
    for _ in range(200):
        regime = R.mutate(regime, rng, changes=2, step=0.5)
        for key, value in regime["params"].items():
            lo, hi, integer = R.SPACE[key]
            assert lo <= value <= hi
            assert isinstance(value, int) == integer
        assert regime["name"] == R.regime_name(regime["params"])


def test_a_key_moved_back_to_its_default_is_dropped():
    key = "informed_traders.count"
    default = R.defaults()[key]
    regime = R.make({key: default + 1})
    # Mutate until the key lands on its default; the child then equals base by name.
    rng = np.random.default_rng(0)
    for _ in range(500):
        child = R.mutate(regime, rng, changes=1, step=0.3)
        if R.defaults()[key] == dict(R.defaults(), **child["params"])[key]:
            assert key not in child["params"]
            return
    pytest.fail("never landed on the default")


def test_every_mutated_regime_builds_a_valid_gym_cda_market():
    rng = np.random.default_rng(3)
    regime = R.base()
    base_env = make_env()
    for _ in range(12):
        regime = R.mutate(regime, rng, changes=3, step=0.6)
        env = make_env(R.merge(SMALL_ENV, R.env_overrides(regime)))
        env.reset(seed=1)
        assert env.observation_spaces == base_env.observation_spaces
        assert env.action_spaces == base_env.action_spaces


def test_merge_is_nested_and_does_not_touch_its_inputs():
    a = {"exogenous": {"enabled": True, "fundamental": {"jump_prob": 0.01}}, "x": 1}
    b = {"exogenous": {"fundamental": {"jump_ticks": 2.0}}}
    m = R.merge(a, b)
    assert m == {
        "exogenous": {"enabled": True, "fundamental": {"jump_prob": 0.01, "jump_ticks": 2.0}},
        "x": 1,
    }
    assert "jump_ticks" not in a["exogenous"]["fundamental"]


def test_distance_is_the_largest_range_fraction():
    a = R.make({"fundamental.jump_prob": 0.05})
    assert R.distance(a, R.base()) == pytest.approx(
        (0.05 - R.defaults()["fundamental.jump_prob"]) / 0.05
    )
    assert R.distance(a, a) == 0


def test_unknown_key_is_refused():
    with pytest.raises(KeyError):
        R.make({"matching_rule": 1})


# --------------------------------------------------------------------------- state


def test_state_round_trip_and_weights(tmp_path):
    path = str(tmp_path / "state.json")
    st = S.initial("psro")
    S.write(st, path)
    assert S.read(path) == st
    assert not [f for f in os.listdir(tmp_path) if f.startswith(".state-")]
    assert S.weights([{"weight": 0}, {"weight": 0}]) == [0.5, 0.5]
    assert S.weights([{"weight": 1}, {"weight": 3}]) == [0.25, 0.75]


def test_state_version_is_checked(tmp_path):
    path = str(tmp_path / "state.json")
    st = S.initial("fixed")
    st["version"] = 99
    S.write(st, path)
    with pytest.raises(ValueError):
        S.read(path)


# --------------------------------------------------------------------------- the wrapper


def _wrapper(tmp_path, state):
    path = str(tmp_path / "state.json")
    S.write(state, path)
    env = make_env()
    return extension.CurriculumEnv(env, {"state_file": path, "trained_seats": 2}), path


def _play(env, seed, steps=8):
    obs, _ = env.reset(seed=seed)
    space = env.action_spaces["agent_0"]
    space.seed(seed)
    navs = []
    for _ in range(steps):
        acts = {a: space.sample() for a in env.agents}
        obs, _r, term, trunc, infos = env.step(acts)
        navs.append([float(infos[a]["NAV"]) for a in sorted(infos)])
        if term["__all__"] or trunc["__all__"]:
            break
    return navs, obs


def test_the_extension_is_found_by_gym_cda():
    from gym_continuousDoubleAuction.train import extensions

    ext = extensions.load(extension.NAME)
    assert ext.env_wrapper is extension.wrap
    assert set(ext.defaults) == set(extension.DEFAULTS)


def test_validate_wants_a_state_file_and_the_trained_count():
    class Cfg:
        num_trained_agents = 2

    with pytest.raises(ValueError):
        extension.validate(dict(extension.DEFAULTS), Cfg())
    with pytest.raises(ValueError):
        extension.validate(dict(extension.DEFAULTS, state_file="x", trained_seats=1), Cfg())
    extension.validate(dict(extension.DEFAULTS, state_file="x", trained_seats=2), Cfg())


def test_initial_state_plays_the_market_it_was_given(tmp_path):
    wrapped, _ = _wrapper(tmp_path, S.initial("fixed"))
    assert wrapped.observation_spaces == make_env().observation_spaces
    navs, _ = _play(wrapped, seed=5)
    assert wrapped.regime_name == R.BASE_NAME
    assert set(wrapped.seat_members()) == {"agent_2", "agent_3"}
    assert all(m is None for m in wrapped.seat_members().values())
    # The base regime only restates what the run's config already says.
    assert wrapped.env.config == R.merge(SMALL_ENV, R.env_overrides(R.base()))
    # And a seed repeats the episode.
    again, _ = _wrapper(tmp_path, S.initial("fixed"))
    assert _play(again, seed=5)[0] == navs


def test_a_scripted_member_plays_its_seat(tmp_path):
    """The panel's bots as opponents (cda_rsi.l0 arm A2): the member's action replaces the
    league's, read from the env the way the evaluator's scripted seats read it."""
    st = S.initial("panel_bots")
    st["population"] = [S.scripted_member({"name": "still", "kind": "idle"})]
    st["opponent_mix"] = [{"member": "still", "weight": 1.0}]
    wrapped, _ = _wrapper(tmp_path, st)
    _play(wrapped, seed=3, steps=16)
    assert wrapped.seat_members() == {"agent_2": "still", "agent_3": "still"}
    # Random actions were sent for every seat; the idle member never traded or quoted.
    for agent in ("agent_2", "agent_3"):
        trader = wrapped.env.traders[wrapped.env.possible_agents.index(agent)]
        assert trader.acc.net_position == 0 and float(trader.acc.cash_on_hold) == 0.0
    with pytest.raises(ValueError, match="unknown scripted"):
        S.scripted_member({"name": "x", "kind": "nope"})


def test_a_regime_with_its_own_opponent_mix_plays_it(tmp_path):
    """cda_rsi.l0 arm D9: the panel's bots only in the markets without a fundamental. A regime
    that carries `opponent_mix` seats that mix; the others keep the state's (the league)."""
    st = S.initial("bots_no_info")
    st["population"] = [S.scripted_member({"name": "still", "kind": "idle"})]
    quiet = R.make({"noise_traders.arrival_prob": 0.9})
    st["regimes"] = [
        dict(R.base(), weight=1.0),
        dict(quiet, weight=0.0, opponent_mix=[{"member": "still", "weight": 1.0}]),
    ]
    wrapped, path = _wrapper(tmp_path, st)
    wrapped.reset(seed=3)
    assert wrapped.regime_name == R.BASE_NAME
    assert all(m is None for m in wrapped.seat_members().values())
    st["regimes"][0]["weight"], st["regimes"][1]["weight"] = 0.0, 1.0
    wrapped, _ = _wrapper(tmp_path, st)
    wrapped.reset(seed=3)
    assert wrapped.regime_name == quiet["name"]
    assert wrapped.seat_members() == {"agent_2": "still", "agent_3": "still"}
    # The extra key does not reach the market.
    assert "opponent_mix" not in R.env_overrides(st["regimes"][1])


def test_regimes_are_drawn_by_weight(tmp_path):
    st = S.initial("curriculum")
    hard = R.make({"informed_traders.count": 3, "fundamental.jump_prob": 0.04})
    st["regimes"] = [dict(R.base(), weight=0.0), dict(hard, weight=1.0)]
    wrapped, _ = _wrapper(tmp_path, st)
    wrapped.reset(seed=1)
    assert wrapped.regime_name == hard["name"]
    exo = wrapped.env.config["exogenous"]
    assert exo["informed_traders"]["count"] == 3
    assert exo["fundamental"]["jump_prob"] == 0.04
    # A step goes to the regime's env, which is the one the wrapper exposes.
    _play(wrapped, seed=2, steps=2)
    assert wrapped.traders is wrapped.env.traders
    # Every agent's info says whether the episode's market has a fundamental (rsi_anchor's
    # edge_only, cda_rsi.l0 arm D4).
    _obs, infos = wrapped.reset(seed=1)
    assert infos and all(i[extension.FUNDAMENTAL] == 1.0 for i in infos.values())
    acts = {a: wrapped.action_spaces[a].sample() for a in wrapped.agents}
    infos = wrapped.step(acts)[4]
    assert all(i[extension.FUNDAMENTAL] == 1.0 for i in infos.values())


def test_a_panel_regime_plays_its_own_env_keys_even_without_a_fundamental(tmp_path):
    """cda_rsi.l0's `regime_mix` (A3, A4): a regime that carries `env` builds exactly that
    market over the run's config, so the no-information markets train without the exogenous
    traders and at liquidation value, as the evaluator scores them."""
    from cda_rsi.l0 import arms

    mix = {r["name"]: r for r in arms.regime_mix()}
    assert R.env_overrides(mix["base"]) == {
        "exogenous": {"enabled": False},
        "terminal_valuation": "liquidation",
    }
    st = S.initial("regime_mix")
    st["regimes"] = [dict(mix["base"], weight=1.0)]
    wrapped, _ = _wrapper(tmp_path, st)
    _play(wrapped, seed=4, steps=4)
    assert wrapped.regime_name == "base"
    assert wrapped.env.config["exogenous"]["enabled"] is False
    assert wrapped.env.config["terminal_valuation"] == "liquidation"
    assert len(wrapped.env.traders) == len(wrapped.possible_agents)  # no background traders
    assert wrapped.observation_spaces == make_env().observation_spaces
    # And its infos say so, so rsi_anchor's edge_only leaves these rows free (arm D4).
    _obs, infos = wrapped.reset(seed=4)
    assert infos and all(i[extension.FUNDAMENTAL] == 0.0 for i in infos.values())


def test_a_new_state_is_picked_up_at_the_next_reset(tmp_path):
    wrapped, path = _wrapper(tmp_path, S.initial("curriculum"))
    wrapped.reset(seed=1)
    assert wrapped.regime_name == R.BASE_NAME
    other = R.make({"noise_traders.arrival_prob": 0.9})
    st = S.initial("curriculum")
    st["regimes"] = [dict(other, weight=1.0)]
    time.sleep(0.01)
    S.write(st, path)
    os.utime(path, (time.time() + 5, time.time() + 5))
    wrapped.reset(seed=1)
    assert wrapped.regime_name == other["name"]


def test_a_population_member_plays_the_opponent_seats_only(tmp_path, monkeypatch):
    st = S.initial("psro")
    st["population"] = [
        {"name": "gen0:policy_0", "checkpoint": "/nowhere", "module_id": "policy_0"}
    ]
    st["opponent_mix"] = [
        {"member": S.LEAGUE, "weight": 0.0},
        {"member": "gen0:policy_0", "weight": 1.0},
    ]
    wrapped, _ = _wrapper(tmp_path, st)
    sentinel = object()
    monkeypatch.setattr(wrapped._modules, "get", lambda spec: sentinel)
    calls = []

    def fake_act(module, obs, deterministic, normalize, clip):
        assert module is sentinel
        calls.append(obs.shape)
        return opponents.action(opponents.PASS)

    import gym_continuousDoubleAuction.train.evaluate as ev

    monkeypatch.setattr(ev, "act", fake_act)
    wrapped.reset(seed=3)
    assert wrapped.seat_members() == {"agent_2": "gen0:policy_0", "agent_3": "gen0:policy_0"}
    space = wrapped.action_spaces["agent_0"]
    buy = opponents.action(opponents.BUY_MARKET, size=0.5)
    _o, _r, _t, _tr, infos = wrapped.step({a: buy for a in wrapped.agents})
    assert len(calls) == 2
    assert infos["agent_2"]["is_pass_action"] and infos["agent_3"]["is_pass_action"]
    assert not infos["agent_0"]["is_pass_action"]
    assert space.contains(buy)


# --------------------------------------------------------------------------- learnability


def test_the_oracle_has_an_edge_and_idle_has_none():
    env = learnability.env_config(
        {k: v for k, v in SMALL_ENV.items() if k not in ("exogenous", "terminal_valuation")},
        R.base(),
        steps=128,
    )
    seeds = list(range(6))
    oracle = learnability.seat_returns(env, learnability.Oracle(), seeds, 4)
    idle = learnability.seat_returns(env, opponents.Idle(), seeds, 4)
    rand = learnability.seat_returns(env, opponents.Random(), seeds, 4)
    assert oracle["invariant_hits"] == idle["invariant_hits"] == 0
    assert idle["returns"] == [0.0] * 6
    assert np.mean(oracle["returns"]) > np.mean(rand["returns"])


def test_measure_pairs_agent_and_oracle_by_seed():
    m = learnability.measure(
        R.base(), opponents.Idle(), SMALL_ENV, seeds=[0, 1], steps=64, num_agents=4
    )
    assert m["agent"] == 0.0
    assert m["regret"] == pytest.approx(m["oracle"])
    assert len(m["oracle_returns"]) == 2


@pytest.mark.parametrize(
    "oracle,regret,hits,ok",
    [(0.01, 0.02, 0, True), (0.0, 0.02, 0, False), (0.01, -0.01, 0, False), (0.01, 0.02, 1, False)],
)
def test_admissible_is_neither_impossible_nor_solved(oracle, regret, hits, ok):
    m = {"oracle": oracle, "regret": regret, "invariant_hits": hits}
    assert learnability.admissible(m, min_edge=0.0, min_regret=0.0) is ok


# --------------------------------------------------------------------------- meta-game


def test_nash_of_rock_paper_scissors_is_uniform_and_dominated_gets_nothing():
    rps = {"names": ["r", "p", "s"], "matrix": [[0, -1, 1], [1, 0, -1], [-1, 1, 0]]}
    w = [e["weight"] for e in meta.solve(rps)]
    assert w == pytest.approx([1 / 3] * 3, abs=1e-4)
    dom = {"names": ["a", "b"], "matrix": [[0, 1], [-1, 0]]}
    assert [e["weight"] for e in meta.solve(dom)] == pytest.approx([1, 0], abs=1e-6)


def test_extend_payoffs_plays_only_new_pairs():
    protocol = {
        "env": {k: v for k, v in SMALL_ENV.items() if k not in ("exogenous", "terminal_valuation")},
        "num_agents": 4,
        "noise_seats": 0,
    }
    st = S.initial("psro")
    st["population"] = [{"name": "idle", "kind": "idle"}]
    st["payoffs"] = meta.extend_payoffs(st, ["idle"], protocol, 32, 2, 1, 0)
    m = np.asarray(st["payoffs"]["matrix"])
    assert st["payoffs"]["names"] == [S.LEAGUE, "idle"]
    assert m[1, 0] == 0.0  # idle earns nothing
    st["payoffs"]["matrix"][0][1] = 123.0  # an old entry must survive untouched
    st["population"].append({"name": "rand", "kind": "random"})
    st["payoffs"] = meta.extend_payoffs(st, ["rand"], protocol, 32, 2, 1, 0)
    m = np.asarray(st["payoffs"]["matrix"])
    assert m.shape == (3, 3) and m[0, 1] == 123.0
    assert m[1, 2] == 0.0 and m[2, 1] != 0.0


def test_blend_spreads_a_share_uniformly():
    mix = meta.blend([{"member": "a", "weight": 1.0}, {"member": "b", "weight": 0.0}], 0.2)
    assert [e["weight"] for e in mix] == pytest.approx([0.9, 0.1])


def test_prune_drops_the_oldest_weightless_members():
    st = S.initial("psro")
    st["population"] = [{"name": f"m{i}", "kind": "random"} for i in range(4)]
    names = [S.LEAGUE] + [f"m{i}" for i in range(4)]
    st["payoffs"] = {"names": names, "matrix": np.arange(25.0).reshape(5, 5).tolist()}
    nash = [{"member": n, "weight": w} for n, w in zip(names, [0.5, 0.5, 0.0, 0.0, 0.0])]
    st["opponent_mix"] = meta.blend(nash, 0.1)
    dropped = meta.prune(st, keep=2, nash=nash)
    assert dropped == ["m1", "m2"]
    assert [m["name"] for m in st["population"]] == ["m0", "m3"]
    assert st["payoffs"]["names"] == [S.LEAGUE, "m0", "m3"]
    assert st["payoffs"]["matrix"][2][1] == 4 * 5 + 1
