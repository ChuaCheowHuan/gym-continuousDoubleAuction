"""The L2 search (docs/l2_search.md): its space, members, fitness, selection, resume and plan, and
the two extensions it adds (the training position limit and the privileged critic)."""

import json
import os

import numpy as np
import pytest

from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.evaluator import play
from cda_rsi.l0 import arms, poslimit, privileged
from cda_rsi.l0 import search as S

TRAIN = os.environ.get("CDA_RSI_TRAIN") == "1"


def _env(regime: str):
    pan = panel_mod.load_panel()
    reg = next(r for r in panel_mod.regimes(pan, "validation") if r["name"] == regime)
    return play.make_env(dict(panel_mod.env_for(pan, reg), num_of_agents=4))


# --- the space ------------------------------------------------------------------------------


def test_samples_and_perturbations_stay_in_the_space_and_repeat():
    sp = S.space(["ppo", "ppo_cbp"])
    a = S.sample(sp, np.random.default_rng(1))
    assert a == S.sample(sp, np.random.default_rng(1))
    for _ in range(50):
        a = S.perturb(sp, a, np.random.default_rng(len(str(a))), 1.2)
        for k, dim in sp.items():
            if "choice" in dim:
                assert a[k] in dim["choice"]
            else:
                lo, hi = dim.get("log") or dim["uniform"]
                assert lo <= a[k] <= hi
    assert set(S.D9_POINT) == set(S.SPACE)


V5_PANEL = os.path.join(os.path.dirname(__file__), "fixtures", "panel_v5.json")


def test_curriculum_weights_split_the_markets_and_seat_the_bots(tmp_path, monkeypatch):
    # D9 and the L2 searches were built on panel version 5's seven validation markets.
    from cda_rsi.l0 import config

    monkeypatch.setattr(panel_mod, "load_panel", lambda *a, **k: json.load(open(V5_PANEL)))

    over = config.build_overrides("D9", str(tmp_path))
    st = json.load(open(over["extension_settings"]["rsi_curriculum"]["state_file"]))
    S.curriculum_weights(st, 0.3, 0.6)
    info = [r for r in st["regimes"] if (r["env"].get("exogenous") or {}).get("enabled")]
    none = [r for r in st["regimes"] if r not in info]
    assert sum(r["weight"] for r in none) == pytest.approx(0.3)
    assert sum(r["weight"] for r in info) == pytest.approx(0.7)
    for r in none:
        mix = {m["member"]: m["weight"] for m in r["opponent_mix"]}
        assert mix["league"] == pytest.approx(0.4) and sum(mix.values()) == pytest.approx(1.0)
    for r in info:
        assert "opponent_mix" not in r
    # D9's own point is D9: 3 of 7 markets without information, the bots at 0.8.
    st2 = json.load(open(over["extension_settings"]["rsi_curriculum"]["state_file"]))
    before = [(r["name"], r["weight"], r.get("opponent_mix")) for r in st2["regimes"]]
    S.curriculum_weights(st2, S.D9_POINT["no_info_weight"], S.D9_POINT["bots_share"])
    after = [(r["name"], r["weight"] * 7, r.get("opponent_mix")) for r in st2["regimes"]]
    for (n0, w0, m0), (n1, w1, m1) in zip(before, after):
        assert n0 == n1 and w1 == pytest.approx(w0)
        if m0:
            assert [e["member"] for e in m0] == [e["member"] for e in m1]
            for e0, e1 in zip(m0, m1):
                assert e1["weight"] == pytest.approx(e0["weight"])


