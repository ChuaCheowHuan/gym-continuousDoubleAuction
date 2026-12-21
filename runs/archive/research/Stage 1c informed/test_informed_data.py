"""Saved-panel checks with independently recomputed gates and release bounds."""

import csv
import hashlib
from collections import defaultdict
from itertools import product

import numpy as np
from informed_run import D, F, T, root


def table(name):
    with (D / name).open(newline="") as f:
        return list(csv.DictReader(f))


def test_registered_panel_and_gates():
    blocks = table("blocks.csv")
    summary = table("summary.csv")
    cells = (
        sum(len(m["cases"]) for m in F["options"].values())
        * len(F["splits"])
        * len(F["contracts"])
    )
    assert len(blocks) == cells * F["blocks"] == 1152 and len(summary) == cells == 144
    for split, arm, option in product(F["splits"], F["contracts"], F["options"]):
        for case in F["options"][option]["cases"]:
            group = [
                r
                for r in blocks
                if (r["split"], r["arm"], r["option"], r["case"])
                == (split, arm, option, case)
            ]
            (overview,) = [
                r
                for r in summary
                if (r["split"], r["arm"], r["option"], r["case"])
                == (split, arm, option, case)
            ]
            assert sorted(int(r["block"]) for r in group) == list(range(8))
            for row in group:
                original = all(
                    float(row[k]) > 0
                    for k in ("net0", "net1", "u0", "u1", "market", "customer", "lots")
                )
                assert int(row["original"]) == original
                assert int(row["pass"]) == (original and float(row["signal"]) >= 0)
            assert int(overview["pass"]) == sum(int(r["pass"]) for r in group)
            for key in (
                "supplier",
                "customer",
                "signal",
                "market",
                "signal_direct_cost",
                "executed_imbalance",
                "signal_lots",
            ):
                np.testing.assert_allclose(
                    float(overview[key]), np.mean([float(r[key]) for r in group])
                )


def test_raw_gate_fee_release_and_checksums():
    hashes = dict(
        line.split("  ")[::-1]
        for line in (D / "arrays.sha256").read_text().splitlines()
    )
    assert len(hashes) == 1152
    prices = {
        (r["split"], r["block"], r["arm"], r["option"], r["case"]): r
        for r in table("price_audit.csv")
    }
    assert len(prices) == 1152
    for row in table("blocks.csv"):
        key = tuple(row[k] for k in ("split", "block", "arm", "option", "case"))
        name = "_".join(key) + ".npz"
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == hashes[name]
        with np.load(root / name) as z:
            rank = z["rank"]
            fees = z["fees"]
            nav = z["nav"]
            u = z["u"]
            t = z["target"]
            m = z["natural_target"] != 0
            signal = rank == 2
            supplier = rank < 2
            pos = z["pos"]
            vol = z["volume"]
            released = z["release_steps"]
            assert not z["bad"].any() and not pos.sum(1).any()
            assert (abs(pos[supplier]) <= 20).all() and (abs(pos) <= 50).all()
            np.testing.assert_allclose((nav + fees).sum(1), 0, atol=0.5)
            np.testing.assert_allclose(u, nav + z["private"] - z["charge"], atol=0.02)
            np.testing.assert_allclose(
                fees[signal].mean(dtype=float) / 2,
                float(row["signal_maker_fees"]),
                atol=0.001,
            )
            np.testing.assert_allclose(
                (fees * (rank >= 2)).sum(1), 2 * (fees * supplier).sum(1), atol=0.01
            )
            np.testing.assert_allclose(
                float(row["signal_direct_cost"]),
                fees[signal].mean(dtype=float) * 1.5
                + z["charge"][signal].mean(dtype=float),
                atol=0.001,
            )
            np.testing.assert_allclose(
                fees[m],
                0.008 * abs(nav + fees - pos * z["path"][:, -1, None])[m],
                atol=0.003,
            )
            gate = (
                all(
                    nav[rank == i].mean(dtype=float) > 0
                    and u[rank == i].mean(dtype=float) > 0
                    for i in (0, 1)
                )
                and u[m].mean(dtype=float) > 0
                and u.sum(1).mean(dtype=float) > 0
                and np.median((vol * m).sum(1)) > 0
                and u[signal].mean(dtype=float) >= 0
            )
            assert int(row["pass"]) == gate
            if F["options"][row["option"]]["flags"][0] != 4:
                np.testing.assert_array_equal(abs(t), abs(z["natural_target"]))
            np.testing.assert_array_equal((released < T).sum(2), abs(t))
            assert (vol[m] <= abs(t[m])).all()
            np.testing.assert_array_equal(pos[m], np.sign(t[m]) * vol[m])
            # Even the earliest v available lots must contribute at least this much fill time.
            earliest = np.sort(released[m], axis=1) + 1
            filled = vol[m]
            minimum = (
                earliest * (np.arange(earliest.shape[1])[None, :] < filled[:, None])
            ).sum(1)
            assert (z["fill_steps"][m] >= minimum).all()
            assert (z["first"][m][filled == 0] == T + 1).all()
            if row["arm"] == "legacy":
                assert (z["fill_steps"][m] <= filled * z["deadline"][m]).all()
            else:
                holding = T * filled + filled - z["fill_steps"][m]
                risk = z["risk"][m]
                assert (
                    z["charge"][m] + 0.02 >= risk * holding.astype(float) ** 2 / T
                ).all()
                assert (z["charge"][m] <= risk * filled * holding + 0.02).all()
            p = prices[key]
            assert (
                0
                < int(p["quote_min"])
                <= int(p["trade_min"])
                <= int(p["trade_max"])
                <= int(p["quote_max"])
            )
            assert float(p["fee_min"]) >= 0


