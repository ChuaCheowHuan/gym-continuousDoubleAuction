"""The research instruments that read arrays (7g-i), against `cda_selfplay.instruments` on recorded inputs, and by hand where the answer is known."""

import json
from pathlib import Path

import numpy as np
import pytest

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.train import instruments as ins

FIX = json.loads((Path(__file__).resolve().parent / "golden" / "instruments.json").read_text())


def _f(x):
    return np.nan if x == "nan" else x


def _same(got, want):
    got, want = float(got), float(_f(want))
    assert (np.isnan(got) and np.isnan(want)) or got == pytest.approx(want, rel=1e-12, abs=1e-12), (
        got,
        want,
    )


def test_the_configured_thresholds_are_the_research_markets_and_the_bands_open_at_infinity():
    group = config_loader.constants("jax_instruments")
    assert {k: v for k, v in group.items() if k != "_note"}.keys() == {
        "bands", "abs_acf_block", "rule_pnl_share", "census_share", "census_diversity_max", "probe_lam", "probe_shuffles",
        "probe_min_score", "probe_sds", "probe_seed", "lean_horizon", "dormant_tau", "fixed_probe_lam", "collapse_std_min",
        "accounting_abs_tol", "accounting_rel_tol", "census_two_sided_min", "census_half_life_max", "census_alignment_min",
        "census_completion_min", "trade_floor_per", "trade_floor_min",
    }  # fmt: skip
    ours = ins.bands()
    assert set(ours) == set(FIX["bands"])
    for name, (lo, hi) in FIX["bands"].items():
        assert ours[name] == (-np.inf if lo is None else lo, np.inf if hi is None else hi)


def test_stylized_facts_and_their_bands_match_the_research_market_on_recorded_series():
    seen_nan = seen_in = seen_out = 0
    for case in FIX["series"]:
        mid, imb = np.array(case["mid"]), np.array(case["imbalance"])
        facts = ins.stylized_facts(mid, imb)
        assert set(facts) == set(case["facts"]), case["name"]
        for k, v in facts.items():
            _same(v, case["facts"][k])
            seen_nan += int(np.isnan(v))
        got = ins.facts_in_bands(facts)
        assert got == case["in_bands"], case["name"]
        seen_in += sum(got.values())
        seen_out += len(got) - sum(got.values())
        for h, want in case["lean_move"].items():
            _same(ins.lean_move(imb, mid, int(h)), want)
        _same(ins.pos_gap(mid, imb), case["pos_gap"])
    assert (
        seen_nan >= 8 and seen_in >= 3 and seen_out >= 8
    )  # undefined facts, passes and failures are all in the recorded cases


def test_a_dead_market_passes_no_band_and_the_block_length_is_a_setting():
    facts = ins.stylized_facts(np.full(100, 50.0), np.zeros(100))
    assert all(np.isnan(v) for v in facts.values()) and not any(ins.facts_in_bands(facts).values())
    rng = np.random.default_rng(0)
    mid = np.cumsum(rng.normal(size=300))
    a, b = (
        ins.stylized_facts(mid, rng.normal(size=300))["abs_acf10"],
        ins.stylized_facts(mid, rng.normal(size=300), block=3)["abs_acf10"],
    )
    assert a != b
    assert ins.facts_in_bands({"kurtosis": 2.0, "bounce": -0.2}) == {
        "kurtosis": True,
        "bounce": True,
    }
    assert ins.facts_in_bands({"kurtosis": 1.0, "bounce": 0.0}) == {
        "kurtosis": False,
        "bounce": False,
    }  # the bands are open
    assert ins.facts_in_bands({"kurtosis": 5.0}, {"kurtosis": (6.0, np.inf)}) == {"kurtosis": False}


def test_the_probes_match_the_research_market_and_read_signal_but_not_noise():
    reads = {}
    for case in FIX["probes"]:
        X, y = np.array(case["X"]), np.array(case["y"])
        r = ins.probe(X[:80], y[:80], X[80:], y[80:], classes=case["classes"], **case["kwargs"])
        for got, want in zip(r[:3], case["result"][:3]):
            _same(got, want)
        assert r.reads == case["result"][3], (case["name"], case["kwargs"])
        reads.setdefault(case["name"], []).append(r.reads)
    assert reads["regression"][0] and any(reads["classes"]) and not any(reads["noise"])
    X, y = np.array(FIX["fixed_probe"]["X"]), np.array(FIX["fixed_probe"]["y"])
    for lam, want in FIX["fixed_probe"]["scores"].items():
        _same(ins.fixed_probe_fit(X[:80], y[:80], X[80:], y[80:], float(lam)), want)
    assert ins.fixed_probe_fit(X[:80], y[:80], X[80:], y[80:], 1.0) > 0.8


def test_the_block_statistic_needs_enough_blocks_and_dormancy_ignores_sign():
    rng = np.random.default_rng(0)
    mid = np.cumsum(
        rng.normal(size=31)
    )  # four blocks: three block returns, too few for an autocorrelation
    assert np.isnan(ins.stylized_facts(mid, rng.normal(size=31))["abs_acf10"])
    assert not np.isnan(
        ins.stylized_facts(np.cumsum(rng.normal(size=41)), rng.normal(size=41))["abs_acf10"]
    )
    assert (
        ins.dormant_share(-np.ones((10, 4))) == 0.0
    )  # a unit that fires negatively is not dormant
    assert ins.dormant_share(np.c_[np.ones(10), np.full(10, 1e-4)]) == 0.5


