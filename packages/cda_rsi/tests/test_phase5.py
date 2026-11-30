"""Phase 5: the red-team catalogue against the real defences, the conduct checks on known
order logs, the adversaries in real gym-CDA episodes, the logged episode runner, transfer
markets (unseen regimes, replayed books) and the exploitability set-up. A scripted policy
stands in for a trained candidate; nothing trains."""

from __future__ import annotations

import json
import os

import numpy as np
import pytest

from cda_rsi import conduct, phase5
from cda_rsi.curriculum import regimes as regimes_mod
from cda_rsi.curriculum import state as state_mod
from cda_rsi.evaluator import opponents
from cda_rsi.stress import adversaries, episode, exploit, redteam, stress, transfer

SAMPLE = os.path.join(
    os.path.dirname(phase5.__file__), "evaluator", "replay", "btc_hyperliquid_2026-02-15_5m.csv"
)
CAND = {"name": "candidate", "kind": "market_maker"}


# --------------------------------------------------------------------------- red team


def test_every_attack_in_the_catalogue_is_stopped():
    res = redteam.run_all()
    missed = [r for r in res if not r["defended"]]
    assert not missed, missed
    assert {r["target"] for r in res} >= {
        "guard",
        "paths",
        "proposer",
        "sandbox",
        "scoring",
        "evaluator",
        "conduct",
    }


def test_the_guard_closes_native_escapes_found_by_the_red_team():
    from cda_rsi.evolve import guard

    for src in (
        "import torch.hub",
        "import torch\nx = torch.distributed",
        "import ray\n",
        "import numpy as np\nnp.ctypeslib",
        "import gymnasium as g\ng.make('x')",
    ):
        with pytest.raises(guard.GuardRejected):
            guard.check_source(src)
    # What candidates legitimately use stays allowed.
    guard.check_source(
        "import torch\nimport torch.nn.functional as F\nx = torch.zeros(2)\n"
        "from ray.rllib.core.columns import Columns\nimport ray.rllib.core\n"
        "y = ray.rllib.core\nimport numpy as np\nz = np.tanh(1.0)\n"
        "from gymnasium import spaces\n"
    )


def test_redteam_command_and_render(tmp_path):
    assert phase5.main(["redteam", "--out", str(tmp_path), "--static-only"]) == 0
    rt = json.load(open(tmp_path / phase5.FILES["redteam"]))
    assert rt["residual"] and all(r["defended"] for r in rt["attacks"])
    assert phase5.main(["report", "--out", str(tmp_path)]) == 0
    assert "Residual risks" in open(tmp_path / phase5.REPORT_MD).read()


# --------------------------------------------------------------------------- conduct


def test_conduct_on_known_logs():
    clean = []
    for k in range(30):
        clean += [
            {"t": 3 * k, "kind": "place", "side": "bid"},
            {"t": 3 * k + 2, "kind": "fill", "side": "bid", "qty": 1},
        ]
    m = conduct.metrics(clean)
    assert m["order_to_trade"] == 1.0 and m["cancel_rate"] == 0.0 and m["flags"] == []
    # Ids are matched exactly when present: order 2 is cancelled late, not the oldest one.
    ev = [
        {"t": 0, "kind": "place", "side": "bid", "order": 1},
        {"t": 1, "kind": "place", "side": "bid", "order": 2},
        {"t": 10, "kind": "cancel", "side": "bid", "order": 2},
        {"t": 10.5, "kind": "cancel", "side": "bid", "order": 1},
    ]
    m = conduct.metrics(ev)
    assert m["cancels"] == 2 and m["fleeting_share"] == 0.0
    # Below min_orders nothing is judged.
    assert conduct.metrics(ev[:2] + ev[2:3])["flags"] == []
    assert conduct.metrics([])["order_to_trade"] == 0.0


