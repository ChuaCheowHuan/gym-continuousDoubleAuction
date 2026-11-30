"""The Phase 1 gate's pieces, on short episodes (gym-CDA's `exogenous` key)."""

import numpy as np
import pytest

from cda_rsi import phase1


def test_ridge_r2_on_known_answers():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 3))
    y = X @ np.array([1.0, -2.0, 0.5])
    assert phase1.ridge_r2(X[:200], y[:200], X[200:], y[200:], 1e-9) == pytest.approx(1.0)
    noise = rng.normal(size=400)
    assert phase1.ridge_r2(X[:200], noise[:200], X[200:], noise[200:], 1e-9) < 0.05


def test_an_episode_conserves_nav_and_settles_every_seat():
    ep = phase1.play(0, 64, "random", "informed")
    assert ep["violations"] == 0 and ep["steps"] == 64
    assert set(ep["agents"]) == {"agent_0", "agent_1"}
    assert set(ep["background"]) == {"market_makers", "informed_traders", "noise_traders"}
    # Settlement is zero-sum: the agents' and background P&L sum to nothing.
    init = 1_000_000  # gym-CDA's env_defaults init_cash
    total = sum(r * init for r in ep["agents"].values()) + sum(ep["background"].values())
    assert total == pytest.approx(0.0, abs=1e-6)


def test_a_passive_seat_earns_exactly_nothing():
    assert phase1.play(1, 32)["agents"]["agent_0"] == 0.0


def test_the_informed_seat_beats_the_random_one():
    diffs = [
        phase1.play(s, 256, "informed", "random")["agents"]["agent_0"]
        - phase1.play(s, 256, "random", "random")["agents"]["agent_0"]
        for s in range(4)
    ]
    assert np.mean(diffs) > 0


def test_the_book_reveals_the_fundamental_only_with_informed_traders():
    with_informed = phase1.probe(range(6), 256, None, 1e4)
    without = phase1.probe(range(6), 256, {"informed_traders": {"count": 0}}, 1e4)
    assert with_informed["book_r2"] > 0.5
    assert without["book_r2"] < with_informed["book_r2"] - 0.3


def test_the_bundled_sample_replays():
    res = phase1.replay_check(steps=20)
    assert res["rows"] == 64 and res["violations"] == 0
    # BTC between 69,300 and 70,400 in the sample, at price_scale 0.01 (random start row).
    assert 690 < res["first_mid"] < 706


def test_the_report_renders():
    res = phase1.gate(seeds=2, steps=32)
    text = phase1.report(res)
    assert "NAV conservation | 0 violations" in text
    assert res["conservation"]["steps_checked"] == 2 * 3 * 32
