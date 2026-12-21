"""Supplier-only controls and comparison with the registered signal experiment."""

import sys

from analyse_corrected import gates, qualifies
from corrected_run import (
    D,
    F,
    P,
    center,
    cfg,
    jax,
    mk,
    np,
    patch,
    run_one,
    supplier_turn,
)

sys.path.insert(0, str(D.parent / "Stage 1c signal"))
import signal_run as reference


def test_settings():
    assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)
    assert F["required"] == reference.F["required"] == P["minimum"] == 7
    assert F["blocks"] == 8 and F["markets"] == 64
    assert F["options"] == {
        "A": [False, False],
        "B": [True, False],
        "C": [False, True],
        "D": [True, True],
    }
    assert F["conditions"] == {
        k: v for k, v in reference.F["conditions"].items() if not k.startswith("raw")
    }
    starts = [
        *F["splits"].values(),
        *reference.F["splits"].values(),
        *P["keys"].values(),
    ]
    assert len({s + i for s in starts for i in range(8)}) == 8 * len(starts)


def test_inventory_direction_and_interaction():
    for pos in (-20, 0, 20):

        def px(skew, impulse, pos=pos):
            return int(center(1000, 16, pos, skew, impulse, 984, 1016))

        assert px(False, 0) == 1000
        assert px(True, 0) == 1000 - 0.4 * pos
        assert px(False, 8) == 1008
        assert px(True, -8) == 992 - 0.4 * pos


def test_passivity_and_customer_reference():
    assert center(1000, 16, -20, True, 8, 995, 1001) == 1016
    assert center(1000, 16, 20, True, -8, 999, 1005) == 984
    assert center(1000, 0, 20, True, 8, 990, 1010) == 1000


def test_joint_gate():
    metrics = {
        "net0": 1,
        "net1": 1,
        "u0": 1,
        "u1": 1,
        "customer": 1,
        "lots": 1,
        "market": 1,
    }
    assert gates(metrics, 0) == (1, 1)
    assert gates(metrics, -0.001) == (1, 0)
    for field in metrics:
        for value in (0, -1, np.nan):
            assert gates({**metrics, field: value}, 1) == (0, 0)


def test_no_pooling():
    counts = {(s, q): 7 for s in F["splits"] for q in F["conditions"] if q != "idle"}
    assert qualifies(counts)
    assert not qualifies({k: 8 if i else 6 for i, k in enumerate(counts)})


def test_reference_and_pairing():
    old = jax.jit(reference.run_one)
    new = jax.jit(run_one)
    key = jax.random.PRNGKey(32)
    for legacy in (True, False):
        for level, flt in F["conditions"].values():
            with patch.object(mk, "_learner_turn", reference.turn):
                ref = old(key, legacy, level, flt)
            with patch.object(mk, "_learner_turn", supplier_turn):
                for option, flags in F["options"].items():
                    out = new(key, legacy, level, flt, *flags)
                    assert not out["bad"]
                    for k in (
                        "path",
                        "risk",
                        "rank",
                        "target",
                        "quality",
                        "observations",
                        "customer_signals",
                    ):
                        np.testing.assert_array_equal(out[k], ref[k])
                    if option == "A":
                        for k in ref:
                            np.testing.assert_allclose(out[k], ref[k], atol=0.01)
                    assert not np.any(out["volume"][out["rank"] < 2])
                    assert out["coverage"].shape == (3, 8)
                    assert np.all(out["bookcover"] >= out["coverage"].max(1))
                    np.testing.assert_allclose(
                        out["marks"].sum(), -out["fees"].sum(), atol=0.5
                    )


def test_quiet_skew_and_trade_resumption():
    import jax.numpy as j

    from corrected_run import refresh

    def quiet(pos, protect, both):
        def step(anchor, _):
            anchor = refresh(anchor, 1075, False, both, protect)
            mid = center(anchor, 16, pos, True, 0, j.where(both, 984, -(2**30)), 1016)
            return anchor, mid

        return jax.lax.scan(step, j.int32(1000), None, 512)

    f = jax.jit(quiet)
    for protect in (True, False):
        for both in (True, False):
            for pos in (-20, -10, 10, 20):
                anchor, mids = f(pos, protect, both)
                assert anchor == 1000 and np.all(mids == 1000 - 0.4 * pos)
            assert refresh(anchor, 1075, True, both, protect) == (
                1000 + 8 * protect if both else 1075
            )
    assert center(10, 16, 20, True, 0, -(2**30), 2**30) == 17


def test_old_controls():
    sys.path.insert(0, str(D.parent / "Stage 1c supplier"))
    import supplier_run as old

    assert set(old.F["splits"].values()).isdisjoint(F["splits"].values())
    orig = jax.jit(old.run_one)
    current = jax.jit(run_one)
    for legacy in (True, False):
        for option in "AC":
            for level, flt in F["conditions"].values():
                args = (
                    jax.random.PRNGKey(40 + level),
                    legacy,
                    level,
                    flt,
                    *F["options"][option],
                )
                with patch.object(mk, "_learner_turn", old.supplier_turn):
                    base = orig(*args)
                with patch.object(mk, "_learner_turn", supplier_turn):
                    new = current(*args)
                for field in base:
                    np.testing.assert_allclose(base[field], new[field], atol=0.01)