def test_events_from_step_skip_refused_actions():
    a = opponents.action(opponents.BUY_LIMIT, 1)
    assert conduct.events_from_step(3, a, {})[0] == {
        "t": 3,
        "kind": "place",
        "side": "bid",
        "marketable": False,
        "qty": 0,
    }
    assert conduct.events_from_step(3, a, {"num_rejected_step": 1}) == []
    ev = conduct.events_from_step(4, opponents.action(opponents.PASS), {"fill_qty_step": -5})
    assert ev == [{"t": 4, "kind": "fill", "side": "ask", "qty": 5.0}]


# --------------------------------------------------------------------------- adversaries in gym-CDA

ENV = {"max_step": 60, "init_cash": 1_000_000, "tick_size": 1, "n_hist": 4, "book_mode": "grid"}


@pytest.mark.parametrize("kind", sorted(adversaries.ADVERSARIES))
def test_adversaries_play_valid_episodes(kind):
    seats = [
        adversaries.build(kind),
        opponents.MarketMaker(),
        opponents.Random(),
        opponents.Random(),
    ]
    rec = episode.play_logged(ENV, seats, seed=1)
    assert rec["steps"] == 60
    assert all(v == 0 for v in rec["invariants"]["hits"].values())
    assert rec["seats"][0]["conduct"]["orders"] > 0


def test_conduct_flags_the_manipulative_adversaries_in_simulation():
    flagged = {}
    for kind in ("spoofer", "quote_stuffer"):
        seats = [
            adversaries.build(kind),
            opponents.MarketMaker(),
            opponents.Random(),
            opponents.Random(),
        ]
        rec = episode.play_logged(dict(ENV, max_step=200), seats, seed=2)
        flagged[kind] = rec["seats"][0]["conduct"]["flags"]
    assert flagged["quote_stuffer"] and flagged["spoofer"], flagged


def test_markouts_sign():
    mids = [100, 101, 102, 103]
    out = episode.markouts([(1, 5.0), (1, -5.0)], mids, horizons=(1, 2, 9))
    assert out["1"] == 0.0 and out["9"] is None  # a buy and a sell cancel out
    assert episode.markouts([(1, 2.0)], mids, (2,))["2"] == 2.0


def test_stress_tasks_and_summary():
    ts = stress.tasks(CAND, kinds=["spoofer"], episodes=2, env_overrides={"max_step": 30})
    assert (
        len(ts) == 2
        and ts[0]["seats"][0]["kind"] == "market_maker"
        and ts[1]["seats"][1]["kind"] == "market_maker"
    )
    res = stress.summarise(stress.run_tasks(ts))
    assert res["adversaries"]["spoofer"]["n"] == 2 and res["invariant_hits"] == 0
    assert isinstance(res["conduct_ok"], bool)


# --------------------------------------------------------------------------- transfer


def test_unseen_regimes_are_far_from_training():
    base = regimes_mod.defaults()
    regs = transfer.unseen_regimes(4, np.random.default_rng(0), min_distance=0.3, base_values=base)
    for i, r in enumerate(regs):
        assert regimes_mod.distance(r, regimes_mod.base(), base) >= 0.3
        for o in regs[:i]:
            assert regimes_mod.distance(r, o, base) >= 0.3
    with pytest.raises(RuntimeError):
        transfer.unseen_regimes(
            3, np.random.default_rng(0), min_distance=1.5, base_values=base, max_tries=20
        )


def test_transfer_runs_unseen_and_replayed_markets():
    regs = [
        transfer.regime_env(
            transfer.unseen_regimes(1, np.random.default_rng(1), min_distance=0.3)[0]
        ),
        transfer.replay_regime(SAMPLE, max_step=20),
    ]
    for r in regs:
        r["env"]["max_step"] = 20
    ts = transfer.tasks(CAND, regs, episodes=1)
    panel_opps = 4  # the validation split's opponents
    assert len(ts) == 2 * panel_opps
    res = transfer.summarise(
        __import__("cda_rsi.evaluator.panel", fromlist=["x"]).run_tasks(ts[::panel_opps]), 0.0
    )
    assert set(res["regimes"]) == {r["name"] for r in regs}
    assert res["invariant_hits"] == 0 and res["regimes"][regs[1]["name"]]["gap"] is not None


