"""Static two-fill example on initial H mandates. No policy or learned input."""

import csv
from pathlib import Path
import sys
import numpy as np

rows = []
for path in sorted(Path(sys.argv[1]).glob("h_c_*_base.npz")):
    with np.load(path) as z:
        signed = z['lots'] * z['target']
        demand = abs(signed).sum(1)
        matches = (demand - abs(signed.sum(1))) // 2
        assert np.array_equal(
            matches, np.minimum(np.maximum(signed, 0).sum(1), np.maximum(-signed, 0).sum(1))
        )
        for width in (5, 16):
            bid, ask = 1000 - width, 1000 + width
            maker = ask - bid - 0.004 * (bid + ask)
            buy = width + 0.008 * ask
            sell = width + 0.008 * bid
            assert abs(buy + sell - maker - 24) < 1e-9
            for value in (0, 12, 24, 32, 48):
                accepted = (
                    matches if value > max(buy, sell) and maker > 0 else np.zeros_like(matches)
                )
                rows.append(
                    dict(
                        seed=path.stem.split('_')[2],
                        width=width,
                        benefit=value,
                        requested=demand.sum(),
                        opposing_pairs=matches.sum(),
                        accepted_pairs=accepted.sum(),
                        coverage=2 * accepted.sum() / demand.sum(),
                        maker_net=maker,
                        buyer_surplus=value - buy,
                        seller_surplus=value - sell,
                        joint_surplus_per_pair=2 * value - 24,
                        accepted_surplus=(2 * value - 24) * accepted.sum(),
                    )
                )
assert len(rows) == 50
with Path(__file__).with_name('frontier.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys())
    w.writeheader()
    w.writerows(rows)
print(
    [
        (r['seed'], r['requested'], r['opposing_pairs'], r['coverage'])
        for r in rows
        if r['width'] == 16 and r['benefit'] == 32
    ]
)