def test_paired_requested_flow():
    for split, block, arm in product(F["splits"], range(F["blocks"]), F["contracts"]):
        data = {}
        for flow in ("natural", "minimum", "coordinated", "independent"):
            with np.load(root / f"{split}_{block}_{arm}_A_{flow}_idle.npz") as z:
                data[flow] = dict(z)
        original = data["natural"]["target"]
        minimum = data["minimum"]["target"]
        np.testing.assert_array_equal(abs(minimum), abs(original))
        assert (abs(minimum.sum(1)) <= abs(original.sum(1))).all()
        for flow in ("coordinated", "independent"):
            np.testing.assert_array_equal(data[flow]["target"], minimum)
        coord = data["coordinated"]["release_steps"]
        independent = data["independent"]["release_steps"]
        np.testing.assert_array_equal(coord[minimum > 0], independent[minimum > 0])
        for target, r in zip(minimum, coord):
            buy = r[target > 0]
            sell = r[target < 0]
            a = buy[buy < T]
            b = sell[sell < T]
            n = min(len(a), len(b))
            np.testing.assert_array_equal(a[:n], b[:n])
        assert not np.array_equal(coord, independent)


def test_paired_effects():
    index = defaultdict(list)
    for r in table("blocks.csv"):
        index[r["split"], r["arm"], r["case"], r["option"]].append(r)
    for r in table("differences.csv"):
        if r["metric"] not in (
            "signal_lots",
            "customer",
            "market",
            "supplier",
            "signal_direct_cost",
            "pass",
        ):
            continue
        left = index[r["split"], r["arm"], r["case"], r["lhs"]]
        right = index[r["split"], r["arm"], r["rhs_case"], r["rhs"]]
        delta = np.array(
            [float(x[r["metric"]]) - float(y[r["metric"]]) for x, y in zip(left, right)]
        )
        np.testing.assert_allclose(float(r["mean"]), delta.mean(), atol=0.001)
        np.testing.assert_allclose(
            float(r["se"]), delta.std(ddof=1) / np.sqrt(8), atol=0.001
        )


def test_customer_account_denominators():
    rows = table("customer_groups.csv")
    lookup = defaultdict(list)
    for r in rows:
        lookup[r["split"], r["case"], r["option"]].append(r)
    assert len(lookup) == 72
    for group in lookup.values():
        (total,) = [r for r in group if r["group"] == "all"]
        for field in ("b", "quality"):
            parts = [r for r in group if r["group"] == field]
            assert sum(int(r["holders"]) for r in parts) == int(total["holders"])
            for k in (
                "u",
                "private",
                "fees",
                "charge",
                "execution",
                "revalue",
                "exit32",
            ):
                np.testing.assert_allclose(
                    sum(float(r[k]) * int(r["holders"]) for r in parts)
                    / int(total["holders"]),
                    float(total[k]),
                    atol=0.001,
                )
