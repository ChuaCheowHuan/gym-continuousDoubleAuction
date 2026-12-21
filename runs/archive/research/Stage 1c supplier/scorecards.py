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
    "# Supplier scorecards",
    "",
    f"[Interpretation and units](Reproduction.md) · [Full data]({DATA_LINK}/summary.csv)",
    "",
    "Each line is an eight-block comparison. Low and high use the filtered trader. Idle is a control. Tick amounts are rounded after averaging. The gates use unrounded values.",
]

for split in ("challenge", "development"):
    for arm in ("legacy", "v2"):
        group = [r for r in rows if r["split"] == split and r["arm"] == arm]
        lines += ["", f"## {split.title()} · {arm}"]

        def table(title, headers, fields):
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
                    "| "
                    + " | ".join([r["case"].replace("filtered_", ""), r["option"], *values])
                    + " |"
                )

        table(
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
            "Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.",
            "Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market",
            [(k, ",.0f") for k in ("u0", "u1", "s0_32", "s1_32", "customer", "signal", "market")],
        )
        table(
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
            "Two-sided coverage by third. The final column gives the average block median of executed customer lots.",
            "Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots",
            [(k + str(i), ".1%") for k in ("book", "coverage0_", "coverage1_") for i in (1, 2, 3)]
            + [("lots", ".1f")],
        )

(DOCUMENTATION / "Scorecards.md").write_text("\n".join(lines) + "\n", encoding="utf8")
