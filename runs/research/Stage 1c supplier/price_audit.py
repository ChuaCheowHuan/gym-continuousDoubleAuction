"""Post-run checks on observable price failures. No episodes excluded."""

import csv
from pathlib import Path
import numpy as np

D = Path(__file__).resolve().parent
root = D.parents[1] / "stage1c-supplier/3064955119db"


def audit(data):
    px = np.where(data["qty"] > 0, data["price"], np.nan)
    return dict(
        min_close=np.nanmin(px),
        max_close=np.nanmax(px),
        nonpositive=int((px <= 0).any((1, 2)).sum()),
        negative_fees=int((data["fees"] < 0).any(1).sum()),
    )


if __name__ == "__main__":
    rows = []
    with (D / "blocks.csv").open() as f:
        for r in csv.DictReader(f):
            keys = {k: r[k] for k in ("split", "block", "arm", "option", "case")}
            with np.load(root / ("_".join(keys.values()) + ".npz")) as data:
                rows.append(dict(**keys, **audit(data)))
    with (D / "price_audit.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
