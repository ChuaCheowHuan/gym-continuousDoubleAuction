"""Regression checks on voluntary informed rules and fixed-volume releases."""

import itertools
import sys

import jax
import jax.numpy as j
import numpy as np
from informed_run import (
    D,
    F,
    P,
    T,
    cfg,
    choose,
    minimum_targets,
    mk,
    patch,
    release_schedule,
    run_one,
    signal_amount,
    supplier_turn,
)

sys.path.insert(0, str(D.parent / "Stage 1c economic"))
import economic_run as old


def reference(target, rank):
    candidates = []
    for bits in range(32):
        flip = np.array(
            [(bits >> (r - 3)) & 1 if r >= 3 else 0 for r in rank], bool
        ) & (target != 0)
        x = np.where(flip, -target, target)
        candidates.append((abs(x.sum()), flip.sum(), bits, x))
    return min(candidates, key=lambda x: x[:3])[-1]


def test_minimum_preserves_every_lot():
    rank = np.arange(8)
    x = np.array(
        [(0, 0, 0, *p) for p in itertools.product((-2, -1, 0, 1, 2), repeat=5)]
    )
    f = jax.jit(jax.vmap(minimum_targets, in_axes=(0, None)))
    for ranks in (rank, np.roll(rank, 2)):
        target = x[:, ranks]
        out = np.asarray(f(target, ranks))
        np.testing.assert_array_equal(out, [reference(t, ranks) for t in target])
        np.testing.assert_array_equal(abs(out), abs(target))
        assert (abs(out.sum(1)) <= abs(target.sum(1))).all()


def test_release_pairing_and_limits():
    t = j.array([0, 0, 0, 10, -20, -10, 40, 0])
    d = j.array([512, 512, 512, 110, 210, 310, 410, 512])
    key = jax.random.PRNGKey(17)
    for legacy in (True, False):
        a = np.asarray(release_schedule(key, t, d, legacy, 2))
        b = np.asarray(release_schedule(key, t, d, legacy, 3))
        magnitude = np.asarray(abs(t))
        valid = np.arange(a.shape[1])[None, :] < magnitude[:, None]
        for r in (a, b):
            np.testing.assert_array_equal((r < T).sum(1), magnitude)
            assert (r[~valid] == T).all()
            horizon = (np.asarray(d) if legacy else T) - (magnitude + 4) // 5
            assert (
                r[valid]
                <= np.broadcast_to(
                    horizon[:, None] if legacy else np.asarray(horizon)[:, None],
                    r.shape,
                )[valid]
            ).all()
        buys = a[3, :10].tolist() + a[6, :40].tolist()
        sells = a[4, :20].tolist() + a[5, :10].tolist()
        assert buys[: len(sells)] == sells
        np.testing.assert_array_equal(a[np.asarray(t) > 0], b[np.asarray(t) > 0])
        assert not np.array_equal(a[np.asarray(t) < 0], b[np.asarray(t) < 0])
        raw = np.asarray(release_schedule(key, t, d, legacy, 1))
        assert (raw[valid] == 0).all()
        np.testing.assert_array_equal(
            np.asarray(release_schedule(key, j.zeros(8, j.int32), d, legacy, 2)), T
        )


def test_informed_wait_exit_and_capacity():
    f = (
        lambda q=0, remaining=50, risk=0.001, estimate=1050, bid=984, ask=1016, bids=5, asks=5, ref=1000, wait=False, exit=False: (
            int(
                signal_amount(
                    q,
                    remaining,
                    risk,
                    estimate,
                    bid,
                    ask,
                    bids,
                    asks,
                    0.008,
                    50,
                    ref,
                    wait,
                    exit,
                )
            )
        )
    )
    assert f() == 5
    assert f(wait=True) == 0
    assert f(wait=True, remaining=1) == 5
    assert f(wait=True, ask=1014) == 5
    assert f(exit=True, estimate=1030) == 0
    assert f(q=5, estimate=1000, bid=984, ask=1016) == 0
    assert f(q=5, estimate=1000, bid=984, ask=1016, exit=True) < 0
    assert f(asks=2) == 2 and f(q=50) == 0
    assert f(estimate=950) == -5


def test_informed_A_matches_existing_rule():
    f = jax.jit(signal_amount)
    old_choose = jax.jit(choose)
    rng = np.random.default_rng(9)
    for _ in range(120):
        q = int(rng.integers(-50, 51))
        remaining = int(rng.integers(1, 513))
        risk = float(rng.uniform(0, 0.02))
        est = float(rng.uniform(900, 1100))
        bid, ask = 984, 1016
        bids, asks = rng.integers(0, 6, 2).tolist()
        new = f(
            q, remaining, risk, est, bid, ask, bids, asks, 0.008, 50, 1000, False, False
        )
        original = old_choose(
            q,
            0,
            0,
            False,
            remaining,
            0,
            risk,
            True,
            est,
            bid,
            ask,
            bids,
            asks,
            0.008,
            50,
        )
        assert new == original


def test_market_controls_and_causality():
    before = jax.jit(old.run_one)
    after = jax.jit(run_one)
    for legacy in (True, False):
        for level, filtered in F["conditions"].values():
            args = (jax.random.PRNGKey(90 + level), legacy, level, filtered)
            for cd, flow in ((True, 0), (False, 0), (False, 4)):
                with patch.object(mk, "_learner_turn", old.supplier_turn):
                    base = before(*args, cd, cd, flow == 4)
                with patch.object(mk, "_learner_turn", supplier_turn):
                    out = after(*args, flow, False, False, cd)
                for k in base:
                    np.testing.assert_allclose(out[k], base[k], atol=0.01, err_msg=k)
            with patch.object(mk, "_learner_turn", supplier_turn):
                for flow in (1, 2, 3):
                    changed = after(*args, flow, True, True, True)
                    assert not changed["bad"]
                    np.testing.assert_array_equal(
                        abs(changed["target"]), abs(changed["natural_target"])
                    )
                    for field in (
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
                        np.testing.assert_array_equal(changed[field], out[field])


def test_frozen():
    assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)
    for k in old.F.keys() - {"version", "splits", "options"}:
        assert F[k] == old.F[k]
    assert F["required"] == 7 and F["wait_steps"] == 5 and F["exit_width"] == 16
    assert sum(len(v["cases"]) for v in F["options"].values()) == 36
    assert set(F["splits"].values()).isdisjoint(old.F["splits"].values())
    assert P["values"] == [12, 24, 32, 48]
