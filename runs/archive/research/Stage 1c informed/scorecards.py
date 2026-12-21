"""Build readable scorecards from the audited block summaries."""

import csv
from pathlib import Path
from urllib.parse import quote

D = Path(__file__).resolve().parent
DOCUMENTATION = D.parents[3] / "docs" / "research" / D.name
DATA_LINK = "../../../runs/archive/research/" + quote(D.name)
with (D / "summary.csv").open() as f:
    rows = list(csv.DictReader(f))
lines = [
    "# Informed participation and demand-flow scorecards",
    "",
    f"[Interpretation](Reproduction.md) | [Full summary]({DATA_LINK}/summary.csv) | [Paired changes]({DATA_LINK}/differences.csv)",
    "",
    "A is the existing filtered signal trader (idle rows are off). B considers waiting, C allows for modeled exit cost and D combines both. Suppliers and customers are corrected D, except the A-customer controls. Each line aggregates eight blocks. All registered gate counts use unrounded values.",
]


def table(group, title, fields):
    lines.extend(
        [
            "",
            title,
            "",
            "| Flow / rule | Signal | " + " | ".join(name for name, _, _ in fields) + " |",
            "|---|---|" + "---:|" * len(fields),
        ]
    )
    for r in group:
        amounts = [format(float(r[key]), fmt) for _, key, fmt in fields]
        lines.append("| " + " | ".join([r["option"], r["case"], *amounts]) + " |")


for split in ("challenge", "development"):
    for arm in ("legacy", "v2"):
        group = [r for r in rows if r["split"] == split and r["arm"] == arm]
        lines += ["", f"## {split.title()} / {arm}"]
        table(
            group,
            "Joint and component gate counts out of eight. Idle counts are diagnostic.",
            [
                (name, key, ".0f")
                for name, key in [
                    ("Net S0", "net0_blocks"),
                    ("Net S1", "net1_blocks"),
                    ("U S0", "u0_blocks"),
                    ("U S1", "u1_blocks"),
                    ("Customer", "customer_blocks"),
                    ("Market", "market_blocks"),
                    ("Volume", "lots_blocks"),
                    ("Signal", "signal_blocks"),
                    ("Original", "original"),
                    ("Joint", "pass"),
                ]
            ],
        )
        table(
            group,
            "Informed participation. Direct costs combine its taker fees, corresponding maker fees and its inventory charge.",
            [
                (name, key, fmt)
                for name, key, fmt in [
                    ("Lots", "signal_lots", ".1f"),
                    ("Signal / customer volume", "signal_customer_volume_ratio", ".2f"),
                    ("Trade share", "signal_participation", ".1%"),
                    ("Turns", "hits", ".1f"),
                    ("Reversals", "flips", ".1f"),
                    ("Net", "signal_net", ",.0f"),
                    ("Risk", "signal_risk", ",.0f"),
                    ("Taker fee", "signal_fees", ",.0f"),
                    ("Maker fee", "signal_maker_fees", ",.0f"),
                    ("Direct cost", "signal_direct_cost", ",.0f"),
                    ("Surplus", "signal", ",.0f"),
                    ("Exit 32", "signal32", ",.0f"),
                ]
            ],
        )
        table(
            group,
            "Demand and arrivals. Quantities per market. Release steps start at zero. Fill steps start at one. Pair shares are calculated over corresponding requested buy/sell lots.",
            [
                (name, key, fmt)
                for name, key, fmt in [
                    ("Gross", "requested", ".1f"),
                    ("Trimmed", "trimmed", ".1f"),
                    ("Net", "request_imbalance", ".1f"),
                    ("Release step", "release_step", ".1f"),
                    ("Paired release", "paired_release_share", ".1%"),
                    ("Paired gap", "paired_release_gap", ".1f"),
                    ("Customer lots", "customer_volume", ".1f"),
                    ("Executed net", "executed_imbalance", ".1f"),
                    ("Completion", "completion", ".1%"),
                    ("Served", "customer_served", ".1%"),
                    ("Fill step", "fill_step", ".1f"),
                    ("Late share", "late_share", ".1%"),
                ]
            ],
        )
        table(
            group,
            "Participant and aggregate surplus in ticks. Supplier columns average each supplier separately where indexed.",
            [
                (name, key, ",.0f")
                for name, key in [
                    ("Supplier 0", "u0"),
                    ("Supplier 1", "u1"),
                    ("Supplier net", "supplier_net"),
                    ("Supplier risk", "supplier_risk"),
                    ("Supplier 32", "supplier32"),
                    ("Customer", "customer"),
                    ("Customer 32", "customer32"),
                    ("Market", "market"),
                    ("Market 16", "market16"),
                    ("Market 32", "market32"),
                ]
            ],
        )
        table(
            group,
            "Market accounting in ticks per episode. Net transfers cancel across seats.",
            [
                (name, key, ",.0f")
                for name, key in [
                    ("Benefit", "benefit_total"),
                    ("Fees", "fees"),
                    ("Customer risk", "customer_charge_total"),
                    ("Supplier risk", "supplier_charge_total"),
                    ("Signal risk", "signal_risk"),
                    ("Market", "market"),
                    (
                        "Market ex signal direct costs",
                        "market_without_signal_direct_cost",
                    ),
                ]
            ],
        )
