"""Match the original trading rule with the signal trader's native draw."""

from signal_run import jax, np, mk, turn, patch, run_one, cfg, L, j
from stage1c import simulate, settings


def test_raw():
    k = jax.random.PRNGKey(610001)
    key = jax.random.split(k, 64)[0]
    s = mk.reset(cfg, key)
    rank = (j.arange(L) - jax.random.randint(jax.random.fold_in(key, 11), (), 0, L)) % L
    quality = int(s.quality[j.argmax(rank == 2)])
    old = jax.jit(simulate)
    new = jax.jit(run_one)
    with patch.object(mk, '_learner_turn', turn):
        for arm in ('legacy', 'v2'):
            a = old(key, *settings(arm, 'primary'))
            b = new(key, arm == 'legacy', quality, False)
            for field in ('nav', 'pos', 'volume', 'fees', 'u', 'charge', 'quality', 'rank', 'path'):
                np.testing.assert_allclose(a[field], b[field], atol=0.01)
