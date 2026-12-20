"""Integration tests on the saved evidence. Run after analysis."""

import csv
import hashlib
from itertools import product
import numpy as np
from supplier_run import F, D, root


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

        def matches(row):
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