(DOCUMENTATION / "Scorecards.md").write_text("\n".join(lines) + "\n", encoding="utf8")

with (D / "customer_groups.csv").open() as f:
    customers = list(csv.DictReader(f))
lines = [
    "# V2 customer accounts",
    "",
    f"[Pooled accounts by benefit and quality]({DATA_LINK}/customer_groups.csv) | [Block accounts]({DATA_LINK}/customer_blocks.csv)",
    "",
    "Each row includes every original target holder across 512 markets. Means in ticks per holder; required value per lot is break-even at the observed fills.",
]
for split in ("challenge", "development"):
    lines += ["", f"## {split.title()}"]
    group = [r.copy() for r in customers if r["split"] == split and r["group"] == "all"]
    for r in group:
        for field, levels in [("b", (12, 24, 32, 48)), ("quality", (0, 1, 2))]:
            for level in levels:
                (match,) = [
                    x
                    for x in customers
                    if x["split"] == split
                    and x["case"] == r["case"]
                    and x["option"] == r["option"]
                    and x["group"] == field
                    and int(x["level"]) == level
                ]
                r[f"{field}{level}"] = match["u"]
    table(
        group,
        "Customer economics and settlement.",
        [
            (name, key, ",.0f")
            for name, key in [
                ("Benefit", "private"),
                ("Execution", "execution"),
                ("Fees", "fees"),
                ("Revaluation", "revalue"),
                ("Risk", "charge"),
                ("Surplus", "u"),
                ("Exit 16", "exit16"),
                ("Exit 32", "exit32"),
                ("32 without benefit", "exit32_without_benefit"),
            ]
        ],
    )
    table(
        group,
        "Participation and value tiers.",
        [
            (name, key, fmt)
            for name, key, fmt in [
                ("Service", "served", ".1%"),
                ("Completion", "completion", ".1%"),
                ("Loss", "loss", ".1%"),
                ("Earned/lot", "earned_per_lot", ".1f"),
                ("Required/lot", "required_per_lot", ".1f"),
                ("12", "b12", ",.0f"),
                ("24", "b24", ",.0f"),
                ("32", "b32", ",.0f"),
                ("48", "b48", ",.0f"),
                ("None", "quality0", ",.0f"),
                ("Low", "quality1", ",.0f"),
                ("High", "quality2", ",.0f"),
            ]
        ],
    )
(DOCUMENTATION / "Customers.md").write_text("\n".join(lines) + "\n", encoding="utf8")
