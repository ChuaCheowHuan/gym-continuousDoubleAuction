"""Independent demand transformation and natural-control regression."""

import itertools
import sys

import jax
import numpy as np
from economic_run import D, F, P, cfg, match_targets, mk, patch, run_one, supplier_turn

sys.path.insert(0, str(D.parent / "Stage 1c customer"))
import customer_run as previous


def reference(target, rank):
    candidates = []
    for bits in range(32):
        flip = np.array(
            [(r >= 3 and (bits >> (r - 3)) & 1) if r >= 3 else False for r in rank]
        ) & (target != 0)
        candidate = np.where(flip, -target, target)
        candidates.append((abs(candidate.sum()), flip.sum(), bits, candidate))
    _, _, _, chosen = min(candidates, key=lambda c: c[:3])
    chosen = chosen.copy()
    residual = chosen.sum()
    chosen[np.argmax(np.where(chosen * residual > 0, abs(chosen), 0))] -= residual
    return chosen


def test_matching():
    rank = np.arange(8)
    # Exhaustive tiny cases including zero, one holder, indivisible and already balanced requests.
    targets = np.array(
        [(0, 0, 0, *xs) for xs in itertools.product((-2, -1, 0, 1, 2), repeat=5)]
    )
    mapped = jax.jit(jax.vmap(match_targets, in_axes=(0, None)))
    for ranks in (rank, np.roll(rank, 3)):
        t = targets[:, ranks]
        out = np.asarray(mapped(t, ranks))
        expected = np.array([reference(x, ranks) for x in t])
        np.testing.assert_array_equal(out, expected)
        assert not out.sum(1).any()
        assert (abs(out) <= abs(t)).all()
        assert not out[:, ranks < 3].any()
        balanced = t.sum(1) == 0
        np.testing.assert_array_equal(out[balanced], t[balanced])


def test_frozen():
    assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)
    assert (
        F["required"] == 7
        and F["markets"] == 64
        and F["blocks"] == 8
        and P["steps"] == 512
    )
    for k in previous.F.keys() - {"version", "splits", "options"}:
        assert F[k] == previous.F[k]
    assert F["options"] == {
        "A_natural": [False, False, False],
        "A_matched": [False, False, True],
        "D_natural": [True, True, False],
        "D_matched": [True, True, True],
    }
    assert P["values"] == [12, 24, 32, 48]
    assert set(F["splits"].values()).isdisjoint(previous.F["splits"].values())


def test_natural_controls():
    old = jax.jit(previous.run_one)
    new = jax.jit(run_one)
    for legacy in (True, False):
        for level, filtered in F["conditions"].values():
            args = (jax.random.PRNGKey(90 + level), legacy, level, filtered)
            for smooth, delay in ((False, False), (True, True)):
                with patch.object(mk, "_learner_turn", previous.supplier_turn):
                    baseline = old(*args, smooth, delay)
                with patch.object(mk, "_learner_turn", supplier_turn):
                    natural = new(*args, smooth, delay, False)
                    matched = new(*args, smooth, delay, True)
                for k in baseline:
                    np.testing.assert_allclose(natural[k], baseline[k], atol=0.01)
                for k in (
                    "path",
                    "rank",
                    "risk",
                    "deadline",
                    "b",
                    "quality",
                    "customer_signals",
                    "observations",
                    "natural_target",
                ):
                    np.testing.assert_array_equal(natural[k], matched[k])
                assert not natural["bad"] and not matched["bad"]
                assert matched["target"].sum() == 0
