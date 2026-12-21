"""Run from packages/cda_selfplay, passing the replay output directory."""

import csv
import sys
import hashlib
from pathlib import Path
import numpy as np

root = Path(sys.argv[1])
out = Path(__file__).resolve().parent
rows = []
hashes = []
with (out.parents[3] / '.worktree/wt-option-b/packages/cda_selfplay/docs/stage2_option_h_execution.csv').open() as f:
    prior = {
        (r['phase'], int(r['seed'])): r
        for r in csv.DictReader(f)
        if r['phase'] == r['signals'] == r['fees'] and int(r['random']) == 0
    }


def read(path):
    hashes.append((path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
    with np.load(path) as z:
        return dict(z)


def ratio(x, y):
    return x / y if y else np.nan


for path in sorted(root.glob('*_base.npz')):
    arm, phase, seed, _ = path.stem.split('_')
    base = read(path)
    if arm == 'h':
        ref = prior[phase, int(seed)]
        np.testing.assert_allclose(
            np.nanmean(base['completion']), float(ref['completion']), atol=1e-6
        )
        np.testing.assert_allclose(np.median(base['rate']), float(ref['median_rate']), atol=1e-6)
    paths = sorted(root.glob(f'{arm}_{phase}_{seed}_*.npz'))
    assert len(paths) == (13 if phase == 'c' else 3)
    for file in paths:
        case = file.stem.split('_', 3)[3]
        d = base if case == 'base' else read(file)
        for k in ('value', 'target', 'quality', 'lots', 'risk', 'deadline', 'eligible_rank'):
            np.testing.assert_array_equal(d[k], base[k])
        assert d['nav'].shape == (64, 8)
        np.testing.assert_allclose((d['nav'] + d['fees']).sum(1), 0, atol=0.5)
        e = d['eligible_rank']
        t = d['target'] == 1
        pair = e.max(1, keepdims=True) >= 2
        present = e.max(1, keepdims=True) >= 1
        for group, m in dict(
            all=e >= 0,
            first=e == 1,
            pair=(e == 1) & pair,
            second=e == 2,
            target=t,
            high=(~t) & (d['quality'] == 2),
            none=e > 0,
            exposed=t & present,
            other=(e != 1) & present,
            free=~t,
        ).items():
            r = dict(
                arm=arm,
                phase=phase,
                seed=seed,
                case=case,
                group=group,
                n=m.sum(),
                rate50=np.median(d['rate'][:, 0]),
                floor_count=d['floor'][:, 0].sum(),
                completion=np.nanmean(d['completion'][m]) if (t & m).any() else np.nan,
                exact=d['exact'][m & t].mean() if (t & m).any() else np.nan,
                gap=d['gap'][m & t].mean() if (t & m).any() else np.nan,
            )
            for k in 'nav utility vs_idle passive taker fees passive_net aggressive_net mark5 market_lots abs_pos cap_steps small small_hits small_lots maker two'.split():
                r[k] = d[k][m].mean(dtype=float)
            r.update(
                profit=(d['nav'][m] > 0).mean(),
                benefit=(d['vs_idle'][m] > 0.02).mean(),
                median_nav=np.median(d['nav'][m]),
                off_share=d['off'][m].mean() / 512,
                hit_rate=ratio(r['small_hits'], r['small']),
                lot_share=ratio(r['small_lots'], r['market_lots']),
                mark_per=ratio(r['mark5'], r['passive']),
                abs_end=abs(d['end_pos'][m]).mean(),
                delta_nav=(d['nav'][m] - base['nav'][m]).mean(),
                delta_u=(d['utility'][m] - base['utility'][m]).mean(),
            )
            rows.append(r)
assert len(hashes) == 126


def write(name, items):
    with (out / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=items[0].keys())
        w.writeheader()
        w.writerows(items)


write('seeds.csv', rows)
items = []
for key in sorted(set(tuple(r[k] for k in ('arm', 'phase', 'case', 'group')) for r in rows)):
    batch = [r for r in rows if tuple(r[k] for k in ('arm', 'phase', 'case', 'group')) == key]
    v = dict(zip(('arm', 'phase', 'case', 'group'), key))
    v.update(seeds=len(batch), total_n=sum(r['n'] for r in batch))
    for k in list(rows[0])[6:]:
        v[k] = np.mean([r[k] for r in batch])
        if k in ('nav', 'utility', 'vs_idle', 'delta_nav', 'delta_u', 'completion'):
            vals = [r[k] for r in batch]
            v[k + '_positive_seeds'] = sum(x > 0 for x in vals)
            v[k + '_min'] = min(vals)
            v[k + '_max'] = max(vals)
    items.append(v)
write('means.csv', items)
(out / 'arrays.sha256').write_text(
    ''.join(f'{digest}  {name}\n' for name, digest in sorted(hashes))
)
print(len(hashes), 'replays verified')
