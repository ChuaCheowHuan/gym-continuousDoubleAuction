"""Priority 1's baselines: public data only, the tape, the dataset, official evaluator seats."""

import json
from collections import deque

import numpy as np
import pytest

from cda_rsi.baseline import __main__ as cli
from cda_rsi.baseline import dataset, episodes, public, rules, score
from cda_rsi.evaluator.opponents import Policy
from cda_rsi.evaluator.play import make_env, play_episode

#: What a public rule may read off the env (public.PublicView's docstring).
ALLOWED = {
    "LOB",
    "min_tick",
    "traders",
    "t_step",
    "episode_horizon",
    "mkt_size_mul",
    "limit_size_mul",
    "min_size",
    "mark_price",
    "last_price",
}


class _OwnTraderOnly:
    def __init__(self, traders, index):
        self._traders, self._index = traders, index

    def __getitem__(self, i):
        if i != self._index:
            raise PermissionError(f"read another seat's account ({i})")
        return self._traders[i]


class _PublicEnv:
    """The env as a public rule may see it: anything outside ALLOWED raises."""

    def __init__(self, env, index):
        object.__setattr__(self, "_env", env)
        object.__setattr__(self, "_index", index)

    def __getattr__(self, name):
        if name not in ALLOWED:
            raise PermissionError(f"a public rule read env.{name}")
        if name == "traders":
            return _OwnTraderOnly(self._env.traders, self._index)
        return getattr(self._env, name)


class _Guarded(Policy):
    kind = "guarded"

    def __init__(self, inner):
        self.inner = inner

    def reset(self, seed):
        self.inner.reset(seed)

    def act(self, env, index, obs):
        return self.inner.act(_PublicEnv(env, index), index, obs)


def _model():
    data = dataset.collect(4, 48)
    return dataset.fit(data)


@pytest.fixture(scope="module")
def model():
    return _model()


def _episode(seat0, steps=96, seed=5, opponent=1):
    env = episodes.exo_env(steps)
    opp = rules.build(episodes.validation_opponents()[opponent])
    seats = [seat0, opp, rules.build(episodes.validation_opponents()[opponent])]
    seats += [rules.build({"kind": "random"}) for _ in range(3)]
    return play_episode(env, seats, seed)


def test_public_rules_read_only_the_book_tape_clock_and_their_own_account(model):
    for policy in (
        rules.LargePrint(contracts=6, trigger=1.0),
        rules.Predictor(model=model, threshold=0.0, contracts=6),
        rules.GatedPredictor(model=model, threshold=0.0, contracts=6, gate_window=8),
    ):
        rec = _episode(_Guarded(policy))
        assert rec["steps"] == 96 and rec["seats"][0]["trades"] > 0
    # The guard bites: the oracle reads env.exogenous and is refused.
    with pytest.raises(PermissionError, match="exogenous"):
        _episode(_Guarded(rules.Oracle(contracts=6)))


def test_prints_are_grouped_per_aggressing_order_and_own_prints_dropped():
    def rec(who, side, qty):
        return {"quantity": qty, "init_party": {"ID": who, "side": side}}

    tape = deque([rec(7, "bid", 4), rec(7, "bid", 6), rec(3, "ask", 2), rec(9, "bid", 12)])
    assert public.prints_since(tape, 0, own_id=None) == [(7, 10.0), (3, -2.0), (9, 12.0)]
    assert public.prints_since(tape, 0, own_id=9) == [(7, 10.0), (3, -2.0)]
    assert public.prints_since(tape, 2, own_id=None) == [(3, -2.0), (9, 12.0)]
    t = public.Tape(large=10)
    assert t.update(tape, own_id=None) == (20.0, 12.0)
    assert t.last_count == 3  # aggressing orders, not fills: what the gated predictor counts
    tape.append(rec(7, "ask", 11))
    assert t.update(tape, own_id=None) == (-11.0, -11.0)
    assert t.last_count == 1
    assert t.update(tape, own_id=None) == (0.0, 0.0) and t.last_count == 0
    assert t.window(4, large=True) == 1.0 and t.cum_all == 9.0
    # A new episode's tape (another object) starts over.
    assert t.update(deque([rec(1, "bid", 1)]), own_id=None) == (1.0, 0.0)