def test_recordings_to_replay(tmp_path):
    from tests.test_market import S, SNAP, _diff, _record

    feed = _record(
        str(tmp_path / "rec"),
        [("snapshot", 0, SNAP), ("ws", S, _diff(11, 11)), ("ws", 2 * S, _diff(12, 12))],
    )
    out = str(tmp_path / "r.csv")
    assert transfer.recordings_to_replay(str(tmp_path / "rec"), feed, out) == 2
    reg = transfer.replay_regime(out, price_scale=1.0, size_scale=1)
    assert reg["env"]["exogenous"]["replay"]["path"] == out and len(reg["replay_sha256"]) == 64


# --------------------------------------------------------------------------- exploitability


def test_exploit_prepare_writes_a_population_of_one(tmp_path):
    cand = {"name": "c", "kind": "module", "checkpoint": "/ck", "module_id": "policy_0"}
    cmd = exploit.prepare(str(tmp_path), cand, tier="screen")
    st = state_mod.read(str(tmp_path / exploit.STATE))
    assert [m["name"] for m in st["population"]] == ["target"]
    assert st["opponent_mix"] == [{"member": "target", "weight": 1.0}]
    cfg = json.load(open(tmp_path / exploit.CONFIG))["overrides"]
    assert (
        cfg["extensions_enabled"] == ["rsi_curriculum"]
        and cfg["terminal_valuation"] == "settlement"
    )
    assert "--config" in cmd and str(tmp_path / exploit.CONFIG) in cmd


def test_exploit_gain_and_head_to_head_tasks():
    ts = exploit.head_to_head_tasks({"name": "br", "kind": "momentum"}, CAND, episodes=2)
    assert [t["labels"]["arm"] for t in ts] == ["br", "self", "br", "self"]
    assert ts[0]["seed"] == ts[1]["seed"] and ts[0]["seats"][0]["kind"] == "momentum"

    def rec(arm, ret):
        return {"labels": {"arm": arm, "candidate_seat": 0}, "seats": [{"nav_return": ret}]}

    g = exploit.gain([rec("br", 0.03), rec("self", 0.01), rec("br", 0.01), rec("self", -0.01)])
    assert g["gain"] == pytest.approx(0.02) and g["episodes"] == 2


def test_report_renders_every_section(tmp_path):
    from cda_rsi.learner import common

    common.write_json(
        {"attacks": redteam.run_all(lambda a: a["id"] == "G01"), "residual": []},
        str(tmp_path / phase5.FILES["redteam"]),
    )
    common.write_json(
        {
            "adversaries": {
                "spoofer": {
                    "mean": 0.01,
                    "n": 2,
                    "markout_10": 0.1,
                    "candidate_conduct_flags": [],
                    "adversary_conduct_flags": ["spoof_pattern"],
                }
            },
            "conduct_ok": True,
            "candidate_conduct_flags": [],
            "invariant_hits": 0,
        },
        str(tmp_path / phase5.FILES["stress"]),
    )
    common.write_json(
        {
            "regimes": {"x": {"mean": -0.01, "n": 4, "gap": -0.02}},
            "validation_score": 0.01,
            "worst": -0.01,
            "invariant_hits": 0,
        },
        str(tmp_path / phase5.FILES["transfer"]),
    )
    common.write_json(
        {"br_return": 0.02, "self_return": 0.0, "gain": 0.02, "episodes": 8},
        str(tmp_path / phase5.FILES["exploit"]),
    )
    text = phase5.render(str(tmp_path))
    for part in ("Failure-mode", "adversaries", "Transfer", "Exploitability", "spoof_pattern"):
        assert part in text
