"""Produce human-readable scorecards from the audited summary."""

import csv
from pathlib import Path
from urllib.parse import quote

D = Path(__file__).resolve().parent
DOCUMENTATION = D.parents[3] / "docs" / "research" / D.name
DATA_LINK = "../../../runs/archive/research/" + quote(D.name)
with (D / "summary.csv").open() as f:
    rows = list(csv.DictReader(f))
lines = [
    "# Economic feasibility scorecards",
    "",
    f"[Interpretation and units](Reproduction.md) · [Full data]({DATA_LINK}/summary.csv)",
    "",
    "Each line is an eight-block comparison. A is the existing customer, D filters and considers waiting. Natural is unchanged. Matched balances requested quantity, with original holders retained in welfare denominators. Suppliers always use corrected supplier D. Low and high use the filtered trader. Idle is a control. Tick amounts are rounded after averaging. The gates use unrounded values.",
]


def table(lines, group, title, headers, fields):
    lines.extend(
        [
            "",
            title,
            "",
            "| Trader | Rule | " + headers + " |",
            "|---|---|" + "---:|" * len(fields),
        ]
    )
    for r in group:
        values = [format(float(r[k]), fmt) for k, fmt in fields]
        lines.append(
            "| " + " | ".join([r["case"].replace("filtered_", ""), r["option"], *values]) + " |"
        )


for split in ("challenge", "development"):
    for arm in ("legacy", "v2"):
        group = [r for r in rows if r["split"] == split and r["arm"] == arm]
        lines += ["", f"## {split.title()} · {arm}"]

        table(
            lines,
            group,
            "Demand and realized flow per market. Matched pairs are requested lots that have a counterpart, one side counted. Imbalance is absolute signed total.",
            "Gross requested | Trimmed | Net requested | Matched pairs | Executed | Net executed | Zero demand",
            [
                ("requested", ".1f"),
                ("trimmed", ".1f"),
                ("request_imbalance", ".1f"),
                ("matched_requested", ".1f"),
                ("customer_volume", ".1f"),
                ("executed_imbalance", ".1f"),
                ("zero_request", ".1%"),
            ],
        )
        table(
            lines,
            group,
            "Market totals per episode. Start with customer private benefit or avoided costs, then subtract all fees and each group inventory charge. Financial transfers between traders cancel.",
            "Benefit | Fees | Customer charge | Supplier charge | Signal charge | Market",
            [
                (k, ",.0f")
                for k in (
                    "benefit_total",
                    "fees",
                    "customer_charge_total",
                    "supplier_charge_total",
                    "signal_risk",
                    "market",
                )
            ],
        )
        table(
            lines,
            group,
            "Customer service and timing. Step numbers start at one. Late is the share of volume in steps 462 to 512. Exposure is mean absolute position. Risk is the contract-specific inventory charge.",
            "Served | Completion | First fill | Mean fill | Late | Exposure | Risk | Surplus | Exit 32",
            [
                ("customer_served", ".1%"),
                ("completion", ".1%"),
                ("first_step", ".1f"),
                ("fill_step", ".1f"),
                ("late_share", ".1%"),
                ("customer_abs", ".2f"),
                ("customer_risk", ",.0f"),
                ("customer", ",.0f"),
                ("customer32", ",.0f"),
            ],
        )
        table(
            lines,
            group,
            "Passing blocks out of eight. Each supplier must separately clear both wealth and surplus. Joint includes the signal safeguard.",
            "Net 0 | Net 1 | Surplus 0 | Surplus 1 | Customer | Market | Volume | Signal | Original | Joint",
            [
                (k + "_blocks", ".0f")
                for k in (
                    "net0",
                    "net1",
                    "u0",
                    "u1",
                    "customer",
                    "market",
                    "lots",
                    "signal",
                )
            ]
            + [("original", ".0f"), ("pass", ".0f")],
        )
        table(
            lines,
            group,
            "Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.",
            "Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market",
            [(k, ",.0f") for k in ("u0", "u1", "s0_32", "s1_32", "customer", "signal", "market")],
        )
        table(
            lines,
            group,
            "Average supplier economics and customer execution. Markout and customer execution distance are ticks per lot.",
            "Net | Risk | Markout | Passive lots | At bound | Customer distance | Served | Completion",
            [
                ("supplier_net", ",.0f"),
                ("supplier_risk", ",.0f"),
                ("supplier_mark5", ".2f"),
                ("supplier_volume", ".1f"),
                ("supplier_bound", ".2%"),
                ("customer_spread", ".2f"),
                ("customer_served", ".1%"),
                ("completion", ".1%"),
            ],
        )
        table(
            lines,
            group,
            "Two-sided coverage by third. The final column gives the average block median of executed customer lots.",
            "Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots",
            [(k + str(i), ".1%") for k in ("book", "coverage0_", "coverage1_") for i in (1, 2, 3)]
            + [("lots", ".1f")],
        )

(DOCUMENTATION / "Scorecards.md").write_text("\n".join(lines) + "\n", encoding="utf8")

with (D / "customer_groups.csv").open() as f:
    customers = list(csv.DictReader(f))
lines = [
    "# V2 customer accounts",
    "",
    f"[Definitions](Reproduction.md) · [Pooled results]({DATA_LINK}/customer_groups.csv) · [Individual blocks]({DATA_LINK}/customer_blocks.csv)",
    "",
    "Each row covers 512 markets. Every target holder counts, including customers who abstained. The trader column describes the separate signal trader. The customer information columns refer to each customer's own estimate. Deltas between these subgroups are descriptive.",
    "",
    "Read each account as private benefit less execution cost and taker fees, plus revaluation, less inventory cost. Execution is measured against true value at the start of the step. Revaluation captures subsequent price moves. Components and surplus are rounded separately.",
]
for split in ("challenge", "development"):
    lines += ["", f"## {split.title()}"]
    group = [r.copy() for r in customers if r["split"] == split and r["group"] == "all"]
    for row in group:
        for field, values in (("quality", [0, 1, 2]), ("b", [12, 24, 32, 48])):
            for level in values:
                (match,) = [
                    r
                    for r in customers
                    if r["split"] == split
                    and r["case"] == row["case"]
                    and r["option"] == row["option"]
                    and r["group"] == field
                    and int(r["level"]) == level
                ]
                row[field + str(level)] = match["u"]
    table(
        lines,
        group,
        "Ticks per customer",
        "Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32",
        [
            (k, ",.0f")
            for k in (
                "private",
                "execution",
                "fees",
                "revalue",
                "before_inventory",
                "charge",
                "u",
                "exit32",
            )
        ],
    )
    table(
        lines,
        group,
        "Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.",
        "Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot",
        [
            ("holders", ",.0f"),
            ("served", ".1%"),
            ("completion", ".1%"),
            ("loss", ".1%"),
            ("p10", ",.0f"),
            ("median", ",.0f"),
            ("p90", ",.0f"),
            ("earned_per_lot", ".1f"),
            ("required_per_lot", ".1f"),
        ],
    )
    table(
        lines,
        group,
        "Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.",
        "No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks",
        [(k, ",.0f") for k in ("quality0", "quality1", "quality2", "b12", "b24", "b32", "b48")],
    )
(DOCUMENTATION / "Customers.md").write_text("\n".join(lines) + "\n", encoding="utf8")
