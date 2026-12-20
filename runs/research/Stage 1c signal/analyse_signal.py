"""Audit matched inputs and outcomes. Compute gate decisions and paired effects."""

import csv
from signal_run import root, stamp, D, F, cfg, liquidation, np, hashlib


def write(name, rows):
    with (D / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def record(d):
    r = d['rank']
    m = d['target'] != 0
    s = r == 2
    a = r < 2
    nav = d['nav']
    u = d['u']
    vol = d['volume']
    assert nav.shape == (F['markets'], 8) and not d['bad'].any()
    np.testing.assert_allclose((nav + d['fees']).sum(1), 0, atol=0.5)
    np.testing.assert_allclose(u, nav + d['private'] - d['charge'], atol=0.02)
    np.testing.assert_array_equal(vol.sum(1), d['passive'].sum(1))
    np.testing.assert_array_equal(abs(d['fills']).sum(1), vol[s])
    np.testing.assert_array_equal(d['fills'].sum(1), d['pos'][s])
    np.testing.assert_array_equal(abs(d['pos'][m]), vol[m])
    np.testing.assert_array_equal(d['pos'].sum(1), 0)
    assert np.all(abs(d['pos'][a]) <= 20)
    for fills, n in zip(d['fills'], d['flips']):
        assert np.count_nonzero(np.diff(np.sign(fills[fills != 0]))) == n

    def mean(x):
        return float(np.mean(x, dtype=float))

    # Only the two suppliers post. Financial transfers before fees cancel exactly.
    gross = nav + d['fees']
    assert not d['passive'][~a].any()
    assert not vol[a].any()
    signal_transfer = -gross[s] / 2
    customer_transfer = -(gross * m).sum(1) / 2
    np.testing.assert_allclose(
        signal_transfer + customer_transfer, (gross * a).sum(1) / 2, atol=0.25
    )
    v = dict(
        net0=mean(nav[r == 0]),
        net1=mean(nav[r == 1]),
        u0=mean(u[r == 0]),
        u1=mean(u[r == 1]),
        customer=mean(u[m]),
        lots=float(np.median((vol * m).sum(1))),
        market=mean(u.sum(1)),
    )
    v['original'] = int(all(x > 0 for x in v.values()))
    v.update(
        signal=mean(u[s]),
        signal_net=mean(nav[s]),
        signal_risk=mean(d['charge'][s]),
        signal_fees=mean(d['fees'][s]),
        signal_lots=mean(vol[s]),
        signal_abs=mean(d['abspos'][s]),
        flips=mean(d['flips']),
        hits=mean(d['hits']),
        mark5=d['mark'].sum() / vol[s].sum() if vol[s].sum() else np.nan,
        supplier=mean(u[a]),
        supplier_net=mean(nav[a]),
        supplier_fees=mean(d['fees'][a]),
        from_customers=mean(customer_transfer),
        from_signal=mean(signal_transfer),
        supplier_risk=mean(d['charge'][a]),
        supplier_abs=mean(d['abspos'][a]),
        supplier_volume=mean(d['passive'][a]),
        supplier_end=mean(abs(d['pos'][a])),
        customer_net=mean(nav[m]),
        customer_risk=mean(d['charge'][m]),
        customer_private=mean(d['private'][m]),
        customer_loss=mean(u[m] < -0.02),
        signal_loss=mean(u[s] < -0.02),
        fees=mean(d['fees'].sum(1)),
        rmse=mean(d['rmse']) if vol[s].sum() else np.nan,
    )
    v['pass'] = int(v['original'] and v['signal'] >= 0)
    for dist in F['stress']:
        cost = liquidation(d, dist)
        for label, mask in [('supplier', a), ('signal', s), ('customer', m)]:
            v[label + str(dist)] = mean((u - cost)[mask])
    return v


rows = []
hashes = []
for split in F['splits']:
    for block in range(F['blocks']):
        obs = {}
        for arm in F['contracts']:
            for case, (level, _filtered) in F['conditions'].items():
                file = root / f'{split}_{block}_{arm}_{case}.npz'
                hashes.append(hashlib.sha256(file.read_bytes()).hexdigest() + '  ' + file.name)
                with np.load(file) as z:
                    d = dict(z)
                other = d['rank'] != 2
                if case == 'idle':
                    assert not d['volume'][~other].any()
                    assert not d['u'][~other].any()
                    if arm == 'legacy':
                        anchor = d
                for k in ('path', 'rank', 'risk', 'deadline', 'target', 'b', 'customer_digest'):
                    np.testing.assert_array_equal(d[k], anchor[k])
                np.testing.assert_array_equal(d['quality'][other], anchor['quality'][other])
                assert (d['quality'][~other] == level).all()
                np.testing.assert_array_equal(
                    obs.setdefault(level, d['observations']), d['observations']
                )
                if arm == 'v2':
                    np.testing.assert_array_equal(
                        d['private'], abs(d['pos']) * d['b'] * (d['target'] != 0)
                    )
                else:
                    t = d['target']
                    saved = (
                        d['risk'] * t**2 * d['deadline']
                        + abs(d['pos']) * cfg.target_penalty / cfg.reward_scale
                    )
                    np.testing.assert_allclose(d['private'], saved * (t != 0), atol=0.02)
                rows.append(dict(split=split, block=block, arm=arm, case=case, **record(d)))
        price = np.column_stack((np.full(F['markets'], cfg.start_price), anchor['path'][:, :-1]))
        np.testing.assert_allclose(
            (obs[1] - price) / cfg.signal_sd_low, (obs[2] - price) / cfg.signal_sd_high, atol=3e-5
        )
write('blocks.csv', rows)
summary = []
diff = []
for split in F['splits']:
    for arm in F['contracts']:
        cases = {}
        for case in F['conditions']:
            selection = [r for r in rows if (r['split'], r['arm'], r['case']) == (split, arm, case)]
            vals = {k: np.array([r[k] for r in selection]) for k in list(selection[0])[4:]}
            cases[case] = vals
            res = dict(split=split, arm=arm, case=case)
            for k, x in vals.items():
                res[k] = x.sum() if k in ('pass', 'original') else x.mean()
                if k in ('signal', 'net0', 'net1', 'u0', 'u1', 'market', 'customer', 'lots'):
                    res[k + '_blocks'] = sum(x >= 0) if k == 'signal' else sum(x > 0)
            summary.append(res)
        for case in ('filtered_low', 'filtered_high'):
            for baseline in (case.replace('filtered', 'raw'), 'idle'):
                for k, x in cases[case].items():
                    delta = x - cases[baseline][k]
                    if np.isfinite(delta).all():
                        diff.append(
                            dict(
                                split=split,
                                arm=arm,
                                case=case,
                                baseline=baseline,
                                metric=k,
                                mean=delta.mean(),
                                se=delta.std(ddof=1) / np.sqrt(len(delta)),
                                minimum=delta.min(),
                                maximum=delta.max(),
                                positive=sum(delta > 0),
                            )
                        )
write('summary.csv', summary)
write('differences.csv', diff)
(D / 'arrays.sha256').write_text('\n'.join(hashes) + '\n')
print(stamp, len(rows), 'verified')
