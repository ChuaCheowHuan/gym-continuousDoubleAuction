"""Audit matched inputs and outcomes. Compute gate decisions and paired effects."""

import csv

from economic_run import D, F, cfg, hashlib, liquidation, np, root, stamp


def write(name, rows):
    with (D / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def gates(metrics, signal):
    original = int(all(x > 0 for x in metrics.values()))
    return original, int(original and signal >= 0)


def qualifies(counts):
    return all(
        counts[split, case] >= F["required"]
        for split in F["splits"]
        for case in F["conditions"]
        if case != "idle"
    )


def record(d):
    r = d["rank"]
    m = d["natural_target"] != 0
    s = r == 2
    a = r < 2
    nav = d["nav"]
    u = d["u"]
    vol = d["volume"]
    assert nav.shape == (F["markets"], 8) and not d["bad"].any()
    np.testing.assert_allclose((nav + d["fees"]).sum(1), 0, atol=0.5)
    np.testing.assert_allclose(u, nav + d["private"] - d["charge"], atol=0.02)
    np.testing.assert_array_equal(vol.sum(1), d["passive"].sum(1))
    np.testing.assert_array_equal(abs(d["fills"]).sum(1), vol[s])
    np.testing.assert_array_equal(d["fills"].sum(1), d["pos"][s])
    np.testing.assert_array_equal(abs(d["pos"][m]), vol[m])
    np.testing.assert_array_equal(d["pos"].sum(1), 0)
    assert np.all(abs(d["pos"][a]) <= 20)
    assert np.all((d["first"][m] == 513) == (vol[m] == 0))
    np.testing.assert_allclose(
        d["abspos"][m] * 512, 513 * vol[m] - d["fill_steps"][m], atol=0.01
    )
    assert np.all(d["last_tenth"][m] <= vol[m])
    for fills, n in zip(d["fills"], d["flips"]):
        assert np.count_nonzero(np.diff(np.sign(fills[fills != 0]))) == n

    def mean(x):
        return float(np.mean(x, dtype=float))

    # Only the two suppliers post. Financial transfers before fees cancel exactly.
    gross = nav + d["fees"]
    assert not d["passive"][~a].any()
    assert not vol[a].any()
    signal_transfer = -gross[s] / 2
    customer_transfer = -(gross * m).sum(1) / 2
    np.testing.assert_allclose(
        signal_transfer + customer_transfer, (gross * a).sum(1) / 2, atol=0.25
    )
    v = {
        "net0": mean(nav[r == 0]),
        "net1": mean(nav[r == 1]),
        "u0": mean(u[r == 0]),
        "u1": mean(u[r == 1]),
        "customer": mean(u[m]),
        "lots": float(np.median((vol * m).sum(1))),
        "market": mean(u.sum(1)),
    }
    v["original"], v["pass"] = gates(v, mean(u[s]))
    np.testing.assert_allclose(d["marks"].sum(1) + d["fees"].sum(1), 0, atol=0.5)
    np.testing.assert_allclose(d["spread"].sum(1), 0, atol=0.5)
    np.testing.assert_allclose(d["marks"][s], d["mark"], atol=0.25)
    assert np.all((d["bound"] >= 0) & (d["bound"] <= 1))
    for group in ("coverage", "bookcover"):
        assert np.all((d[group] >= 0) & (d[group] <= 1))

    def ratio(x, y):
        return float(x.sum() / y.sum()) if y.sum() else np.nan

    for idx in (0, 1):
        seat = r == idx
        for name in ("bound", "fees", "passive", "charge", "abspos"):
            v[name + str(idx)] = mean(d[name][seat])
        v[f"mark5_{idx}"] = ratio(d["marks"][seat], d["passive"][seat])
        for third in range(3):
            v[f"coverage{idx}_{third + 1}"] = mean(d["coverage"][:, third, :][seat])
    for third in range(3):
        v[f"book{third + 1}"] = mean(d["bookcover"][:, third])
    budget = d["private"].sum(1) - d["fees"].sum(1) - d["charge"].sum(1)
    np.testing.assert_allclose(budget, u.sum(1), atol=0.5)
    requested = abs(d["target"]).sum(1)
    natural_gross = abs(d["natural_target"]).sum(1)
    net_request = abs(d["target"].sum(1))
    v.update(
        requested=mean(requested),
        trimmed=mean(natural_gross - requested),
        natural_imbalance=mean(abs(d["natural_target"].sum(1))),
        request_imbalance=mean(net_request),
        matched_requested=mean((requested - net_request) / 2),
        zero_request=mean(requested == 0),
        executed_imbalance=mean(abs((d["pos"] * m).sum(1))),
        customer_volume=mean((vol * m).sum(1)),
        no_request_holders=mean(d["target"][m] == 0),
        benefit_per_lot=ratio(d["private"][m], vol[m]),
        customer_break_even_per_lot=ratio((d["private"] - u)[m], vol[m]),
        market_break_even_per_lot=ratio(
            d["fees"].sum(1) + d["charge"].sum(1), (vol * m).sum(1)
        ),
        market_without_customer_risk=mean(u.sum(1) + (d["charge"] * m).sum(1)),
        benefit_total=mean(d["private"].sum(1)),
        customer_charge_total=mean((d["charge"] * m).sum(1)),
        supplier_charge_total=mean((d["charge"] * a).sum(1)),
        customer_total=mean((u * m).sum(1)),
        supplier_mark5=ratio(d["marks"][a], d["passive"][a]),
        supplier_bound=mean(d["bound"][a]),
        fill_step=ratio(d["fill_steps"][m], vol[m]),
        first_step=mean(d["first"][m & (vol > 0)]),
        late_share=ratio(d["last_tenth"][m], vol[m]),
        customer_abs=mean(d["abspos"][m]),
        customer_spread=ratio(d["spread"][m], vol[m]),
        customer_fees=mean(d["fees"][m]),
        customer_served=mean(vol[m] > 0),
        completion=ratio(vol[m], abs(d["target"][m])),
        signal_spread=ratio(d["spread"][s], vol[s]),
    )
    v.update(
        signal=mean(u[s]),
        signal_net=mean(nav[s]),
        signal_risk=mean(d["charge"][s]),
        signal_fees=mean(d["fees"][s]),
        signal_lots=mean(vol[s]),
        signal_abs=mean(d["abspos"][s]),
        flips=mean(d["flips"]),
        hits=mean(d["hits"]),
        mark5=d["mark"].sum() / vol[s].sum() if vol[s].sum() else np.nan,
        supplier=mean(u[a]),
        supplier_net=mean(nav[a]),
        supplier_fees=mean(d["fees"][a]),
        from_customers=mean(customer_transfer),
        from_signal=mean(signal_transfer),
        supplier_risk=mean(d["charge"][a]),
        supplier_abs=mean(d["abspos"][a]),
        supplier_volume=mean(d["passive"][a]),
        supplier_end=mean(abs(d["pos"][a])),
        customer_net=mean(nav[m]),
        customer_risk=mean(d["charge"][m]),
        customer_private=mean(d["private"][m]),
        customer_loss=mean(u[m] < -0.02),
        signal_loss=mean(u[s] < -0.02),
        fees=mean(d["fees"].sum(1)),
        rmse=mean(d["rmse"]) if vol[s].sum() else np.nan,
    )
    for dist in F["stress"]:
        cost = liquidation(d, dist)
        v["market" + str(dist)] = mean((u - cost).sum(1))
        for label, mask in [
            ("supplier", a),
            ("s0_", r == 0),
            ("s1_", r == 1),
            ("signal", s),
            ("customer", m),
        ]:
            v[label + str(dist)] = mean((u - cost)[mask])
    return v


if __name__ == "__main__":
    rows = []
    hashes = []
    for split in F["splits"]:
        for block in range(F["blocks"]):
            obs = {}
            targets = {}
            for arm in F["contracts"]:
                for option in F["options"]:
                    for case, (level, _filtered) in F["conditions"].items():
                        file = root / f"{split}_{block}_{arm}_{option}_{case}.npz"
                        hashes.append(
                            hashlib.sha256(file.read_bytes()).hexdigest()
                            + "  "
                            + file.name
                        )
                        with np.load(file) as z:
                            d = dict(z)
                        other = d["rank"] != 2
                        if case == "idle":
                            assert not d["volume"][~other].any()
                            assert not d["u"][~other].any()
                            if arm == "legacy" and option == "A_natural":
                                anchor = d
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
                        np.testing.assert_array_equal(
                            d["quality"][other], anchor["quality"][other]
                        )
                        assert (d["quality"][~other] == level).all()
                        np.testing.assert_array_equal(
                            obs.setdefault(level, d["observations"]), d["observations"]
                        )
                        if option.endswith("_matched"):
                            assert not d["target"].sum(1).any()
                            assert np.all(abs(d["target"]) <= abs(d["natural_target"]))
                        else:
                            np.testing.assert_array_equal(
                                d["target"], d["natural_target"]
                            )
                        np.testing.assert_array_equal(
                            d["target"],
                            targets.setdefault(option.split("_")[1], d["target"]),
                        )
                        if arm == "v2":
                            np.testing.assert_array_equal(
                                d["private"],
                                abs(d["pos"]) * d["b"] * (d["target"] != 0),
                            )
                        else:
                            t = d["target"]
                            saved = (
                                d["risk"] * t**2 * d["deadline"]
                                + abs(d["pos"]) * cfg.target_penalty / cfg.reward_scale
                            )
                            np.testing.assert_allclose(
                                d["private"], saved * (t != 0), atol=0.02
                            )
                        rows.append(
                            dict(
                                split=split,
                                block=block,
                                arm=arm,
                                case=case,
                                option=option,
                                **record(d),
                            )
                        )
            price = np.column_stack(
                (np.full(F["markets"], cfg.start_price), anchor["path"][:, :-1])
            )
            np.testing.assert_allclose(
                (obs[1] - price) / cfg.signal_sd_low,
                (obs[2] - price) / cfg.signal_sd_high,
                atol=3e-5,
            )
    write("blocks.csv", rows)
    summary = []
    diff = []
    for split in F["splits"]:
        for arm in F["contracts"]:
            for case in F["conditions"]:
                cases = {}
                for option in F["options"]:
                    selection = [
                        r
                        for r in rows
                        if (r["split"], r["arm"], r["case"], r["option"])
                        == (split, arm, case, option)
                    ]
                    assert [r["block"] for r in selection] == list(range(F["blocks"]))
                    vals = {
                        k: np.array([r[k] for r in selection])
                        for k in list(selection[0])[5:]
                    }
                    cases[option] = vals
                    res = {"split": split, "arm": arm, "case": case, "option": option}
                    for k, x in vals.items():
                        res[k] = x.sum() if k in ("pass", "original") else x.mean()
                        if k in (
                            "signal",
                            "net0",
                            "net1",
                            "u0",
                            "u1",
                            "market",
                            "customer",
                            "lots",
                        ):
                            res[k + "_blocks"] = (
                                sum(x >= 0) if k == "signal" else sum(x > 0)
                            )
                    summary.append(res)
                for k in vals:
                    a, b, c, d = [cases[o][k] for o in F["options"]]
                    for contrast, delta in [
                        ("A matched-natural", b - a),
                        ("D matched-natural", d - c),
                        ("D-A natural", c - a),
                        ("D-A matched", d - b),
                        ("interaction", d - c - b + a),
                    ]:
                        if np.isfinite(delta).all():
                            diff.append(
                                {
                                    "split": split,
                                    "arm": arm,
                                    "case": case,
                                    "contrast": contrast,
                                    "metric": k,
                                    "mean": delta.mean(),
                                    "se": delta.std(ddof=1) / np.sqrt(len(delta)),
                                    "minimum": delta.min(),
                                    "maximum": delta.max(),
                                    "positive": sum(delta > 0),
                                }
                            )
    for arm in F["contracts"]:
        for option in F["options"]:
            counts = {
                (r["split"], r["case"]): r["pass"]
                for r in summary
                if r["arm"] == arm and r["option"] == option
            }
            print(arm, option, qualifies(counts))
    write("summary.csv", summary)
    write("differences.csv", diff)
    (D / "arrays.sha256").write_text("\n".join(hashes) + "\n")
    print(stamp, len(rows), "verified")
