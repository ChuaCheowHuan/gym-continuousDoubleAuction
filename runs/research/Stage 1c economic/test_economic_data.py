"""Integration tests on the saved evidence. Run after analysis."""

import csv
import hashlib
from itertools import product

import numpy as np
from economic_run import D, F, root


def table(name):
    with (D / name).open(newline="") as f:
        return list(csv.DictReader(f))


def test_registered_panel():
    blocks = table("blocks.csv")
    summary = table("summary.csv")
    assert len(blocks) == 384 and len(summary) == 48
    for split, arm, case, option in product(
        F["splits"], F["contracts"], F["conditions"], F["options"]
    ):

        def matches(row, split=split, arm=arm, case=case, option=option):
            return (row["split"], row["arm"], row["case"], row["option"]) == (
                split,
                arm,
                case,
                option,
            )

        group = list(filter(matches, blocks))
        (overview,) = filter(matches, summary)
        assert sorted(int(r["block"]) for r in group) == list(range(8))
        passes = 0
        for r in group:
            original = all(
                float(r[k]) > 0
                for k in ("net0", "net1", "u0", "u1", "market", "customer", "lots")
            )
            assert original == int(r["original"])
            passes += original and float(r["signal"]) >= 0
            assert int(r["pass"]) == (original and float(r["signal"]) >= 0)
        assert int(overview["pass"]) == passes
        for k in ("supplier", "customer", "signal", "market", "supplier32"):
            np.testing.assert_allclose(
                float(overview[k]), np.mean([float(r[k]) for r in group])
            )


def test_raw_evidence():
    hashes = dict(
        line.split("  ")[::-1]
        for line in (D / "arrays.sha256").read_text().splitlines()
    )
    assert len(hashes) == 384
    for r in table("blocks.csv"):
        name = (
            "_".join(r[k] for k in ("split", "block", "arm", "option", "case")) + ".npz"
        )
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == hashes[name]
        with np.load(root / name) as d:
            rank, fees = d["rank"], d["fees"]
            np.testing.assert_allclose(
                (fees * (rank >= 2)).sum(1), 2 * (fees * (rank < 2)).sum(1), atol=0.01
            )
            assert (d["coverage"].max(2) <= d["bookcover"]).all()
            assert not d["coverage"].transpose(0, 2, 1)[rank >= 2].any()
            for idx in (0, 1):
                seat = rank == idx
                surplus = d["nav"][seat] - d["charge"][seat]
                np.testing.assert_allclose(
                    float(r[f"u{idx}"]), surplus.mean(dtype=float), atol=0.001
                )
                np.testing.assert_allclose(
                    float(r[f"mark5_{idx}"]),
                    d["marks"][seat].sum() / d["passive"][seat].sum(),
                    atol=0.001,
                )


def test_price_and_cost_validation():
    import pytest
    from economic_accounts import extrema

    sample = {
        "quote_min": np.array([984]),
        "quote_max": np.array([1016]),
        "trade_min": np.array([984]),
        "trade_max": np.array([984]),
        "fee_min": np.array([0.0]),
        "volume": np.array([[2, 0]]),
    }
    assert extrema(sample)["markets_traded"] == 1
    for k, value in (
        ("quote_min", 0),
        ("trade_min", -1),
        ("fee_min", -0.001),
        ("trade_max", 1017),
    ):
        with pytest.raises(AssertionError):
            extrema({**sample, k: np.array([value])})
    assert (
        extrema(
            {
                **sample,
                "trade_min": np.array([0, 984]),
                "trade_max": np.array([0, 984]),
                "quote_min": np.array([984, 984]),
                "quote_max": np.array([1016, 1016]),
                "volume": np.array([[0, 0], [1, 0]]),
            }
        )["markets_traded"]
        == 1
    )