def test_a_member_is_d9_with_its_knobs_the_cap_and_its_start(tmp_path):
    from gym_continuousDoubleAuction.train.cli import _parse_args

    from cda_rsi import noise_floor

    cfg = S.settings({"speed": False})
    params = dict(S.D9_POINT, privileged=True, method="ppo_cbp", flatten_coeff=0.1, lr=1e-4)
    over = S.member_overrides(params, str(tmp_path), cfg, {"policy_0": "/m0", "policy_1": "/m1"})
    on = over["extensions_enabled"]
    for name in ("rsi_curriculum", "rsi_flatten", "cbp", poslimit.NAME, privileged.NAME):
        assert name in on
    assert over["extension_settings"]["rsi_flatten"] == {"coeff": 0.1, "window": 64}
    assert over["extension_settings"][poslimit.NAME] == {"max_position": 50, "trained_seats": 2}
    assert over["lr"] == 1e-4 and over["init_weights_from"] == {
        "policy_0": "/m0",
        "policy_1": "/m1",
    }
    plain = S.member_overrides(S.D9_POINT, str(tmp_path / "plain"), cfg)
    assert (
        privileged.NAME not in plain["extensions_enabled"]
        and "cbp" not in plain["extensions_enabled"]
    )
    # gym-CDA takes it.
    path = noise_floor.write_config(plain, str(tmp_path / "o.json"))
    c = _parse_args(
        ["--agents", "4", "--trained-agents", "2", "--max-step", "512", "--iters", "1"]
        + ["--config", path, "--log-base-dir", str(tmp_path / "log")]
    )
    assert poslimit.NAME in c.extensions_enabled and c.chkpt_freq == cfg["chunk_iters"]


def test_a_member_from_d5_is_the_anchored_clone_with_the_bots_and_its_knobs(tmp_path, one_module):
    from gym_continuousDoubleAuction.train.cli import _parse_args

    from cda_rsi import noise_floor
    from cda_rsi.l0 import anchor

    warm = tmp_path / "clone" / "module"
    warm.mkdir(parents=True)
    (warm / "w.pt").write_bytes(b"weights")
    sp = S.space(["ppo", "ppo_cbp"], "D5")
    assert set(S.D5_POINT) == set(sp) and sp["bots_share"]["uniform"] == [0.0, 1.0]
    assert "anchor_coeff" not in S.space(["ppo"])  # D9's space is unchanged
    with pytest.raises(ValueError, match="base_arm"):
        S.space(["ppo"], "D7")
    cfg = S.settings({"speed": False, "base_arm": "D5", "warm_module": "clone/module"})
    params = dict(S.D5_POINT, anchor_coeff=0.5, bots_share=0.6)
    over = S.member_overrides(params, str(tmp_path / "r"), cfg, None, str(warm))
    on = over["extensions_enabled"]
    for name in ("rsi_curriculum", "rsi_flatten", anchor.NAME, poslimit.NAME):
        assert name in on
    assert over["extension_settings"][anchor.NAME] == {
        "module": str(warm),
        "coeff": 0.5,
        "edge_only": True,
    }
    assert set(over["init_weights_from"].values()) == {str(warm)}  # run 0 starts at the clone
    assert over["lr"] == 2e-5 and over["entropy_coeff"] == 0.003
    # The bots sit in the no-information markets at the member's share.
    st = json.load(open(over["extension_settings"]["rsi_curriculum"]["state_file"]))
    quiet = [r for r in st["regimes"] if not (r["env"].get("exogenous") or {}).get("enabled")]
    assert quiet and all(
        sum(e["weight"] for e in r["opponent_mix"] if e["member"] != "league") == pytest.approx(0.6)
        for r in quiet
    )
    # A copy starts from its parent's weights, still anchored to the clone.
    copy_ = S.member_overrides(params, str(tmp_path / "c"), cfg, {"policy_0": "/p0"}, str(warm))
    assert copy_["init_weights_from"] == {"policy_0": "/p0"}
    assert copy_["extension_settings"][anchor.NAME]["module"] == str(warm)
    path = noise_floor.write_config(over, str(tmp_path / "o.json"))
    c = _parse_args(
        ["--agents", "4", "--trained-agents", "2", "--max-step", "512", "--iters", "1"]
        + ["--config", path, "--log-base-dir", str(tmp_path / "log")]
    )
    assert anchor.NAME in c.extensions_enabled
    # The plan pins the clone: its start points are D5's, and a changed clone is refused.
    out = str(tmp_path)
    digest = S.dir_digest(str(warm))
    cfg = S.settings(dict(cfg, warm_digest=digest))
    st = S.initial(cfg, sp)
    assert st["members"][0]["params"] == S.D5_POINT
    assert st["members"][1]["params"] == dict(S.D5_POINT, privileged=True)
    rec = S.plan_record(cfg, sp)
    assert rec["base_arm"] == "D5" and rec["start_points"]["member0"] == S.D5_POINT
    json.dump(rec, open(os.path.join(out, S.PLAN), "w"))
    (warm / "w.pt").write_bytes(b"retrained")
    with pytest.raises(SystemExit, match="clone changed"):
        S.run(out, train=_stub_train, scorer=_stub_scorer(lambda m, s: 0.0))
    # A plan written without the clone at hand pins it at the first start, and a resume refuses
    # a clone that changed since.
    out2 = tmp_path / "unpinned"
    out2.mkdir()
    cfg2 = S.settings(dict(cfg, warm_digest=None, warm_module=str(warm), generations=1))
    json.dump(S.plan_record(cfg2, sp), open(out2 / S.PLAN, "w"))
    st2 = S.run(
        str(out2),
        train=_stub_train,
        scorer=_stub_scorer(lambda m, s: 0.0),
        module_dirs=lambda c: {"policy_0": c},
    )
    assert st2["warm_digest"] == S.dir_digest(str(warm))
    assert json.load(open(out2 / S.STATE))["warm_digest"] == st2["warm_digest"]
    assert "pinned at the first start" in S.report(st2)
    (warm / "w.pt").write_bytes(b"retrained again")
    with pytest.raises(SystemExit, match="changed during the search"):
        S.run(
            str(out2),
            train=_stub_train,
            scorer=_stub_scorer(lambda m, s: 0.0),
            module_dirs=lambda c: {"policy_0": c},
        )


