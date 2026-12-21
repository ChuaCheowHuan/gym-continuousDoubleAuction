"""Verify every block and report paired outcomes. No simulator calls."""

from collections import defaultdict
import csv
import hashlib
import numpy as np
from stage1c import D, P, close_cost, capacity, cfg

stamp = hashlib.sha256(
    b''.join((D / f).read_bytes() for f in ('plan.json', 'Protocol.md', 'stage1c.py'))
).hexdigest()
root = D.parents[1] / 'stage1c' / stamp[:12]
rows = []
groups = defaultdict(list)
files = []
anchors = {}


def write(name, items):
    with (D / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(items[0]))
        w.writeheader()
        w.writerows(items)


def avg(a):
    return float(a.mean()) if len(a) else np.nan


def load(stem):
    f = root / (stem + '.npz')
    files.append(hashlib.sha256(f.read_bytes()).hexdigest() + '  ' + f.name)
    with np.load(f) as z:
        return dict(z)


def stress(d, fee, dist):
    costs = np.zeros_like(d['nav'])
    for i, seat in zip(*np.nonzero(d['pos'])):
        q = d['pos'][i, seat]
        side = int(q < 0)
        levels = zip(*(d[k][i, side] for k in ('owner', 'price', 'qty')))
        costs[i, seat] = close_cost(q, seat, float(d['path'][i, -1]), list(levels), fee, dist)
    return costs


for split in P['keys']:
    for case in P['cases'] if split == 'development' else ['primary']:
        for block in range(P['blocks']):
            for arm in P['contracts']:
                stem = f'{split}_{case}_{arm}_{block}'
                d = load(stem)
                if arm == 'legacy':
                    ref = d
                else:
                    for k in ('path', 'rank', 'target', 'deadline', 'quality', 'risk', 'b'):
                        np.testing.assert_array_equal(d[k], ref[k])
                if case == 'primary' and arm == 'legacy':
                    anchors[split, block] = d
                anchor = anchors[split, block]
                if case != 'flat':
                    np.testing.assert_array_equal(d['path'], anchor['path'])
                for k in ('rank', 'risk', 'deadline'):
                    np.testing.assert_array_equal(d[k], anchor[k])
                if case not in ('no_need', 'balanced'):
                    np.testing.assert_array_equal(d['target'], anchor['target'])
                m = d['target'] != 0
                r = d['rank']
                sup = r < 2
                sig = r == 2
                nav = d['nav']
                u = d['u']
                assert nav.shape == (P['markets'], 8) and not d['bad'].any()
                assert not d['pos'].sum(1).any()
                np.testing.assert_allclose((nav + d['fees']).sum(1), 0, atol=P['tolerance'])
                np.testing.assert_allclose(u, nav + d['private'] - d['charge'], atol=0.01)
                assert not (d['volume'][r >= 3] != abs(d['pos'][r >= 3])).any()
                np.testing.assert_array_equal(d['volume'].sum(1), d['passive'].sum(1))
                if arm == 'v2':
                    np.testing.assert_array_equal(d['private'], abs(d['pos']) * d['b'] * m)
                else:
                    saved = (
                        d['risk'] * d['target'] ** 2 * d['deadline']
                        + abs(d['pos']) * cfg.target_penalty / cfg.reward_scale
                    )
                    np.testing.assert_allclose(saved * m, d['private'], atol=0.02)
                assert (abs(d['pos'][m]) <= abs(d['target'][m])).all()
                if case == 'balanced':
                    assert not d['target'].sum(1).any()
                if case == 'no_need':
                    assert not m.any()
                if case == 'free':
                    assert not d['fees'].any()
                if case == 'no_signal':
                    assert not d['volume'][sig].any()
                if case == 'flat':
                    assert (d['path'] == cfg.start_price).all()
                if case == 'one':
                    assert not nav[r == 1].any()
                if case == 'lower' and arm == 'legacy':
                    with np.load(root / f'{split}_primary_{arm}_{block}.npz') as z:
                        for k in ('nav', 'u', 'pos', 'volume', 'path'):
                            np.testing.assert_array_equal(z[k], d[k])
                fee = cfg.taker_fee_bps / 10000 * {'free': 0, 'half': 0.5}.get(case, 1)
                vals = dict(split=split, case=case, arm=arm, block=block)
                vol = (d['volume'] * m).sum(1)
                for i in (0, 1):
                    vals[f'net{i}'] = avg(nav[r == i])
                    vals[f'u{i}'] = avg(u[r == i])
                vals.update(
                    customer_u=avg(u[m]), median_lots=np.median(vol), market_u=avg(u.sum(1))
                )
                vals['passed'] = int(
                    all(
                        vals[k] > 0
                        for k in (
                            'net0',
                            'net1',
                            'u0',
                            'u1',
                            'customer_u',
                            'median_lots',
                            'market_u',
                        )
                    )
                )
                vals.update(
                    customer_net=avg(nav[m]),
                    fraction_served=vol.sum() / max(1, abs(d['target']).sum()),
                    supplier_net=avg(nav[sup]),
                    supplier_u=avg(u[sup]),
                    signal_u=avg(u[sig]),
                    signal_net=avg(nav[sig]),
                    signal_fees=avg(d['fees'][sig]),
                    fees=avg(d['fees'].sum(1)),
                    pref=avg(d['private'].sum(1)),
                    risk=avg(d['charge'].sum(1)),
                    unavoidable_lots=avg(
                        np.array(
                            [
                                capacity(
                                    x,
                                    (1 if case == 'one' else 2) * P['bound']
                                    + cfg.position_cap * int(y > 0),
                                )
                                for x, y in zip(d['target'].sum(1), d['quality'][sig])
                            ]
                        )
                    ),
                    supplier_end=avg(abs(d['pos'][sup])),
                    supplier_abs=avg(d['abspos'][sup]),
                    bound_share=avg(d['capsteps'][sup]) / P['steps'],
                )
                for n, z in enumerate(np.array_split(d['trades'], 3, axis=1)):
                    vals['fills' + str(n)] = avg(z.sum(1))
                for dist in P['stress']:
                    cost = stress(d, fee, dist)
                    vals['supplier_net' + str(dist)] = avg((nav - cost)[sup])
                    vals['supplier_u' + str(dist)] = avg((u - cost)[sup])
                rows.append(vals)
                if case != 'primary':
                    continue
                masks = {'supplier': sup, 'signal': sig, 'customer': m}
                for i in range(3):
                    cat = d['quality'] == i
                    masks[f'signal_{i}'] = sig & cat
                    masks[f'customer_{i}'] = m & cat
                    masks[f'supplier_by_signal_{i}'] = sup & cat[sig][:, None]
                    masks[f'customer_by_signal_{i}'] = m & cat[sig][:, None]
                    g = cat[sig]
                    groups[split, arm, f'market_by_signal_{i}'].append(
                        np.stack(
                            [
                                a[g].sum(1)
                                for a in (nav, u, d['fees'], d['volume'], d['charge'], d['private'])
                            ],
                            1,
                        )
                    )
                for b in P['values']:
                    masks[f'b_{b}'] = m & (d['b'] == b)
                for name, mask in masks.items():
                    groups[split, arm, name].append(
                        np.stack(
                            [
                                a[mask]
                                for a in (nav, u, d['fees'], d['volume'], d['charge'], d['private'])
                            ],
                            1,
                        )
                    )