def test_customer_rollup_and_fees():
    summary = table("customer_groups.csv")
    assert len(summary) == 192
    for r in (x for x in summary if x["group"] == "all"):
        for field in ("b", "quality"):
            parts = [
                x
                for x in summary
                if x["group"] == field
                and all(x[k] == r[k] for k in ("split", "case", "option"))
            ]
            assert sum(int(x["holders"]) for x in parts) == int(r["holders"])
            for k in (
                "private",
                "fees",
                "execution",
                "charge",
                "revalue",
                "u",
                "exit32",
            ):
                np.testing.assert_allclose(
                    sum(float(x[k]) * int(x["holders"]) for x in parts)
                    / int(r["holders"]),
                    float(r[k]),
                    atol=0.001,
                )
        np.testing.assert_allclose(
            float(r["u"]),
            float(r["volume"])
            * (float(r["earned_per_lot"]) - float(r["required_per_lot"])),
            atol=0.01,
        )
    # A customer buys or sells in one direction only. Infer traded notional
    # independently from terminal cash and verify actual taker charges.
    for file in root.glob("*.npz"):
        with np.load(file) as d:
            m = d["natural_target"] != 0
            notional = abs(d["nav"] + d["fees"] - d["pos"] * d["path"][:, -1, None])
            np.testing.assert_allclose(d["fees"][m], 0.008 * notional[m], atol=0.003)


def test_audit_coverage():
    audit = table("price_audit.csv")
    assert len(audit) == 384
    for r in audit:
        assert (
            0
            < int(r["quote_min"])
            <= int(r["trade_min"])
            <= int(r["trade_max"])
            <= int(r["quote_max"])
        )
        assert float(r["fee_min"]) >= 0


def test_customer_timing_and_exposure():
    for r in table("blocks.csv"):
        name = (
            "_".join(r[k] for k in ("split", "block", "arm", "option", "case")) + ".npz"
        )
        with np.load(root / name) as z:
            m = z["natural_target"] != 0
            t = z["target"][m]
            vol = z["volume"][m]
            first = z["first"][m]
            late = z["last_tenth"][m]
            weighted = z["fill_steps"][m]
            assert (vol <= abs(t)).all()
            assert (z["pos"][m] == np.sign(t) * vol).all()
            assert (first[vol == 0] == 513).all()
            assert (weighted >= vol * first).all()
            assert (weighted <= 461 * (vol - late) + 512 * late).all()
            assert (weighted >= vol - late + 462 * late).all()
            assert (late[first >= 462] == vol[first >= 462]).all()
            if r["arm"] == "legacy":
                assert (weighted <= vol * z["deadline"][m]).all()
            else:
                # Total inventory risk uses the full path. Check bounds from
                # integrated holdings, terminal lots and nondecreasing exposure.
                holding = 513 * vol - weighted
                risk = z["risk"][m]
                charge = z["charge"][m]
                assert (charge + 0.02 >= risk * holding.astype(float) ** 2 / 512).all()
                assert (charge <= risk * vol * holding + 0.02).all()
            np.testing.assert_allclose(
                float(r["fill_step"]), weighted.sum() / vol.sum()
            )
            np.testing.assert_allclose(float(r["late_share"]), late.sum() / vol.sum())


def test_paired_effects():
    rows = table("blocks.csv")
    for r in table("differences.csv"):
        if r["metric"] != "customer":
            continue
        group = [x for x in rows if all(x[k] == r[k] for k in ("split", "arm", "case"))]
        a, b, c, d = [
            np.array([float(x["customer"]) for x in group if x["option"] == o])
            for o in F["options"]
        ]
        effect = {
            "A matched-natural": b - a,
            "D matched-natural": d - c,
            "D-A natural": c - a,
            "D-A matched": d - b,
            "interaction": (d - c) - (b - a),
        }[r["contrast"]]
        np.testing.assert_allclose(float(r["mean"]), effect.mean(), atol=0.001)
        np.testing.assert_allclose(
            float(r["se"]), effect.std(ddof=1) / np.sqrt(8), atol=0.001
        )


def test_exact_matching_and_original_denominator():
    from test_economic import reference

    for r in table("blocks.csv"):
        if r["arm"] != "legacy" or r["option"] != "A_matched" or r["case"] != "idle":
            continue
        name = (
            "_".join(r[k] for k in ("split", "block", "arm", "option", "case")) + ".npz"
        )
        with np.load(root / name) as z:
            natural = z["natural_target"]
            target = z["target"]
            expected = np.array([reference(x, y) for x, y in zip(natural, z["rank"])])
            np.testing.assert_array_equal(target, expected)
            assert not target.sum(1).any()
            assert (abs(target) <= abs(natural)).all()
            holders = natural != 0
            trimmed = (natural != 0) & (target == 0)
            assert not z["u"][trimmed].any()
            np.testing.assert_allclose(
                float(r["customer"]), z["u"][holders].mean(dtype=float)
            )
            np.testing.assert_allclose(
                float(r["trimmed"]), (abs(natural) - abs(target)).sum(1).mean()
            )
