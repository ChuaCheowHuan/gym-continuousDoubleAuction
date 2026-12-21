"""Reference, causality and opportunity cost checks."""

import sys

import jax
import jax.numpy as j
import numpy as np

from customer_run import D, F, P, cfg, mk, patch, run_one, supplier_turn, timing, update

sys.path.insert(0, str(D.parent / "Stage 1c corrected"))
import corrected_run as old


def test_frozen():
    assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)
    assert F["supplier"] == "D" and old.F["options"]["D"] == [True, True]
    assert P["values"] == [12, 24, 32, 48]
    for k in old.F.keys() - {"version", "splits"}:
        assert F[k] == old.F[k]
    starts = list(F["splits"].values()) + list(old.F["splits"].values())
    assert len({n + i for n in starts for i in range(8)}) == 32


def test_wait_and_depletion():
    def decide(side=1, goal=6, left=100, legacy=False, life=100, half=16, risk=0.01):
        return int(
            timing(
                5 * side,
                0,
                side * goal,
                48,
                legacy,
                left,
                life,
                risk,
                1000,
                1000 - half,
                1000 + half,
                0.008,
            )
        )

    for side in (1, -1):
        assert decide(side) == 0
        assert decide(side, left=2) == 5 * side
        assert decide(side, left=3) == 0
        assert decide(side, half=5) == 5 * side
        assert decide(side, legacy=True) == 5 * side
        assert decide(side, legacy=True, life=1, half=20) == 5 * side
        assert decide(side, legacy=True, life=10, half=20) == 0
        assert decide(side, risk=0) == 5 * side


def test_partial_prefix():
    assert timing(5, 0, 10, 48, False, 102, 0, 0.01, 1000, 984, 1012, 0.008) == 2
    assert timing(1, 0, 10, 48, False, 102, 0, 0.01, 1000, 984, 1012, 0.008) == 1
    assert timing(0, 0, 10, 48, False, 102, 0, 0.01, 1000, 984, 1012, 0.008) == 0


def test_isolated_filter():
    def stream(data):
        def step(c, x):
            nxt = update(*c, x, j.array([40.0, 8.0]))
            return nxt, nxt[0]

        return jax.lax.scan(step, (j.full(2, 1000.0), j.zeros(2)), j.array(data))[1]

    a = stream([[950, 950], [1010, 1010], [1005, 1005]])
    b = stream([[950, 0], [1010, 0], [810, 0]])
    np.testing.assert_array_equal(a[:2, 0], b[:2, 0])
    assert a[0, 0] == 1000 and 1000 < a[1, 0] < a[1, 1] < 1010


def test_baseline():
    prev = jax.jit(old.run_one)
    curr = jax.jit(run_one)
    for legacy in (True, False):
        for level, filtered in F["conditions"].values():
            args = (jax.random.PRNGKey(60 + level), legacy, level, filtered)
            with patch.object(mk, "_learner_turn", old.supplier_turn):
                base = prev(*args, True, True)
            with patch.object(mk, "_learner_turn", supplier_turn):
                out = curr(*args, False, False)
                for field in base:
                    np.testing.assert_allclose(out[field], base[field], atol=0.01)
                for flags in F["options"].values():
                    changed = curr(*args, *flags)
                    assert not changed["bad"]
                    for field in (
                        "path",
                        "risk",
                        "target",
                        "b",
                        "deadline",
                        "quality",
                        "customer_signals",
                        "observations",
                    ):
                        np.testing.assert_array_equal(changed[field], base[field])