write('blocks.csv', rows)
summary = []
for key in dict.fromkeys((v['split'], v['case'], v['arm']) for v in rows):
    batch = [v for v in rows if tuple(v.values())[:3] == key]
    res = dict(zip(('split', 'case', 'arm'), key))
    res['passes'] = sum(v['passed'] for v in batch)
    for k in list(batch[0])[4:]:
        if k == 'passed':
            continue
        a = np.array([v[k] for v in batch])
        res[k] = a.mean()
        if k in ('market_u', 'customer_u', 'u0', 'u1', 'median_lots', 'net0', 'net1'):
            res[k + '_positive'] = sum(a > 0)
            res[k + '_se'] = a.std(ddof=1) / np.sqrt(len(a))
    summary.append(res)
write('summary.csv', summary)
out = []
for key, arr in groups.items():
    a = np.concatenate(arr)
    row = dict(zip(('split', 'arm', 'group'), key))
    row.update(
        n=len(a), loss=avg(a[:, 1] < -0.02), gain=avg(a[:, 1] > 0.02), p05=np.percentile(a[:, 1], 5)
    )
    row.update(zip(('net', 'u', 'fees', 'taken', 'risk', 'benefit'), a.mean(0)))
    out.append(row)
write('groups.csv', out)
(D / 'arrays.sha256').write_text('\n'.join(files) + '\n')
print(stamp, len(files), 'blocks verified')