def test_count_and_normalised_flow_do_not_scale_with_order_size():
    # Panel version 6: the same orders at twice the size double the flow features and leave the
    # signed count and the volume-normalised flow as they were.
    def rec(who, side, qty):
        return {"quantity": qty, "init_party": {"ID": who, "side": side}}

    def run(k):
        t = public.Tape(large=100)
        steps = [
            [(7, "bid", 4), (3, "ask", 2)],
            [(9, "bid", 6)],
            [],
            [(3, "ask", 4), (5, "ask", 1)],
        ]
        tape = deque()
        for orders in steps:
            tape.extend(rec(w, side, q * k) for w, side, q in orders)
            t.update(tape, own_id=None)
        return t

    one, two = run(1), run(2)
    assert one.count(1) == -2.0 and one.count(4) == -1.0 and one.cum_count == -1.0
    assert one.flow_norm(4) == pytest.approx((4 - 2 + 6 - 4 - 1) / (4 + 2 + 6 + 4 + 1))
    assert one.flow_norm(2) == pytest.approx(-1.0) and public.Tape().flow_norm(4) == 0.0
    for n in (1, 2, 4):
        assert two.window(n, large=False) == 2 * one.window(n, large=False)
        assert two.count(n) == one.count(n)
        assert two.flow_norm(n) == pytest.approx(one.flow_norm(n))


def test_a_predictor_reads_its_model_s_features_by_name():
    # A model fitted before panel version 6's features (13 of them) plays exactly as it did:
    # the prediction is its own features' standardised dot product, whatever else PublicView has.
    names = list(public.PublicView.FEATURES[:13])
    assert "count_1" in public.PublicView.FEATURES and "count_1" not in names
    rng = np.random.default_rng(0)
    m = {
        "features": names,
        "mu": rng.normal(size=13).tolist(),
        "sd": (1 + rng.random(13)).tolist(),
        "w": rng.normal(size=13).tolist(),
        "intercept": 0.25,
    }
    seat = rules.Predictor(model=m)
    feats = {k: float(i) for i, k in enumerate(public.PublicView.FEATURES)}
    seat.view.last = {"features": feats}
    x = np.array([feats[k] for k in names])
    want = float(((x - np.array(m["mu"])) / np.array(m["sd"])) @ np.array(m["w"]) + 0.25)
    assert seat.predict() == pytest.approx(want, abs=0)
    with pytest.raises(ValueError, match="count_9"):
        rules.Predictor(model=dict(m, features=names[:-1] + ["count_9"]))


def test_a_model_can_be_fitted_on_a_subset_of_the_features():
    rng = np.random.default_rng(3)
    width = len(public.PublicView.FEATURES)
    i, j = public.PublicView.FEATURES.index("count_4"), public.PublicView.FEATURES.index("flow_4")

    def split(n):
        X = rng.normal(size=(n, width))
        return {"X": X, "y": 2.0 * X[:, i] - X[:, j] + 0.01 * rng.normal(size=n)}

    data = {"train": split(400), "validation": split(200), "test": split(200)}
    m = dataset.fit(data, features=["count_4", "flow_4", "time_left"])
    assert m["features"] == ["count_4", "flow_4", "time_left"] and len(m["w"]) == 3
    w = m["report"]["weights"]
    assert w["count_4"] > 1.5 and w["flow_4"] < -0.7 and abs(w["time_left"]) < 0.1
    assert m["report"]["test_r2"] > 0.99


@pytest.mark.parametrize("cfg", [{}, {"mkt_max_size": 10, "limit_size_multiple": 2}])
def test_contracts_round_trip_through_the_size_action(cfg):
    env = make_env(dict(episodes.exo_env(8), **cfg))
    top = public.size_to_contracts(env, 1.0)
    for n in range(int(env.min_size), top + 1):
        assert public.size_to_contracts(env, public.contracts_to_size(env, n)) == n
    assert public.size_to_contracts(env, public.contracts_to_size(env, top + 50)) == top


