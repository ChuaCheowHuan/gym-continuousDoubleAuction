"""Recreate every G/H baseline draw from the historical reset keys."""

from stage1c import mk, config, D, jax, np, json, hashlib

workspace = D.parents[3] / '.worktree'
evidence = D.parent / 'RSI v2 evidence'
for name, root in [
    ('inputs.sha256', workspace),
    ('arrays.sha256', workspace / 'runs/v2-feasibility'),
]:
    for line in (evidence / name).read_text().splitlines():
        digest, f = line.split('  ')
        assert hashlib.sha256((root / f).read_bytes()).hexdigest() == digest
plan = json.loads((workspace / 'wt-option-b/packages/cda_selfplay/docs/stage2_plan.json').read_text())
count = 0
for f in sorted(root.glob('*_base.npz')):
    arm, phase, seed, _ = f.stem.split('_')
    settings = plan['curriculum']['phases']['abc'.index(phase)]['overrides']
    if 'signal_probs' in settings:
        settings['signal_probs'] = tuple(settings['signal_probs'])
    cfg = config.load(**settings, random_order_prob_max=0.0, paired_offset=16 if arm == 'h' else 0)
    key, _ = jax.random.split(jax.random.PRNGKey(1000000 + int(seed)))
    s = jax.vmap(lambda k, cfg=cfg: mk.reset(cfg, k))(
        jax.random.split(key, plan['final_eval_episodes'])
    )
    with np.load(f) as a:
        for k, x in dict(
            lots=s.target, target=s.has_target, quality=s.quality, deadline=s.deadline, risk=s.risk
        ).items():
            np.testing.assert_array_equal(a[k], x)
    count += 1
assert count == 22
print('Historical inputs and arrays verified, 22 G/H reset batches reproduced.')