def test_from_d5_the_anchor_goes_off_and_only_checked_anchor_free_runs_count(tmp_path, one_module):
    from cda_rsi.l0 import anchor

    def train(out, L, gen, cfg):
        # What a real run leaves: its config, and progress rows (with the anchor's metric when on).
        on = S.anchored(cfg, int(L["run_start_gen"]))
        rdir = os.path.join(out, f"member{L['id']}", f"run{L['run']}")
        os.makedirs(os.path.join(rdir, "train", "seed1"), exist_ok=True)
        exts = ["rsi_curriculum"] + ([anchor.NAME] if on else [])
        json.dump(
            {"overrides": {"extensions_enabled": exts}}, open(f"{rdir}/train_overrides.json", "w")
        )
        row = {"rsi_anchor_kl": 0.01} if on else {"policy_loss": 0.1}
        with open(os.path.join(rdir, "train", "seed1", "progress.jsonl"), "a") as fh:
            fh.write(json.dumps(row) + "\n")
        return _stub_train(out, L, gen, cfg)

    cfg = S.settings(
        {"population": 4, "generations": 4, "full_top": 4, "parallel": 1}
        | {"base_arm": "D5", "anchor_off_gen": 2}
    )
    out = str(tmp_path / "s")
    os.makedirs(out)
    plan = {"settings": cfg, "space": S.space(["ppo"], "D5"), "no_harm_margin": 1e-4}
    json.dump(plan, open(os.path.join(out, S.PLAN), "w"))
    state = S.run(
        out,
        train=train,
        scorer=_stub_scorer(lambda m, stage: 5e-4),  # every member qualifies at every stage
        module_dirs=lambda c: {"policy_0": c},
        plan_check=False,
    )
    by_gen = {}
    for L in state["members"]:
        for h in L["history"]:
            by_gen.setdefault(h["generation"], set()).add(h["anchor"])
    assert 0.2 in by_gen[0] and min(by_gen[0] | by_gen[1]) > 0  # members' own weights
    assert by_gen[2] == by_gen[3] == {0.0}
    # Every member started a new run at generation 2, from its own weights.
    for L in state["members"]:
        assert L["run_start_gen"] >= 2
        h1 = [h for h in L["history"] if h["generation"] == 1][0]
        h2 = [h for h in L["history"] if h["generation"] == 2][0]
        assert h2["run"] > h1["run"]
    # Qualifying with the anchor on (generations 0-1) or straddling it (1-2) never counts; two
    # anchor-free generations (2-3) do.
    assert state["candidates"] and {c["generation"] for c in state["candidates"]} == {3}
    assert "| Anchor |" in S.report(state)
    # The strict check reads the run itself: an anchor metric in its rows fails it.
    L = state["members"][0]
    assert S.anchor_off_verified(out, L["id"], L["run"])
    rows = os.path.join(
        out, f"member{L['id']}", f"run{L['run']}", "train", "seed1", "progress.jsonl"
    )
    with open(rows, "a") as fh:
        fh.write(json.dumps({"rsi_anchor_kl": 0.0}) + "\n")
    assert not S.anchor_off_verified(out, L["id"], L["run"])
    assert not S.anchor_off_verified(out, 99, 0)  # no run, no pass
    # And the config it trains with has no anchor at all.
    warm = tmp_path / "clone"
    warm.mkdir()
    over = S.member_overrides(
        S.D5_POINT,
        str(tmp_path / "r"),
        S.settings({"speed": False, "base_arm": "D5"}),
        None,
        str(warm),
        anchor_on=False,
    )
    assert anchor.NAME not in over["extensions_enabled"]
    assert anchor.NAME not in over["extension_settings"]