def test_lean_move_and_position_gap_by_hand():
    lean = np.arange(40.0)
    mid = lean**2  # the change over 16 steps rises with the step
    assert ins.lean_move(lean, mid, 16) == pytest.approx(1.0)
    assert ins.lean_move(-lean, mid, 16) == pytest.approx(-1.0)
    assert np.isnan(ins.lean_move(lean[:16], mid[:16], 16))  # no longer than the horizon
    assert (
        ins.lean_move(np.ones(40), mid, 16) == 0.0 and ins.lean_move(lean, np.ones(40), 16) == 0.0
    )
    assert (
        ins.pos_gap([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
        and ins.pos_gap([1, 1, 1], [1, 2, 3]) == 0.0
    )


def test_the_plasticity_monitors_and_alarms_match_the_research_market():
    m = FIX["monitors"]
    acts = np.array(m["dormant"]["acts"])
    for tau, want in m["dormant"]["tau"].items():
        _same(ins.dormant_share(acts, float(tau)), want)
    _same(ins.dormant_share(acts), m["dormant"]["default"])
    assert ins.dormant_share(acts) == pytest.approx(4 / 12)  # the four near-silent units
    tree = m["grads"]["tree"]
    tree = {
        "actor": {k: np.array(v) for k, v in tree["actor"].items()},
        "critic": [np.array(a) for a in tree["critic"]],
        "scale": 2.0,
    }
    got = ins.grad_norms(tree)
    assert got.keys() == m["grads"]["norms"].keys() and "actor/w" in got and "critic/1" in got
    for k, v in got.items():
        _same(v, m["grads"]["norms"][k])
    assert got["scale"] == 2.0
    for case in m["collapse"].values():
        z = np.array(case["z"])
        assert ins.collapse_alarm(z) == case["plain"]
        for s, want in case["std_min"].items():
            assert ins.collapse_alarm(z, std_min=float(s)) == want
        assert (
            ins.collapse_alarm(z, std_min=0.0, prev_offdiag=_base(z) * 0.5) == case["prev"]["below"]
        )
        assert (
            ins.collapse_alarm(z, std_min=0.0, prev_offdiag=_base(z) * 2.0) == case["prev"]["above"]
        )
    assert [
        ins.model_exploitation_alarm(c["imagined"], c["real"], c["sd"]) for c in m["exploitation"]
    ] == [c["alarm"] for c in m["exploitation"]]
    assert [c["alarm"] for c in m["exploitation"]] == [True, False, False, False]


def _base(z):
    c = np.cov(z, rowvar=False)
    return float(np.abs(c - np.diag(np.diag(c))).mean())


def test_the_census_pass_and_the_attribution_alarms_match_the_research_market():
    outcomes = set()
    for case in FIX["census"]:
        passes, details = ins.census_pass(
            np.array(case["cells"]), case["learning"], **case["kwargs"]
        )
        assert passes == case["passes"], case["name"]
        assert details["diverse"] == case["details"]["diverse"]
        _same(details["largest_cell_share"], case["details"]["largest_cell_share"])
        assert details["present_share"] == pytest.approx(case["details"]["present_share"])
        outcomes.add((case["name"], passes))
    assert (
        ("all", True) in outcomes
        and ("nobody", False) in outcomes
        and ("random", False) in outcomes
    )
    a = FIX["attribution"]
    zeros = np.zeros_like(np.array(a["rule"]))
    att = ins.Attribution(
        zeros, zeros, np.array(a["rule"]), np.array(a["nav"]), np.array(a["flow"])
    )
    for share, want in a["alarm"].items():
        assert ins.rule_pnl_alarm(att, 1, float(share)).tolist() == want
    assert ins.rule_pnl_alarm(att, 2).tolist() == a["alarm_default"]
    classes = np.array(a["classes"])
    for seat, by in a["by_class"].items():
        got = ins.pnl_by_class(att, int(seat), classes)
        assert {str(c) for c in got} == set(by)
        for c, v in got.items():
            np.testing.assert_allclose(v, by[str(c)], rtol=1e-12, atol=1e-12)


def test_the_census_pass_by_hand():
    cells = np.array([[ins.MAKER, ins.INFORMED, ins.EXECUTOR, ins.OTHER]] * 5)
    passes, d = ins.census_pass(cells, 4)
    assert (
        passes
        and d["present_share"] == {"maker": 1.0, "informed taker": 1.0, "need-driven executor": 1.0}
        and d["largest_cell_share"] == 0.25
        and d["diverse"]
    )
    cells[:2, 2] = ins.SAT_OUT  # the executor is missing in 2 of 5 markets: 0.6 < 0.8
    passes, d = ins.census_pass(cells, 4)
    assert not passes and d["present_share"]["need-driven executor"] == pytest.approx(0.6)
    assert ins.census_pass(cells, 4, share=0.5)[0]
    passes, d = ins.census_pass(np.full((3, 4), ins.SAT_OUT), 4)
    assert not passes and d["largest_cell_share"] == 0.0 and not d["diverse"] is False
    assert not ins.census_pass(np.zeros((4, 4), int), 4)[1]["diverse"]  # one cell holds every seat
