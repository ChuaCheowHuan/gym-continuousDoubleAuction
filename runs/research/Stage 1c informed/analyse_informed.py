"""Audit all paired markets and report unchanged gates and registered contrasts."""

import csv
import sys
from collections import defaultdict

import numpy as np
from informed_run import D, F, P, T, cfg, hashlib, root, stamp

sys.path.insert(0, str(D.parent / "Stage 1c economic"))
from analyse_economic import record as previous_record
from economic_accounts import components, extrema, group_metrics


def write(name, rows):
    with (D / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def expected_minimum(target, rank):
    bits = (np.arange(32)[:, None, None] >> np.maximum(rank - 3, 0)) & 1
    flip = (bits > 0) & (rank >= 3) & (target != 0)
    candidates = np.where(flip, -target, target)
    score = abs(candidates.sum(2)) * 6 + flip.sum(2)
    return candidates[score.argmin(0), np.arange(len(target))]


def expected_trimmed(target):
    t = target.copy()
    residual = t.sum(1)
    seat = np.where(t * residual[:, None] > 0, abs(t), 0).argmax(1)
    t[np.arange(len(t)), seat] -= residual
    return t


def release_metrics(d, legacy, flow):
    t = d["target"]
    release = d["release_steps"]
    valid = np.arange(release.shape[2])[None, None, :] < abs(t)[:, :, None]
    assert np.all((release >= 0) & (release <= T))
    np.testing.assert_array_equal(release < T, valid)
    slots = (abs(t) + P["size"] - 1) // P["size"]
    latest = np.maximum(0, (d["deadline"] if legacy else T) - slots)
    assert np.all(
        release[valid] <= np.broadcast_to(latest[:, :, None], release.shape)[valid]
    )
    if flow not in (2, 3):
        assert not release[valid].any()
    pairs, together, gap = 0, 0, 0
    for x, times, end, mask in zip(t, release, latest, valid):
        buy = (x[:, None] > 0) & mask
        sell = (x[:, None] < 0) & mask
        n = min(buy.sum(), sell.sum())
        a, b = times[buy][:n], times[sell][:n]
        horizon = np.minimum(
            np.broadcast_to(end[:, None], times.shape)[buy][:n],
            np.broadcast_to(end[:, None], times.shape)[sell][:n],
        )
        assert (a <= horizon).all() and (b <= horizon).all()
        pairs += n
        together += (a == b).sum()
        gap += abs(a - b).sum()
    if flow == 2:
        assert together == pairs
    return {
        "release_step": float(release[valid].mean()) if valid.any() else np.nan,
        "paired_release_share": together / pairs if pairs else np.nan,
        "paired_release_gap": gap / pairs if pairs else np.nan,
    }


def record(d, release):
    v = previous_record(d)
    rank = d["rank"]
    signal = rank == 2
    supplier = rank < 2
    vol = d["volume"]
    fee = d["fees"]
    np.testing.assert_allclose(
        (fee * (rank >= 2)).sum(1), 2 * (fee * supplier).sum(1), atol=0.01
    )
    maker_fee = fee[signal].mean(dtype=float) * cfg.maker_fee_bps / cfg.taker_fee_bps
    signal_volume = vol[signal].sum()
    customer_volume = vol[d["natural_target"] != 0].sum()
    v.update(
        **release,
        signal_maker_fees=maker_fee,
        signal_direct_cost=v["signal_fees"] + maker_fee + v["signal_risk"],
        market_without_signal_direct_cost=v["market"]
        + v["signal_fees"]
        + maker_fee
        + v["signal_risk"],
        signal_customer_volume_ratio=signal_volume / customer_volume
        if customer_volume
        else np.nan,
        signal_participation=(vol[signal] > 0).mean(),
        signal_end_abs=abs(d["pos"][signal]).mean(),
        signal_fill_step=d["fill_steps"][signal].sum() / signal_volume
        if signal_volume
        else np.nan,
        signal_late_share=d["last_tenth"][signal].sum() / signal_volume
        if signal_volume
        else np.nan,
        signal_profit_given_trade=d["u"][signal][vol[signal] > 0].mean(dtype=float)
        if signal_volume
        else np.nan,
    )
    return v


def panel():
    rows, hashes, prices, customer_blocks = [], [], [], []
    customer_groups = defaultdict(list)
    for split in F["splits"]:
        for block in range(F["blocks"]):
            obs, _targets, releases = {}, {}, {}
            anchor = None
            for arm in F["contracts"]:
                for option, meta in F["options"].items():
                    flow = meta["flags"][0]
                    for case in meta["cases"]:
                        level, _ = F["conditions"][case]
                        file = root / f"{split}_{block}_{arm}_{option}_{case}.npz"
                        hashes.append(
                            hashlib.sha256(file.read_bytes()).hexdigest()
                            + "  "
                            + file.name
                        )
                        with np.load(file) as z:
                            d = dict(z)
                        if anchor is None:
                            anchor = d
                            target_min = expected_minimum(
                                d["natural_target"], d["rank"]
                            )
                        for k in (
                            "path",
                            "rank",
                            "risk",
                            "deadline",
                            "natural_target",
                            "b",
                            "customer_digest",
                        ):
                            np.testing.assert_array_equal(d[k], anchor[k])
                        other = d["rank"] != 2
                        np.testing.assert_array_equal(
                            d["quality"][other], anchor["quality"][other]
                        )
                        assert (d["quality"][~other] == level).all()
                        np.testing.assert_array_equal(
                            obs.setdefault(level, d["observations"]), d["observations"]
                        )
                        if case == "idle":
                            assert (
                                not d["volume"][~other].any()
                                and not d["u"][~other].any()
                            )
                        expected = (
                            d["natural_target"]
                            if flow == 0
                            else expected_trimmed(target_min)
                            if flow == 4
                            else target_min
                        )
                        np.testing.assert_array_equal(d["target"], expected)
                        if flow != 4:
                            np.testing.assert_array_equal(
                                abs(d["target"]), abs(d["natural_target"])
                            )
                        key = (arm, flow)
                        if key not in releases:
                            releases[key] = (
                                d["release_steps"],
                                release_metrics(d, arm == "legacy", flow),
                            )
                        np.testing.assert_array_equal(
                            releases[key][0], d["release_steps"]
                        )
                        t = d["target"]
                        if arm == "v2":
                            np.testing.assert_array_equal(
                                d["private"], abs(d["pos"]) * d["b"] * (t != 0)
                            )
                        else:
                            saved = (
                                d["risk"] * t**2 * d["deadline"]
                                + abs(d["pos"]) * cfg.target_penalty / cfg.reward_scale
                            )
                            np.testing.assert_allclose(
                                d["private"], saved * (t != 0), atol=0.02
                            )
                        keys = {
                            "split": split,
                            "block": block,
                            "arm": arm,
                            "case": case,
                            "option": option,
                        }
                        row = dict(**keys, **record(d, releases[key][1]))
                        rows.append(row)
                        prices.append(dict(**keys, **extrema(d)))
                        if arm == "v2":
                            data = components(d)
                            customer_groups[split, case, option].append(data)
                            metrics = list(group_metrics(data))
                            np.testing.assert_allclose(
                                metrics[0]["u"], row["customer"], atol=0.001
                            )
                            customer_blocks.extend(dict(**keys, **r) for r in metrics)
            price = np.column_stack(
                (np.full(F["markets"], cfg.start_price), anchor["path"][:, :-1])
            )
            np.testing.assert_allclose(
                (obs[1] - price) / cfg.signal_sd_low,
                (obs[2] - price) / cfg.signal_sd_high,
                atol=3e-5,
            )
            print("audited", split, block, flush=True)
    write("blocks.csv", rows)
    write("price_audit.csv", prices)
    write("customer_blocks.csv", customer_blocks)
    grouped = []
    for (split, case, option), parts in customer_groups.items():
        assert len(parts) == F["blocks"]
        data = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
        grouped.extend(
            dict(split=split, case=case, option=option, **r)
            for r in group_metrics(data)
        )
    write("customer_groups.csv", grouped)
    (D / "arrays.sha256").write_text("\n".join(hashes) + "\n")
    return rows


def summaries(rows):
    index = defaultdict(list)
    for r in rows:
        index[r["split"], r["arm"], r["case"], r["option"]].append(r)
    summary = []
    values = {}
    for (split, arm, case, option), group in index.items():
        assert [r["block"] for r in group] == list(range(F["blocks"]))
        fields = {k: np.array([r[k] for r in group]) for k in list(group[0])[5:]}
        values[split, arm, case, option] = fields
        row = {"split": split, "arm": arm, "case": case, "option": option}
        for k, v in fields.items():
            row[k] = v.sum() if k in ("pass", "original") else v.mean()
            if k in (
                "net0",
                "net1",
                "u0",
                "u1",
                "customer",
                "market",
                "lots",
                "signal",
            ):
                row[k + "_blocks"] = sum(v >= 0) if k == "signal" else sum(v > 0)
        summary.append(row)
    write("summary.csv", summary)
    contrasts = []

    def paired(split, arm, case, lhs, rhs, rhs_case=None):
        rhs_case = case if rhs_case is None else rhs_case
        left = values[split, arm, case, lhs]
        right = values[split, arm, rhs_case, rhs]
        for k in left:
            delta = left[k] - right[k]
            if np.isfinite(delta).all():
                contrasts.append(
                    {
                        "split": split,
                        "arm": arm,
                        "case": case,
                        "lhs": lhs,
                        "rhs": rhs,
                        "rhs_case": rhs_case,
                        "metric": k,
                        "mean": delta.mean(),
                        "se": delta.std(ddof=1) / np.sqrt(F["blocks"]),
                        "minimum": delta.min(),
                        "maximum": delta.max(),
                        "positive": sum(delta > 0),
                    }
                )

    for split in F["splits"]:
        for arm in F["contracts"]:
            for case in ("filtered_low", "filtered_high"):
                for flow in ("natural", "minimum", "coordinated"):
                    for rule in "BCD":
                        paired(split, arm, case, f"{rule}_{flow}", f"A_{flow}")
                    paired(split, arm, case, f"D_{flow}", f"B_{flow}")
                    paired(split, arm, case, f"D_{flow}", f"C_{flow}")
                    for rule in "ABCD":
                        paired(split, arm, case, f"{rule}_{flow}", f"A_{flow}", "idle")
                for rule in "ABCD":
                    paired(split, arm, case, f"{rule}_minimum", f"{rule}_natural")
                    paired(split, arm, case, f"{rule}_coordinated", f"{rule}_minimum")
                for rule in "AD":
                    paired(
                        split, arm, case, f"{rule}_coordinated", f"{rule}_independent"
                    )
                    paired(split, arm, case, f"{rule}_independent", f"{rule}_minimum")
                paired(split, arm, case, "D_independent", "A_independent")
                paired(split, arm, case, "A_natural", "A_customerA")
            for lhs, rhs in [
                ("A_minimum", "A_natural"),
                ("A_coordinated", "A_minimum"),
                ("A_coordinated", "A_independent"),
                ("A_independent", "A_minimum"),
                ("A_natural", "A_customerA"),
                ("A_priorTrimmed", "A_customerA"),
            ]:
                paired(split, arm, "idle", lhs, rhs)
    write("differences.csv", contrasts)
    for arm in F["contracts"]:
        for option, meta in F["options"].items():
            if "filtered_low" not in meta["cases"]:
                continue
            selected = [
                r
                for r in summary
                if r["arm"] == arm and r["option"] == option and r["case"] != "idle"
            ]
            print(
                arm,
                option,
                [int(r["pass"]) for r in selected],
                all(r["pass"] >= F["required"] for r in selected),
            )


if __name__ == "__main__":
    summaries(panel())
    print(stamp, "verified", flush=True)