# --- fitness, selection, candidates ---------------------------------------------------------


def test_fitness_is_edge_less_ten_times_the_no_harm_shortfall():
    m = 1e-4
    assert S.fitness(6e-4, -3e-4, m, 10) == pytest.approx(6e-4 - 10 * 2e-4)  # -0.14%
    assert S.fitness(6e-4, -0.5e-4, m, 10) == pytest.approx(6e-4)  # inside the margin
    assert S.fitness(None, 0.0, m, 10) is None
    # S3's fitness: a gentler penalty, and going flat costs 0.05%.
    assert S.fitness(2.84e-4, -2.18e-4, m, 2, 26.8, 5, 5e-4) == pytest.approx(
        2.84e-4 - 2 * 1.18e-4
    )  # S2's best edge now beats flat: +0.0048%
    assert S.fitness(0.0, 2e-5, m, 2, 0.8, 5, 5e-4) == pytest.approx(-5e-4)  # flat
    assert S.fitness(0.0, 2e-5, m, 2, None, 5, 5e-4) == pytest.approx(-5e-4)
    assert S.fitness(0.0, 2e-5, m, 2, 0.8) == pytest.approx(0.0)  # off by default


def _members(n, trades):
    return [
        {
            "id": i,
            "params": dict(S.D9_POINT),
            "run": 0,
            "run_start_gen": 0,
            "init_from": None,
            "parent": None,
            "history": [{"generation": 0, "score": {"trades": trades[i]}}],
        }
        for i in range(n)
    ]


def test_the_bottom_copy_the_top_and_the_archive_keeps_the_odd_trader():
    cfg = S.settings({"population": 6})
    sp = S.space(["ppo"])
    # Fitness 0..5 by id; member 0 (the worst) trades most unlike the best (member 5).
    ms = _members(6, trades=[300, 20, 20, 20, 20, 20])
    fit = {i: float(i) for i in range(6)}
    ckpts = {i: f"/c{i}" for i in range(6)}
    events = S.select(ms, fit, ckpts, 0, cfg, sp, module_dirs=lambda c: {"policy_0": c})
    children = [e["child"] for e in events]
    assert 0 not in children and children == [1, 2]  # 0 kept out; the next two replaced
    assert all(e["parent"] in (4, 5) for e in events)
    assert ms[1]["run"] == 1 and ms[1]["run_start_gen"] == 1
    assert ms[1]["init_from"]["policy_0"] in ("/c4", "/c5")
    # An unfit member ranks below every scored one and is never kept.
    ms = _members(6, trades=[300, 20, 20, 20, 20, 20])
    fit[0] = None
    events = S.select(ms, fit, ckpts, 0, S.settings({"archive": 1}), sp, lambda c: {})
    assert 0 in [e["child"] for e in events]


def _stub_train(out, L, gen, cfg):
    L["_rows"] = {"env_steps": 1, "wall_s": 1}
    return f"/ckpt/m{L['id']}/r{L['run']}/g{gen}"


def _stub_scorer(edges):
    def scorer(spec, stage):
        member = int(spec["name"].split("/m")[1].split("/")[0])
        e = edges(member, stage)
        return {"edge": e, "no_harm": 0.0, "trades": 10.0 + member, "status": "ok", "episodes": 1}

    return scorer


