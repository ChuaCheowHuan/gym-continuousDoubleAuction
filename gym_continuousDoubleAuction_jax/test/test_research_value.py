"""The research layer's hidden value (7a) against `cda_selfplay`'s.

`cda_selfplay` cannot be imported beside this package (this one turns 64-bit mode on, and the research market's
draws are 32-bit), so its outputs are a golden fixture generated in a process of its own
(`test/golden/generate_research.py`): per step, the market's key, the value and regime going in, and the value
and regime coming out. The replay must reproduce them bit for bit, step by step and chained.
"""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.research import value as rv

GOLDEN = Path(__file__).resolve().parent / "golden"
ROOT = GOLDEN.parents[2]
RESEARCH = json.loads((GOLDEN / "research_value.json").read_text())
FIXTURE = RESEARCH["value"]


def _cfg(settings):
    return rv.from_config(**settings)


def test_the_value_replays_the_research_markets_recorded_paths_bit_for_bit():
    for case in FIXTURE:
        cfg = _cfg(case["settings"])
        state = rv.reset(case["start_price"])
        for row in case["steps"]:
            key = jnp.asarray(row["key"], jnp.uint32)
            # each step alone, from the recorded state going in
            alone = rv.advance(
                cfg,
                rv.ValueState(
                    jnp.float32(float.fromhex(row["value_in"])), jnp.asarray(row["regime_in"])
                ),
                rv.draw(key),
            )
            assert (
                float(alone.value) == float.fromhex(row["value"])
                and bool(alone.regime) == row["regime"]
            )
            # and chained, the state coming from this module's own previous step
            state = rv.advance(cfg, state, rv.draw(key))
            assert (
                float(state.value) == float.fromhex(row["value"])
                and bool(state.regime) == row["regime"]
            ), case["settings"]
    assert any(any(s["regime"] for s in c["steps"]) for c in FIXTURE)  # the regime was exercised
    assert FIXTURE[3]["steps"][-1]["value"] == float(1000.0).hex()  # no noise, no jumps: a constant


def test_the_fixture_is_what_cda_selfplay_generates_now():
    env = dict(os.environ, PYTHONPATH=str(ROOT / "packages" / "cda_selfplay"), JAX_PLATFORMS="cpu")
    out = subprocess.run(
        [sys.executable, str(GOLDEN / "generate_research.py")],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(ROOT),
    )
    assert out.returncode == 0, out.stderr[-800:]
    start = out.stdout.index("{")
    assert json.loads(out.stdout[start:]) == RESEARCH


def test_the_defaults_and_the_ranges_are_cda_selfplays():
    sys.path.insert(0, str(ROOT / "packages" / "cda_selfplay"))
    try:
        from cda_selfplay import config as research  # pure Python: it imports no JAX

        core = json.loads(
            (ROOT / "packages/cda_selfplay/cda_selfplay/config/core_market.json").read_text()
        )
    finally:
        sys.path.pop(0)
    ours = rv.from_config()
    for name in rv.BOUNDS:
        assert getattr(ours, name) == float(core[name]), name
        low, high, _ = research.RANGE_BOUNDS[name]
        assert rv.BOUNDS[name] == (low, high), name
    assert set(config_loader.constants("jax_research")) >= set(rv.BOUNDS)


def test_a_setting_out_of_range_or_unknown_is_refused_by_name():
    for name, bad in (
        ("value_step_sd", -1.0),
        ("jump_prob", 1.5),
        ("jump_sd", 2e5),
        ("regime_switch_prob", -0.1),
        ("regime_high_mult", 0.5),
        ("jump_prob", True),
        ("jump_prob", "x"),
    ):
        with pytest.raises(ValueError, match=name):
            rv.from_config(**{name: bad})
    with pytest.raises(ValueError, match="unknown research value settings"):
        rv.from_config(drift=1.0)
    assert (
        rv.from_config(regime_high_mult=100.0).regime_high_mult == 100.0
    )  # the bound itself is allowed


def test_the_value_is_float32_even_with_64_bit_mode_on():
    assert jax.config.jax_enable_x64
    d = rv.draw(jax.random.PRNGKey(0))
    assert all(x.dtype == jnp.float32 for x in d)
    s = rv.advance(rv.from_config(), rv.reset(1000), d)
    assert s.value.dtype == jnp.float32 and s.regime.dtype == jnp.bool_


def test_the_process_has_the_configured_noise_jumps_and_regimes():
    n = 20000
    cfg = rv.from_config(value_step_sd=2.0, jump_prob=0.0, regime_switch_prob=0.0)
    values, regimes = rv.path(cfg, jax.random.PRNGKey(1), 1000.0, n)
    steps = np.diff(np.concatenate([[1000.0], np.asarray(values, np.float64)]))
    assert (
        abs(steps.std() - 2.0) < 0.05 and abs(steps.mean()) < 0.05 and not np.asarray(regimes).any()
    )
    # jumps: a jump prob of 0.1 with a large sd gives that share of steps with a move far beyond the noise
    cfg = rv.from_config(value_step_sd=1.0, jump_prob=0.1, jump_sd=50.0, regime_switch_prob=0.0)
    values, _ = rv.path(cfg, jax.random.PRNGKey(2), 1000.0, n)
    big = np.abs(np.diff(np.concatenate([[1000.0], np.asarray(values, np.float64)]))) > 8.0
    expected = 0.1 * (
        1 - math.erf(8.0 / (50.0 * math.sqrt(2)))
    )  # a jump smaller than the cut is not counted
    assert abs(big.mean() - expected) < 0.01
    # regimes: always volatile once switched; the volatile steps move `mult` times as much
    cfg = rv.from_config(
        value_step_sd=1.0, jump_prob=0.0, regime_switch_prob=0.02, regime_high_mult=5.0
    )
    values, regimes = rv.path(cfg, jax.random.PRNGKey(3), 1000.0, n)
    steps = np.diff(np.concatenate([[1000.0], np.asarray(values, np.float64)]))
    r = np.asarray(regimes)
    assert 0.3 < r.mean() < 0.7 and r.any() and not r.all()
    assert abs(steps[r].std() / steps[~r].std() - 5.0) < 0.3
    # a switch happens about once in 1 / switch_prob steps
    flips = (np.diff(r.astype(int)) != 0).mean()
    assert abs(flips - 0.02) < 0.006


def test_a_path_starts_from_the_price_it_is_given():
    cfg = rv.from_config(regime_switch_prob=0.1, regime_high_mult=3.0)
    low, _ = rv.path(cfg, jax.random.PRNGKey(5), 500.0, 50)
    high, _ = rv.path(cfg, jax.random.PRNGKey(5), 1000.0, 50)
    assert abs(float(low[0]) - 500.0) < 60 and abs(float(high[0]) - 1000.0) < 60
    np.testing.assert_allclose(
        np.asarray(high) - np.asarray(low), 500.0, atol=2e-3
    )  # the same moves, shifted
    assert float(rv.reset(321.0).value) == 321.0 and not bool(rv.reset(321.0).regime)
