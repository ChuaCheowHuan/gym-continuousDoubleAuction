"""Audit all active prices and decompose v2 surplus. No simulation or selection."""

import csv
from collections import defaultdict

from analyse_economic import write
from economic_run import D, F, P, liquidation, np, root


def extrema(d):
    qmin, qmax, tmin, tmax, fee = (
        d[k] for k in ("quote_min", "quote_max", "trade_min", "trade_max", "fee_min")
    )
    fills = d["volume"].sum(1) > 0
    assert ((qmin > 0) & (qmin <= qmax)).all() and (fee >= 0).all()
    assert ((tmin > 0) == fills).all() and ((tmax > 0) == fills).all()
    assert (tmin <= tmax).all()
    assert (qmin[fills] <= tmin[fills]).all() and (qmax[fills] >= tmax[fills]).all()
    return {
        "quote_min": qmin.min(),
        "quote_max": qmax.max(),
        "trade_min": tmin[fills].min(),
        "trade_max": tmax.max(),
        "fee_min": fee.min(),
        "markets_traded": fills.sum(),
    }


def components(d):
    m = d["natural_target"] != 0
    data = {
        k: d[k][m].astype(float)
        for k in (
            "b",
            "quality",
            "target",
            "volume",
            "fill_steps",
            "last_tenth",
            "abspos",
            "private",
            "spread",
            "execution",
            "revalue",
            "fees",
            "charge",
            "u",
        )
    }
    np.testing.assert_allclose(data["private"], data["b"] * data["volume"])
    np.testing.assert_allclose(
        data["private"]
        - data["execution"]
        + data["revalue"]
        - data["fees"]
        - data["charge"],
        data["u"],
        atol=0.1,
    )
    for dist in F["stress"]:
        data[f"exit{dist}"] = data["u"] - liquidation(d, dist)[m]
    return data


def group_metrics(data):
    for field, levels in (("all", ["all"]), ("b", P["values"]), ("quality", [0, 1, 2])):
        for level in levels:
            mask = (
                np.ones_like(data["b"], dtype=bool)
                if field == "all"
                else data[field] == level
            )
            if not mask.any():
                continue
            x = {k: v[mask] for k, v in data.items()}
            vol = x["volume"]
            volume = vol.sum()
            # Static cost on the observed fills, including ex post revaluation.
            required = x["execution"] - x["revalue"] + x["fees"] + x["charge"]
            timing = {}
            if "fill_steps" in x:
                timing = {
                    "mean_fill_step": x["fill_steps"].sum() / volume
                    if volume
                    else np.nan,
                    "late_share": x["last_tenth"].sum() / volume if volume else np.nan,
                }
            yield dict(
                **timing,
                group=field,
                level=level,
                holders=len(vol),
                served=(vol > 0).mean(),
                completion=volume / abs(x["target"]).sum()
                if abs(x["target"]).sum()
                else np.nan,
                loss=(x["u"] < -0.02).mean(),
                median=np.median(x["u"]),
                p10=np.percentile(x["u"], 10),
                p90=np.percentile(x["u"], 90),
                **{
                    k: v.mean()
                    for k, v in x.items()
                    if k not in ("quality", "target", "b")
                },
                price_error=(x["execution"] - x["spread"]).mean(),
                before_inventory=(x["u"] + x["charge"]).mean(),
                exit32_without_benefit=(x["exit32"] - x["private"]).mean(),
                earned_per_lot=x["private"].sum() / volume if volume else np.nan,
                required_per_lot=required.sum() / volume if volume else np.nan,
            )


def analyse():
    prices, blocks, groups = [], [], defaultdict(list)
    with (D / "blocks.csv").open() as f:
        for row in csv.DictReader(f):
            keys = {k: row[k] for k in ("split", "block", "arm", "option", "case")}
            name = "_".join(keys.values()) + ".npz"
            with np.load(root / name) as archive:
                d = dict(archive)
            prices.append(dict(**keys, **extrema(d)))
            if row["arm"] == "v2":
                data = components(d)
                groups[row["split"], row["case"], row["option"]].append(data)
                metrics = list(group_metrics(data))
                np.testing.assert_allclose(
                    metrics[0]["u"], float(row["customer"]), atol=0.001
                )
                blocks.extend(dict(**keys, **r) for r in metrics)
    summary = []
    for (split, case, option), parts in groups.items():
        assert len(parts) == F["blocks"]
        data = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
        summary.extend(
            dict(split=split, case=case, option=option, **r)
            for r in group_metrics(data)
        )
    write("price_audit.csv", prices)
    write("customer_blocks.csv", blocks)
    write("customer_groups.csv", summary)
    print(len(prices), "price checks,", len(summary), "v2 groups")


if __name__ == "__main__":
    analyse()