def _run_stub(out, cfg, edges, **kw):
    os.makedirs(out, exist_ok=True)
    plan = {"settings": cfg, "space": S.space(["ppo"]), "no_harm_margin": 1e-4}
    json.dump(plan, open(os.path.join(out, S.PLAN), "w"))
    return S.run(
        out,
        train=kw.get("train", _stub_train),
        scorer=_stub_scorer(edges),
        module_dirs=lambda c: {"policy_0": c},
        plan_check=False,
    )


@pytest.fixture
def one_module(monkeypatch):
    from cda_rsi import noise_floor

    monkeypatch.setattr(noise_floor, "trainable_modules", lambda c: ["policy_0"])


def test_a_search_runs_resumes_and_finds_a_candidate(tmp_path, one_module):
    cfg = S.settings({"population": 4, "generations": 3, "full_top": 1, "parallel": 1})
    out = str(tmp_path / "s")
    # Member 3 earns 0.05% at every stage; the rest 0.
    edges = lambda m, stage: 5e-4 if m == 3 else 0.0  # noqa: E731
    calls = []

    def crashing(out_, L, gen, cfg_):
        calls.append((L["id"], gen))
        if gen == 1 and L["id"] == 2 and len([c for c in calls if c == (2, 1)]) == 1:
            raise RuntimeError("power cut")
        return _stub_train(out_, L, gen, cfg_)

    with pytest.raises(RuntimeError, match="power cut"):
        _run_stub(out, cfg, edges, train=crashing)
    state = json.load(open(os.path.join(out, S.STATE)))
    assert state["generation"] == 1  # generation 0 kept
    state = _run_stub(out, cfg, edges, train=crashing)
    assert state["generation"] == 3
    # Generation 0 was not trained again after the restart.
    assert calls.count((0, 0)) == 1
    full = [h for L in state["members"] for h in L["history"] if h["full"]]
    assert len(full) == 3  # one full score a generation
    assert state["candidates"] and state["candidates"][0]["member"] == 3
    assert "member 3" in S.report(state)


def test_a_search_continues_a_finished_one_from_its_last_generation(tmp_path, one_module):
    cfg = S.settings({"population": 4, "generations": 2, "full_top": 1, "parallel": 1})
    first = str(tmp_path / "s1")
    _run_stub(first, cfg, lambda m, stage: 1e-4 * m)
    # Member 1 ended on a method the next search leaves out, and the PC records paths relative
    # to the search's own folder.
    path = os.path.join(first, S.STATE)
    prev = json.load(open(path))
    for L in prev["members"]:
        L["history"][-1]["checkpoint"] = f"member{L['id']}/chkpt/last"
    prev["members"][1]["history"][-1]["params"]["method"] = "ppo_discorl"
    json.dump(prev, open(path, "w"))
    sha = S.sha256_file(path)
    out = str(tmp_path / "s2")
    cfg2 = S.settings(dict(cfg, start_from="../s1", start_sha256=sha, base_seed=7, generations=1))
    st = S.initial(cfg2, S.space(["ppo"]), out, lambda c: {"policy_0": c})
    assert st["start"] == {"from": "../s1", "sha256": sha, "generation": 1}
    ends = {L["id"]: L["history"][-1] for L in prev["members"]}
    best = max((i for i in ends if i != 1), key=lambda i: ends[i]["fitness"])
    for L in st["members"]:
        src = best if L["id"] == 1 else L["id"]
        want = os.path.normpath(os.path.join(first, f"member{src}", "chkpt", "last"))
        assert L["init_from"] == {"policy_0": want}
        assert L["parent"]["id"] == src and L["run"] == 0 and L["history"] == []
        assert L["params"]["method"] == "ppo"
        if L["id"] != 1:
            assert L["params"] == ends[L["id"]]["params"]
    # The continued search runs, and its report says where it started.
    os.makedirs(out)
    plan = {"settings": cfg2, "space": S.space(["ppo"]), "no_harm_margin": 1e-4}
    json.dump(plan, open(os.path.join(out, S.PLAN), "w"))
    state = S.run(
        out,
        train=_stub_train,
        scorer=_stub_scorer(lambda m, stage: 0.0),
        module_dirs=lambda c: {"policy_0": c},
        plan_check=False,
    )
    assert state["generation"] == 1 and "Continues `../s1`" in S.report(state)
    # A start that changed after the plan was written is refused.
    with pytest.raises(SystemExit, match="changed after the plan"):
        S.initial(dict(cfg2, start_sha256="0" * 64), S.space(["ppo"]), out)
    rec = S.plan_record(cfg2, S.space(["ppo"]))
    assert rec["start_points"] == {"continue": "../s1", "state_sha256": sha}