def test_the_recorder_target_is_expected_settlement_minus_mid():
    env = episodes.exo_env(16)
    seen = []

    class Spy(Policy):
        def act(self, env, index, obs):
            exo = env.exogenous
            v = exo.expected_settlement(env, exo.value)
            seen.append((v - public.mid_of(env)) / float(env.min_tick))
            return rules.build({"kind": "idle"}).act(env, index, obs)

    rec = episodes.Recorder(Spy())
    play_episode(env, [rec] + [rules.build({"kind": "random"}) for _ in range(5)], 11)
    assert np.allclose(rec.y, seen) and len(rec.y) == 16
    assert rec.view.vector().shape == (len(public.PublicView.FEATURES),)


def test_idle_earns_nothing_and_the_oracle_sits_out_a_market_without_a_fundamental():
    rec = _episode(rules.build({"kind": "idle"}), steps=32)
    assert rec["seats"][0]["nav_return"] == 0.0
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel_mod.load_panel()
    base = panel_mod.env_for(panel, next(r for r in panel["regimes"] if r["name"] == "base"))
    seats = [rules.Oracle(contracts=6)] + [rules.build({"kind": "random"}) for _ in range(5)]
    out = play_episode(dict(base, max_step=32), seats, 2)
    assert out["seats"][0]["trades"] == 0


def test_an_open_gated_predictor_plays_exactly_as_the_predictor(model):
    # min_prints 0, warmup 0 and persist 1 leave the gate open on every step.
    kw = dict(model=model, threshold=0.5, contracts=4, max_position=30, flatten_last=8)
    plain = _episode(rules.Predictor(**kw), seed=11)
    gated = _episode(rules.GatedPredictor(min_prints=0.0, warmup=0, persist=1, **kw), seed=11)
    assert plain["seats"][0]["trades"] > 0

    def drop_name(seats):
        return [{k: v for k, v in s.items() if k != "policy"} for s in seats]

    assert drop_name(gated["seats"]) == drop_name(plain["seats"])


def test_the_gate_and_the_persistence_filter_stop_orders(model):
    kw = dict(model=model, threshold=0.0, contracts=4)
    assert _episode(rules.GatedPredictor(**kw))["seats"][0]["trades"] > 0
    # No market is this busy, so the gate never opens; nor does it during the warm-up.
    assert _episode(rules.GatedPredictor(min_prints=1e6, **kw))["seats"][0]["trades"] == 0
    assert _episode(rules.GatedPredictor(warmup=96, **kw))["seats"][0]["trades"] == 0
    # A signal must hold `persist` steps running: longer than the episode, never.
    assert _episode(rules.GatedPredictor(persist=97, **kw))["seats"][0]["trades"] == 0
    seat = rules.GatedPredictor(gate_window=4, **kw)
    _episode(seat)
    assert len(seat.counts) == 4 and seat.activity() == float(np.mean(seat.counts))
    with pytest.raises(ValueError):
        rules.GatedPredictor(gate_window=0, **kw)


def test_hold_ticks_keeps_a_backed_position_through_the_unwind(model):
    # Off (None) or unreachable, the unwind runs as before; always reachable, the seat never
    # trades in its last `flatten_last` steps, so it ends with the position it had there.
    kw = dict(model=model, threshold=0.0, contracts=4, max_position=30, flatten_last=24)

    def drop_name(rec):
        return [{k: v for k, v in s.items() if k != "policy"} for s in rec["seats"]]

    plain = _episode(rules.GatedPredictor(**kw), seed=11)
    assert drop_name(_episode(rules.GatedPredictor(hold_ticks=None, **kw), seed=11)) == drop_name(
        plain
    )
    assert drop_name(_episode(rules.GatedPredictor(hold_ticks=1e9, **kw), seed=11)) == drop_name(
        plain
    )
    seat = rules.GatedPredictor(hold_ticks=-1e9, **kw)
    positions = []
    orig = seat._order

    def spy(env, state, want):
        if 0 < state["steps_left"] <= seat.flatten_last:
            positions.append(state["position"])
        return orig(env, state, want)

    seat._order = spy
    _episode(seat, seed=11)
    assert positions and any(positions) and len(set(positions)) == 1


