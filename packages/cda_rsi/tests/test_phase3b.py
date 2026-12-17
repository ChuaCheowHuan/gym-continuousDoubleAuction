"""Phase 3b on known answers: the architecture space reaching gym-CDA, the `lob_cnn` encoder,
ASHA's promotions and budget on a scripted trainer, regularised evolution, PBT seeded by the
search with architectures fixed per lineage, and the gate's correction. No training here;
`CDA_RSI_TRAIN=1` adds a tiny search and PBT end to end (a few minutes)."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest
import torch

from cda_rsi import noise_floor, phase3b
from cda_rsi.learner import arch, archsearch, menu, pbt

KINDS = [k for k in arch.types() if arch.available(k)]

# --------------------------------------------------------------------------- the space


@pytest.mark.parametrize("kind", KINDS)
def test_every_installed_type_is_a_config_gym_cda_accepts(kind, tmp_path):
    from gym_continuousDoubleAuction.train.config import TrainConfig

    rng = np.random.default_rng(0)
    for a in (arch.sample(kind, rng), arch.sample(kind, rng)):
        path = noise_floor.write_config(arch.materialize("ppo", {}, a), str(tmp_path / "c.json"))
        cfg = TrainConfig.from_json(path)
        assert cfg.encoder_type == kind
        assert cfg.env_config["terminal_valuation"] == "settlement"
        for k, v in a["params"].items():
            got = getattr(cfg, k) if kind == "mlp" else cfg.encoder_specs[kind][k]
            assert got == v, k


@pytest.mark.parametrize("kind", KINDS)
def test_every_installed_type_builds_a_module_and_counts_its_parameters(kind, tmp_path):
    a = arch.sample(kind, np.random.default_rng(1))
    path = noise_floor.write_config(arch.materialize("ppo", {}, a), str(tmp_path / "c.json"))
    assert arch.param_count(path) > 0


def test_the_default_architecture_changes_nothing():
    assert arch.overrides(None) == {} and arch.overrides(arch.DEFAULT) == {}
    assert arch.materialize("ppo", {}, arch.DEFAULT) == menu.materialize("ppo", {})


def test_an_unknown_key_or_an_invalid_combination_is_refused():
    with pytest.raises(KeyError, match="not in its space"):
        arch.overrides({"type": "transformer", "params": {"dropout": 0.1}})
    with pytest.raises(ValueError, match="invalid"):
        arch.overrides({"type": "transformer", "params": {"d_model": 30, "num_heads": 4}})
    with pytest.raises(KeyError, match="unknown encoder types"):
        arch.check_types(["deeplob"])


def test_sampling_repeats_and_every_draw_is_valid():
    for kind in arch.types():
        a = [arch.sample(kind, np.random.default_rng(7)) for _ in range(2)]
        assert a[0] == a[1] and arch.valid(a[0])
        for k, v in a[0]["params"].items():
            dim = arch.SPACE[kind][k]
            assert (
                v in dim["choice"]
                if "choice" in dim
                else dim.get("log", dim.get("uniform"))[0] <= v
            )


def test_a_mutation_moves_one_key_or_switches_type():
    rng = np.random.default_rng(3)
    parent = arch.sample("transformer", rng)
    for _ in range(50):
        child = arch.mutate(parent, rng, ["transformer", "lob_cnn"], p_type=0.2)
        assert arch.valid(child) and child != parent
        if child["type"] == parent["type"]:
            diff = [k for k in parent["params"] if parent["params"][k] != child["params"][k]]
            assert len(diff) == 1


def test_sac_takes_only_the_mlp_and_ppo_takes_every_type():
    if menu.available("sac"):
        assert arch.incompatibility("sac", arch.sample("transformer", np.random.default_rng(0)))
        assert arch.incompatibility("sac", arch.DEFAULT) is None
    for kind in KINDS:
        assert arch.incompatibility("ppo", arch.sample(kind, np.random.default_rng(0))) is None


# --------------------------------------------------------------------------- lob_cnn


def test_gym_cda_finds_the_lob_cnn_encoder_and_needs_its_extension(tmp_path):
    from gym_continuousDoubleAuction.train.config import TrainConfig
    from gym_continuousDoubleAuction.train.model.encoders import installed_encoders

    assert "lob_cnn" in installed_encoders()
    over = arch.materialize("ppo", {}, {"type": "lob_cnn", "params": {}})
    assert "rsi_lob_cnn" in over["extensions_enabled"]
    over["extensions_enabled"].remove("rsi_lob_cnn")
    with pytest.raises(ValueError):
        TrainConfig.from_json(noise_floor.write_config(over, str(tmp_path / "c.json")))


def _layout():
    from gym_continuousDoubleAuction.train.model.encoders.obs_layout import ObsLayout

    # A hand-built grid: 4 snapshots, 2 rows x 5 cells, 2 scalars, 3 private floats.
    return ObsLayout(n_hist=4, book_rows=2, k_rows=5, extra_dim=2, private_dim=3, book_mode="grid")


@pytest.mark.parametrize("level_kernel,time_kernel", [(2, 1), (3, 2), (5, 4), (3, 9)])
def test_lob_cnn_maps_a_batch_to_its_latent_and_sees_every_level(level_kernel, time_kernel):
    from cda_rsi.learner import lob_cnn

    L = _layout()
    cfg = lob_cnn.LobCnnEncoderConfig(
        input_dims=[L.flat_dim],
        layout=L,
        channels=8,
        num_layers=2,
        level_kernel=level_kernel,
        time_kernel=time_kernel,
        out_dim=16,
    )
    enc = cfg.build()
    torch.manual_seed(0)
    obs = torch.randn(6, L.flat_dim)
    out = enc({"obs": obs})["encoder_out"]
    assert out.shape == (6, 16) and torch.isfinite(out).all()
    # Moving one deep level of the newest snapshot changes the latent: no level is pooled away.
    moved = obs.clone()
    moved[:, (L.n_hist - 1) * L.snapshot_dim + L.k_rows - 1] += 5.0
    assert not torch.allclose(enc({"obs": moved})["encoder_out"], out)
    # The private block reaches it too.
    moved = obs.clone()
    moved[:, -1] += 5.0
    assert not torch.allclose(enc({"obs": moved})["encoder_out"], out)


def test_lob_cnn_refuses_a_bad_setting_and_other_algorithms():
    from cda_rsi.learner import lob_cnn

    with pytest.raises(ValueError, match="positive integer"):
        lob_cnn.check(dict(lob_cnn.DEFAULTS, channels=0))

    class Cfg:
        algorithm = "sac"

    with pytest.raises(ValueError, match="runs under"):
        lob_cnn._validate({}, Cfg())


# --------------------------------------------------------------------------- ASHA


def _scripted(score):
    """A trainer whose fitness is `score(trial)` plus a little for more steps."""
    calls = []

    def train(trial, steps, tdir):
        calls.append((trial["id"], steps))
        prev = trial["results"][-1]["env_steps"] if trial["results"] else 0
        assert steps > prev  # a promotion resumes the trial's run
        return {
            "checkpoint": os.path.join(tdir, f"c{steps}"),
            "env_steps": float(steps),
            "wall_s": steps / 1000.0,
            "iterations": max(1, steps // 2048),
            "trained_steps": steps,
            "fitness": score(trial) + steps * 1e-7,
            "modules": [],
        }

    return train, calls


def _score(t):
    a = t["arch"]
    base = {"mlp": 0.0, "transformer": 0.02, "lob_cnn": 0.03}.get(a["type"], -0.01)
    return base + 0.001 * len(a["params"].get("fcnet_hiddens", []))


SMALL = {"max_env_steps": 9 * 2048, "evolve_after": 4, "survivors": 2}


def _search(tmp_path, cfg=None, trainer=None, kinds=("mlp", "transformer", "lob_cnn")):
    cfg = archsearch.settings(dict(SMALL, **(cfg or {})))
    pcfg = pbt.settings({"population": 6, "generations": 3, "steps_per_gen": 6144})
    train, calls = trainer or _scripted(_score)
    state = archsearch.search(["ppo", "appo"], list(kinds), str(tmp_path), cfg, pcfg, train)
    return state, calls


def test_rungs_sit_at_powers_of_eta():
    assert archsearch.rung_steps(archsearch.settings()) == [6827, 20480, 61440]
    assert archsearch.rung_steps(archsearch.settings({"eta": 2, "rungs": 2})) == [30720, 61440]


def test_the_search_stays_inside_its_share_and_starts_from_the_default(tmp_path):
    state, calls = _search(tmp_path)
    assert state["done"] and state["total_env_steps"] == 6 * 3 * 6144
    assert state["search_env_steps"] == int(6 * 3 * 6144 / 3)
    assert archsearch.spent(state) <= state["search_env_steps"]
    # Nothing more fits: neither a new trial nor a promotion.
    assert archsearch.next_action(state) is None
    t0 = state["trials"][0]
    assert t0["arch"] == arch.DEFAULT and t0["params"] == {} and t0["origin"] == "default"
    # PBT gets the rest, so the two stages spend the total.
    left = archsearch.pbt_settings(state)["steps_per_gen"] * 6 * 3
    assert archsearch.spent(state) + left <= state["total_env_steps"]
    assert state["total_env_steps"] - (archsearch.spent(state) + left) < 6 * 3


def test_asha_promotes_only_the_top_third_of_a_rung(tmp_path):
    state, _ = _search(tmp_path)
    eta = 3
    for r in (0, 1):
        at = [t for t in state["trials"] if archsearch._reached(t) >= r]
        promoted = [t for t in at if archsearch._reached(t) > r]
        assert len(promoted) <= len(at) // eta
        if promoted:
            worst_promoted = min(archsearch._fit(t, r) for t in promoted)
            # A promoted trial was in the top 1/eta when promoted; it beats at least the median.
            assert worst_promoted >= sorted(archsearch._fit(t, r) for t in at)[len(at) // 2]


def test_an_unfit_trial_is_never_promoted(tmp_path):
    def score(t):
        return None if t["arch"]["type"] == "lob_cnn" else _score(t)

    train, calls = _scripted(lambda t: 0.0)

    def unfit(trial, steps, tdir):
        row = train(trial, steps, tdir)
        f = score(trial)
        return dict(row, fitness=None if f is None else f + steps * 1e-7)

    state, _ = _search(tmp_path, trainer=(unfit, calls))
    for t in state["trials"]:
        if t["arch"]["type"] == "lob_cnn":
            assert archsearch._reached(t) == 0
    assert all(s["arch"]["type"] != "lob_cnn" for s in archsearch.survivors(state))


def test_evolution_takes_over_after_the_random_trials(tmp_path):
    state, _ = _search(tmp_path, {"max_env_steps": 3 * 2048, "evolve_after": 3})
    origins = [t["origin"] for t in state["trials"]]
    assert origins[0] == "default" and set(origins[1:3]) == {"random"}
    assert len(origins) > 4 and all(o.startswith("mutation of") for o in origins[3:])
    # A child's parent was scored before it.
    for t in state["trials"][3:]:
        assert int(t["origin"].split()[-1]) < t["id"]


def test_the_search_repeats_under_its_seed(tmp_path):
    a, _ = _search(tmp_path / "a")
    b, _ = _search(tmp_path / "b")
    assert [(t["arm"], t["arch"], t["params"]) for t in a["trials"]] == [
        (t["arm"], t["arch"], t["params"]) for t in b["trials"]
    ]


def test_the_search_resumes_after_an_interruption(tmp_path):
    full, _ = _search(tmp_path / "full")
    train, calls = _scripted(_score)

    def dies(trial, steps, tdir):
        if len(calls) == 5:
            raise KeyboardInterrupt
        return train(trial, steps, tdir)

    with pytest.raises(KeyboardInterrupt):
        _search(tmp_path / "cut", trainer=(dies, calls))
    saved = json.load(open(tmp_path / "cut" / archsearch.STATE))
    assert saved["pending"] is not None
    resumed, _ = _search(tmp_path / "cut", trainer=(train, calls))

    def strip(state):
        return [[dict(r, checkpoint=None) for r in t["results"]] for t in state["trials"]]

    assert strip(resumed) == strip(full)


def test_survivors_rank_by_rung_then_score_and_skip_duplicates(tmp_path):
    state, _ = _search(tmp_path)
    s = archsearch.survivors(state, 10)
    keys = [(x["rung"], x["fitness"]) for x in s]
    assert keys == sorted(keys, reverse=True)
    assert len({(x["arm"], arch.key(x["arch"]), str(x["params"])) for x in s}) == len(s)


# --------------------------------------------------------------------------- PBT


def test_seeds_replace_random_lineages_and_keep_each_arms_default():
    seeds = [
        {"arm": "appo", "params": {"lr": 1e-4}, "arch": {"type": "lob_cnn", "params": {}}},
        {"arm": "ppo", "params": {}, "arch": {"type": "transformer", "params": {}}},
    ]
    state = pbt.initial(["ppo", "appo"], pbt.settings({"population": 5}), seeds)
    L = state["lineages"]
    assert [x["arch"] for x in L[:3]] == [None, None, None] and L[0]["params"] == {}
    assert L[3]["arch"]["type"] == "lob_cnn" and L[3]["arm"] == "appo" and L[3]["seeded"]
    assert L[4]["arch"]["type"] == "transformer"
    with pytest.raises(ValueError, match="only 1 lineages"):
        pbt.initial(["ppo", "appo"], pbt.settings({"population": 3}), seeds)


def test_exploit_copies_the_architecture_and_explore_never_changes_it(tmp_path):
    from tests.test_phase3 import _ckpt

    cfg = pbt.settings({"population": 4, "truncation": 0.25, "resample": 1.0})
    seeds = [{"arm": "ppo", "params": {}, "arch": {"type": "lob_cnn", "params": {"channels": 16}}}]
    state = pbt.initial(["ppo", "appo"], cfg, seeds)
    L = state["lineages"]
    fitness = {0: 0.01, 1: None, 2: 0.0, 3: 0.09}
    ckpts = {i: _ckpt(tmp_path / f"c{i}") for i in range(4)}
    events = pbt.exploit_explore(L, fitness, ckpts, 0, cfg)
    assert events[0]["child"] == 1 and events[0]["parent"] == 3
    assert L[1]["arch"] == L[3]["arch"] and L[1]["arch"] is not L[3]["arch"]
    assert events[0]["from_arch"] == "mlp(default)" and events[0]["to_arch"].startswith("lob_cnn")
    # A resampled child still differs only in non-structural settings.
    assert set(L[1]["params"]) == set(menu.ARMS["ppo"]["space"])
    over = arch.materialize(L[1]["arm"], L[1]["params"], L[1]["arch"])
    assert over["encoder_type"] == "lob_cnn" and over["encoder_specs"]["lob_cnn"]["channels"] == 16


def test_arch_shares_count_the_default_as_mlp():
    state = {
        "lineages": [
            {"history": [{"arm": "ppo", "arch": None}, {"arm": "ppo", "arch": None}]},
            {"history": [{"arm": "ppo", "arch": {"type": "lob_cnn"}}, {"arm": "ppo"}]},
        ]
    }
    assert pbt.arm_shares(state, "arch") == [{"lob_cnn": 0.5, "mlp": 0.5}, {"mlp": 1.0}]


def test_run_pbt_seeds_the_survivors_in_the_budget_left(tmp_path, monkeypatch):
    state, _ = _search(tmp_path)
    seen = {}

    def fake_run(arms, out, tier, trained, workers, cfg, extra=None, seeds=None, pretrained=None):
        seen.update(arms=arms, cfg=cfg, seeds=seeds)
        return {}

    monkeypatch.setattr(pbt, "run", fake_run)
    archsearch.run_pbt(state, ["ppo", "appo"], str(tmp_path / "pbt"), "standard", 2, 1)
    assert seen["cfg"]["steps_per_gen"] == archsearch.pbt_settings(state)["steps_per_gen"] < 6144
    assert [s["trial"] for s in seen["seeds"]] == [s["trial"] for s in archsearch.survivors(state)]


# --------------------------------------------------------------------------- gate


def _row(name, seed, score, kind="env_steps"):
    return {
        "arm": name,
        "seed": seed,
        "budget": kind,
        "module": "policy_0",
        "score": score,
        "status": "ok",
        "trained_steps": 100,
    }


def test_the_gate_corrects_for_every_pair_the_search_tried():
    rows = [_row("mlp", s, 0.00 + 0.001 * s) for s in range(8)]
    rows += [_row("T5", s, 0.02 + 0.001 * s) for s in range(8)]
    one = archsearch.gate_report(rows, 1)
    assert one["passed"] and one["budgets"]["env_steps"]["tests"]["T5-mlp"]["wins"] == 8
    rows_noisy = [_row("mlp", s, 0.01 * ((s * 7) % 5)) for s in range(4)]
    rows_noisy += [_row("T5", s, 0.01 * ((s * 7) % 5) + 0.012) for s in range(4)]
    assert (
        archsearch.gate_report(rows_noisy, 1)["budgets"]["env_steps"]["tests"]["T5-mlp"]["accept"][
            "p"
        ]
        > 0.05 / 200
    )
    assert not archsearch.gate_report(rows_noisy, 200)["passed"]


def test_the_gate_must_pass_at_both_budgets():
    rows = [_row("mlp", s, 0.0 + 0.001 * s) for s in range(8)]
    rows += [_row("T5", s, 0.02 + 0.001 * s) for s in range(8)]
    rows += [_row("mlp", s, 0.0 + 0.001 * s, "wall_s") for s in range(8)]
    rows += [_row("T5", s, 0.0 + 0.001 * s, "wall_s") for s in range(8)]
    rep = archsearch.gate_report(rows, 1)
    assert rep["budgets"]["env_steps"]["passed"] and not rep["budgets"]["wall_s"]["passed"]
    assert not rep["passed"]


def test_gate_candidates_are_the_mlp_and_the_best_compatible_architecture(tmp_path):
    state, _ = _search(tmp_path)
    c = archsearch.gate_candidates(state, "ppo", 1)
    assert list(c)[0] == "mlp" and len(c) == 2
    name = [n for n in c if n != "mlp"][0]
    assert c[name]["arch"]["type"] != "mlp" or c[name]["arch"]["params"]


def test_the_report_renders_the_search_and_the_gate(tmp_path):
    out = tmp_path / "p3b"
    _search(out / phase3b.SEARCH_DIR)
    os.makedirs(out / phase3b.GATE_DIR)
    with open(out / phase3b.GATE_DIR / archsearch.GATE_META, "w") as fh:
        json.dump(
            {"method": "ppo", "pairs_tried": 9, "candidates": {"mlp": {"arch": arch.DEFAULT}}}, fh
        )
    rows = [_row("mlp", s, 0.001 * s) for s in range(4)] + [
        _row("T3", s, 0.02 + 0.001 * s) for s in range(4)
    ]
    with open(out / phase3b.GATE_DIR / archsearch.GATE_SCORES, "w") as fh:
        json.dump(rows, fh)
    rep = phase3b.report(str(out))
    text = open(out / phase3b.REPORT_MD).read()
    assert "## Trials" in text and "Gate (RQ8) under ppo" in text and "mlp(default)" in text
    assert rep["gate"]["pairs_tried"] == 9 and rep["search"]["done"]
    assert rep["noise_floor"]["provisional"] is True
    nf_path = tmp_path / "noise_floor.json"
    nf_path.write_text(
        json.dumps(
            {
                "sigma_seed": 0.0141,
                "seeds_needed": [{"delta_in_sigma": 1.0, "comparisons": 1, "seeds": 16}],
            }
        )
    )
    rep = phase3b.report(str(out), floor=noise_floor.floor_from(str(nf_path)))
    assert rep["noise_floor"]["sigma"] == 0.0141 and rep["noise_floor"]["provisional"] is False
    assert "sigma 1.4%" in open(out / phase3b.REPORT_MD).read()


def test_the_space_command_lists_every_type(capsys):
    assert phase3b.main(["space"]) == 0
    out = capsys.readouterr().out
    assert all(k in out for k in arch.types())


def test_search_settings_refuse_an_unknown_key_or_bad_share():
    with pytest.raises(KeyError):
        archsearch.settings({"etta": 3})
    with pytest.raises(ValueError):
        archsearch.settings({"search_share": 1.0})


# --------------------------------------------------------------------------- end to end

TRAIN = os.environ.get("CDA_RSI_TRAIN") == "1"


@pytest.mark.skipif(not TRAIN, reason="set CDA_RSI_TRAIN=1 to train")
def test_a_tiny_search_trains_and_scores_each_type(tmp_path, monkeypatch):
    monkeypatch.setitem(noise_floor.TIERS, "tiny", {"agents": 4, "max_step": 64, "iters": 1})
    cfg = archsearch.settings(
        {"max_env_steps": 512, "eta": 2, "rungs": 2, "evolve_after": 99, "search_share": 0.5}
    )
    # 1,024 env steps in all, half for the search: two trials at the bottom rung.
    pcfg = pbt.settings({"population": 2, "generations": 1, "steps_per_gen": 512})
    trainer = archsearch.make_trainer("tiny", 2, os.cpu_count() or 1, 1, 1)
    state = archsearch.search(["ppo"], ["lob_cnn"], str(tmp_path), cfg, pcfg, trainer)
    assert state["done"] and all(t["results"] for t in state["trials"])
    assert [t["arch"]["type"] for t in state["trials"]][0] == "mlp"
    assert all(t["param_count"] for t in state["trials"])
    assert all(t["results"][0]["fitness"] is not None for t in state["trials"])
