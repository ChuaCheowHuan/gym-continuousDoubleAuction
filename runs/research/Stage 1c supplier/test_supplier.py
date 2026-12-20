"""Supplier-only controls and comparison with the registered signal experiment."""

import sys
from supplier_run import (
    F,
    P,
    D,
    cfg,
    mk,
    patch,
    center,
    supplier_turn,
    run_one,
    jax,
    np,
)
from analyse_supplier import gates, qualifies

sys.path.insert(0, str(D.parent / "Stage 1c signal"))
import signal_run as reference


def test_settings():
    assert (cfg.maker_fee_bps, cfg.taker_fee_bps, cfg.fee_tier_spread) == (40, 80, 0)
    assert F["required"] == reference.F["required"] == P["minimum"] == 7
    assert F["blocks"] == 8 and F["markets"] == 64
    assert F["options"] == dict(
        A=[False, False], B=[True, False], C=[False, True], D=[True, True]
    )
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

        def px(skew, impulse):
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
    metrics = dict(net0=1, net1=1, u0=1, u1=1, customer=1, lots=1, market=1)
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


def test_price_drift_detection():
    from price_audit import audit

    # Two long suppliers refreshing off their own midpoint with no new trades.
    mid = 1000
    for _ in range(246):
        mid = int(center(mid, 16, 10, True, 0, mid - 16, mid + 16))
    assert mid == 16
    data = dict(
        price=np.array([[[mid - 16, 0], [mid + 16, 0]]]),
        qty=np.array([[[5, 0], [5, 0]]]),
        fees=np.array([[0, -1]]),
    )
    assert audit(data) == dict(
        min_close=0, max_close=32, nonpositive=1, negative_fees=1
    )