def test_flatten_last_only_reduces_the_position():
    # From 40 steps out the rule may only shrink |position|; checked step by step.
    env = make_env(episodes.exo_env(64))
    seats = [rules.LargePrint(contracts=6, trigger=1.0, flatten_last=40)]
    seats += [rules.build({"kind": "random"}) for _ in range(5)]
    obs, _ = env.reset(seed=9)
    for s in seats:
        s.reset(0)
    last = None
    while True:
        acts = {a: seats[i].act(env, i, obs[a]) for i, a in enumerate(env.agents)}
        obs, _, term, trunc, _ = env.step(acts)
        pos = abs(int(env.traders[0].acc.net_position))
        if env.episode_horizon - env.t_step < 40 and last is not None:
            assert pos <= last
        last = pos if env.episode_horizon - env.t_step < 40 else None
        if term["__all__"] or trunc["__all__"]:
            break


def test_dataset_splits_by_episode_and_ridge_recovers_known_weights():
    s = dataset.split_seeds(64)
    assert [len(s[k]) for k in dataset.SPLITS] == [32, 16, 16]
    assert not set(s["train"]) & set(s["test"]) and min(s["train"]) == dataset.SEED_BASE
    rng = np.random.default_rng(0)
    w = rng.normal(size=len(public.PublicView.FEATURES))

    def part(n):
        X = rng.normal(size=(n, len(w)))
        return {"X": X, "y": X @ w + 3.0, "episode": np.zeros(n)}

    model = dataset.fit({"train": part(400), "validation": part(200), "test": part(200)})
    assert model["report"]["test_r2"] == pytest.approx(1.0, abs=1e-3)
    assert model["lambda"] == min(dataset.LAMBDAS)
    noise = {
        k: {"X": rng.normal(size=(200, len(w))), "y": rng.normal(size=200)} for k in dataset.SPLITS
    }
    assert dataset.fit(noise)["report"]["test_r2"] < 0.05


def test_dataset_round_trips_and_a_predictor_refuses_other_features(tmp_path, model):
    data = dataset.collect(4, 24)
    dataset.save(data, tmp_path / "d.npz")
    back = dataset.load(tmp_path / "d.npz")
    assert np.array_equal(back["train"]["y"], data["train"]["y"])
    with pytest.raises(ValueError, match="features"):
        rules.Predictor(model=dict(model, features=["mid"]))
    with pytest.raises(ValueError, match="other features"):
        dataset.load(_rewrite_features(tmp_path / "d.npz", tmp_path / "e.npz"))
    with pytest.raises(ValueError, match="fitted model"):
        rules.Predictor()


def _rewrite_features(src, dst):
    z = dict(np.load(src))
    z["features"] = z["features"][:-1]
    np.savez_compressed(dst, **z)
    return dst


def _small_panel(max_step=16):
    import copy

    from cda_rsi.evaluator import panel as panel_mod

    p = copy.deepcopy(panel_mod.load_panel())
    p["protocol"]["episodes_per_cell"] = 1
    p["protocol"]["env"]["max_step"] = max_step
    return p


def test_the_evaluator_seats_every_baseline(model):
    from cda_rsi.evaluator import baselines, panel as panel_mod

    params = {
        "oracle": {},
        "large_print": {"window": 4},
        "predictor": {"model": model},
        "gated_predictor": {"model": model, "min_prints": 1.0},
    }
    assert set(params) == set(baselines.RULES)
    for kind, p in params.items():
        seat = panel_mod.build_policy({"kind": kind, "params": p}, deterministic=False)
        assert isinstance(seat, baselines.RULES[kind])
    # The baseline package builds the evaluator's classes, not copies of them.
    assert rules.Oracle is baselines.Oracle and public.PublicView is baselines.PublicView