def test_the_schedule_follows_each_copy_back_to_its_parent():
    state = {
        "members": [
            {
                "id": 0,
                "history": [
                    {"generation": 0, "run": 0, "params": {"a": 0}},
                    {"generation": 1, "run": 0, "params": {"a": 0}},
                ],
            },
            {
                "id": 1,
                "history": [
                    {"generation": 0, "run": 0, "params": {"a": 1}},
                    {"generation": 1, "run": 1, "params": {"a": 2}},
                    {"generation": 2, "run": 1, "params": {"a": 2}},
                ],
            },
        ],
        "log": [{"generation": 0, "child": 1, "parent": 0}],
    }
    segs = S.lineage(state, 1, 2)
    assert [(s["member"], s["generation"], s["params"]["a"]) for s in segs] == [
        (0, 0, 0),
        (1, 1, 2),
        (1, 2, 2),
    ]


def test_a_plan_is_written_once_and_a_changed_plan_is_refused(tmp_path):
    out = str(tmp_path / "s")
    assert S.main(["plan", "--out", out, "--methods", "ppo", "--set", "population=4"]) == 0
    plan = json.load(open(os.path.join(out, S.PLAN)))
    assert plan["settings"]["population"] == 4
    assert plan["panel_version"] == panel_mod.load_panel()["version"]
    from cda_rsi.evaluator import freeze

    assert plan["evaluator_digest"] == freeze.digest(freeze.current())
    with pytest.raises(SystemExit, match="exists"):
        S.main(["plan", "--out", out, "--methods", "ppo"])
    cfg = S.settings({"population": 4})
    S.check_plan(out, cfg, S.space(["ppo"]))
    with pytest.raises(SystemExit, match="does not match"):
        S.check_plan(out, S.settings({"population": 5}), S.space(["ppo"]))


# --- the position limit ---------------------------------------------------------------------


@pytest.mark.parametrize("limit", [3, 20])
def test_the_limit_holds_the_trained_seats_and_leaves_the_others(limit):
    env = _env("dial_settlement")
    w = poslimit.PosLimitEnv(env, {"max_position": limit, "trained_seats": 2})
    w.reset(seed=3)
    rng = np.random.default_rng(0)
    worst, others, cuts = 0, 0, 0
    for _ in range(300):
        acts = {}
        for a in env.agents:
            sp = env.action_spaces[a]
            sp.seed(int(rng.integers(1 << 30)))
            acts[a] = sp.sample()
        _, _, te, tr, info = w.step(acts)
        worst = max(worst, *(abs(env.traders[i].acc.net_position) for i in (0, 1)))
        others = max(others, *(abs(env.traders[i].acc.net_position) for i in (2, 3)))
        cuts += sum(info[a].get(poslimit.CUT, 0) for a in ("agent_0", "agent_1") if a in info)
        if te.get("__all__") or tr.get("__all__"):
            break
    # Resting orders count toward the cap; a fill can overshoot by at most a lot or two.
    assert worst <= limit + 2 and cuts > 0
    assert others > limit + 2  # the opponents are not capped


def test_the_limit_validates_and_matches_the_evaluator_overlay():
    from cda_rsi.execution import overlay

    phi = poslimit.phi(50)
    assert phi == overlay.validate(dict(overlay.NEUTRAL, max_position=50))
    assert phi["max_loss"] == 0.0 and phi["size_mult"] == 1.0
    for bad in ({"max_position": 0, "trained_seats": 2}, {"max_position": 5, "trained_seats": 0}):
        with pytest.raises(ValueError):
            poslimit.validate(bad, None)


# --- the privileged critic ------------------------------------------------------------------


