"""Integration checks against the saved Stage 1c results and the registration."""

import csv
import numpy as np
from stage1c import D, P, cfg


def test_registered_decisions():
    with (D / 'blocks.csv').open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == (len(P['cases']) + 1) * len(P['contracts']) * P['blocks']
    for r in rows:
        ok = all(
            float(r[k]) > 0
            for k in ['net0', 'net1', 'u0', 'u1', 'customer_u', 'market_u', 'median_lots']
        )
        assert int(r['passed']) == ok
        np.testing.assert_allclose(
            float(r['market_u']), float(r['pref']) - float(r['risk']) - float(r['fees']), atol=0.05
        )


def test_reference_per_block_and_deadline_mask():
    root = D.parents[1] / 'stage1c'
    paths = list(root.glob('*/development_primary_legacy_0.npz'))
    assert len(paths) == 1
    for block in range(P['blocks']):
        with (
            np.load(paths[0].parent / f'development_primary_legacy_{block}.npz') as a,
            np.load(paths[0].parent / f'development_free_v2_{block}.npz') as b,
        ):
            np.testing.assert_array_equal(a['path'], b['path'])
            target = a['target']
            mask = target != 0
            np.testing.assert_array_equal(a['private'][~mask], 0)
            idle = (
                a['risk'] * target**2 * a['deadline']
                + abs(target) * cfg.target_penalty / cfg.reward_scale
            )
            loss = abs(target - a['pos']) * cfg.target_penalty / cfg.reward_scale
            np.testing.assert_allclose(a['private'][mask], (idle - loss)[mask], atol=0.02)