def test_a_baseline_score_is_an_official_evaluator_record_and_the_oracle_never_passes():
    from cda_rsi import sanity_gate
    from cda_rsi.evaluator import freeze
    from cda_rsi.evaluator.score import score as evaluator_score

    panel = _small_panel()
    oracle = evaluator_score(rules.spec("oracle", contracts=6), panel=panel)
    assert oracle["evaluator"]["digest"] == freeze.verify()
    assert "unofficial" not in oracle and oracle["status"] == "ok" and oracle["cells"]
    assert oracle["reads_hidden_state"] is True
    flow = evaluator_score(rules.spec("large_print", contracts=6), panel=panel)
    assert flow["reads_hidden_state"] is False
    idle = evaluator_score({"name": "idle", "kind": "idle"}, panel=panel)
    assert idle["score"] == 0.0

    # Rig the cells so both candidates beat both baselines: the oracle still never passes.
    def up(rec):
        return dict(
            rec, cells=[dict(c, return_mean=0.01 + 0.001 * i) for i, c in enumerate(rec["cells"])]
        )

    base = {"passive": idle, "random": idle}
    assert sanity_gate.decide(up(flow), base)["passed"] is True
    hidden = sanity_gate.decide(up(oracle), base)
    assert hidden["passed"] is False and hidden["reads_hidden_state"] is True


def test_evaluator_command_line_scores_a_baseline_with_its_model_inlined(
    tmp_path, model, monkeypatch
):
    from cda_rsi.evaluator import cli as ev_cli, score as score_mod

    (tmp_path / "model.json").write_text(json.dumps(model))
    seen = []

    def fake_score(spec, split, workers, unseal):
        seen.append(spec)
        return {"status": "ok", "candidate": spec}

    monkeypatch.setattr(score_mod, "score", fake_score)
    monkeypatch.setattr(score_mod, "render", lambda rec: "")
    params = json.dumps({"model": str(tmp_path / "model.json"), "threshold": 2.0})
    assert ev_cli.main(["score", "--baseline", "predictor", "--params", params]) == 0
    assert seen[0]["kind"] == "predictor" and seen[0]["params"]["model"] == model
    assert seen[0]["name"] == "predictor(model=<fitted>,threshold=2.0)"
    with pytest.raises(SystemExit):
        ev_cli.main(["score", "--scripted", "idle", "--params", "{}"])
    with pytest.raises(TypeError):
        ev_cli.main(["score", "--baseline", "large_print", "--params", '{"nope": 1}'])


def test_command_line_dataset_fit_tune_and_score(tmp_path, monkeypatch):
    out = str(tmp_path)
    assert cli.main(["dataset", "--seeds", "4", "--steps", "24", "--out", out]) == 0
    assert cli.main(["fit", "--out", out]) == 0
    model = json.load(open(tmp_path / "model.json"))
    assert model["features"] == list(public.PublicView.FEATURES) and "test_r2" in model["report"]
    monkeypatch.setitem(cli.SPACES, "predictor", {"threshold": (1.0,), "contracts": (5, 10)})
    assert (
        cli.main(["tune", "--kind", "predictor", "--seeds", "4", "--steps", "24", "--out", out])
        == 0
    )
    tuned = json.load(open(tmp_path / "tune_predictor.json"))
    assert len(tuned["trials"]) == 2 and tuned["fixed"]["model"]["fitted"]

    # `score` against stub baselines, on a shortened panel.
    played = []

    def fake_panel_score(spec, workers=1):
        played.append(spec)
        return {
            "candidate": {"name": rules.describe(spec)},
            "score": 0.0,
            "evaluator": {"digest": "d"},
        }

    monkeypatch.setattr(score, "panel_score", fake_panel_score)
    monkeypatch.setattr(
        score,
        "versus_baselines",
        lambda rec, w, c: {"passed": False, "tests": {}, "exo_score": None},
    )
    assert cli.main(["score", "--kind", "predictor", "--out", out]) == 0
    assert played[0]["params"]["threshold"] == tuned["best"]["params"]["threshold"]
    assert "Official evaluator records" in open(tmp_path / "score_predictor.md").read()


def test_the_baselines_record_and_tune_in_the_panel_s_training_market():
    # Panel version 5: the first validation edge regime is the dial market.
    assert episodes.default_regime() == "dial_settlement"
    env = episodes.exo_env(8)
    assert env["exogenous"]["informed_traders"]["lag_steps"] == 4 and env["max_step"] == 8
    assert episodes.exo_env(8, "base").get("exogenous") is None