def test_the_critic_s_features_read_the_fundamental_only_where_there_is_one():
    env = _env("dial_settlement")
    env.reset(seed=5)
    f = privileged.features(env, 0)
    assert len(f) == privileged.K and f[0] == 1.0 and -2 <= f[1] <= 2 and f[4] == 1.0
    quiet = _env("base")
    quiet.reset(seed=5)
    g = privileged.features(quiet, 0)
    assert g[:3] == [0.0, 0.0, 0.0] and g[4] == 1.0
    rows = privileged.rows([{privileged.INFO: f}, {}, None])
    assert rows.shape == (3, privileged.K) and rows[1:].sum() == 0


def test_the_critic_is_ppo_s_and_needs_a_stateless_encoder():
    class Cfg:
        algorithm = "appo"
        encoder_type = "mlp"

    with pytest.raises(ValueError, match="PPO"):
        privileged.validate({}, Cfg())
    Cfg.algorithm, Cfg.encoder_type = "ppo", "lstm"
    with pytest.raises(ValueError, match="stateless"):
        privileged.validate({}, Cfg())


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
def test_the_privileged_critic_learns_from_its_features_and_stays_off_the_scored_module(tmp_path):
    from gym_continuousDoubleAuction.train.cli import _parse_args
    from gym_continuousDoubleAuction.train.train import train

    from cda_rsi import noise_floor

    cfg = S.settings({"speed": False})
    over = S.member_overrides(dict(S.D9_POINT, privileged=True), str(tmp_path), cfg)
    path = noise_floor.write_config(over, str(tmp_path / "o.json"))
    c = _parse_args(
        ["--agents", "4", "--trained-agents", "2", "--max-step", "64", "--iters", "1"]
        + ["--config", path, "--log-base-dir", str(tmp_path / "log")]
    )
    algo, _ = train(c)
    try:
        learner = algo.learner_group._learner.module["policy_0"]
        w = learner.rsi_privileged_vf.weight.detach().abs().sum().item()
        assert w > 0  # moved off zero: the features reached the value function with gradient
        # What the evaluator scores (the action distribution) does not read the critic's map.
        import torch
        from ray.rllib.core.columns import Columns

        obs = torch.randn(8, learner.observation_space.shape[0])
        before = learner.forward_inference({Columns.OBS: obs})[Columns.ACTION_DIST_INPUTS]
        with torch.no_grad():
            learner.rsi_privileged_vf.weight.mul_(100.0)
        after = learner.forward_inference({Columns.OBS: obs})[Columns.ACTION_DIST_INPUTS]
        assert torch.equal(before, after)
    finally:
        algo.stop()


def test_the_extensions_are_found_by_gym_cda():
    from gym_continuousDoubleAuction.train import extensions

    names = extensions.available()
    assert poslimit.NAME in names and privileged.NAME in names
    # Both wrap the curriculum wrapper (wrappers apply in name order).
    assert sorted(["rsi_curriculum", poslimit.NAME, privileged.NAME])[0] == "rsi_curriculum"
    assert arms.TRAINED == poslimit.DEFAULTS["trained_seats"]


def test_the_state_is_written_while_members_train_without_racing_them(
    tmp_path, one_module, monkeypatch
):
    # S4 (10 Dec) crashed with "dictionary changed size during iteration": the main thread wrote
    # the state while another worker's train() added a key to its member. Member 0 returns only
    # after member 1 has added its key, and member 1 waits for that write before returning.
    import threading

    added, written = threading.Event(), threading.Event()
    seen = []

    def train(out, L, gen, cfg):
        if L["id"] == 0:
            assert added.wait(10)
        else:
            L["_rows"] = {"env_steps": 1, "wall_s": 1}
            added.set()
            written.wait(10)
        return f"/ckpt/m{L['id']}/r{L['run']}/g{gen}"

    real = S.common.write_json

    def write(state, path):
        if "members" in state and added.is_set() and not written.is_set():
            seen.append([sorted(L) for L in state["members"]])
            written.set()
        return real(state, path)

    monkeypatch.setattr(S.common, "write_json", write)
    cfg = S.settings({"population": 2, "generations": 1, "parallel": 2, "full_top": 1})
    state = _run_stub(str(tmp_path), cfg, lambda m, s: 0.0, train=train)
    assert seen and all("_rows" not in keys for keys in seen[0])  # no worker key in the state
    assert [h["env_steps"] for L in state["members"] for h in L["history"]] == [None, 1]
