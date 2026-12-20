import jax
import jax.numpy as j
import numpy as np
from signal_run import update, reversals, markout, cfg, run_one, turn, mk, patch


def test_gain():
    mean, var = update(1000.0, 0.0, 1050.0, 40.0)
    assert mean == 1000
    assert np.isclose(var, cfg.value_step_sd**2 + cfg.jump_prob * cfg.jump_sd**2)
    assert 1000 < update(mean, var, 1050.0, 40.0)[0] < update(mean, var, 1050.0, 8.0)[0] < 1050


def test_no_future():
    def scan(x):
        return jax.lax.scan(
            lambda c, y: (update(*c, y, 40.0), update(*c, y, 40.0)[0]), (1000.0, 0.0), j.array(x)
        )[1]

    np.testing.assert_array_equal(
        scan([1000.0, 1100.0, 999.0])[:2], scan([1000.0, 1100.0, 0.0])[:2]
    )


def test_reversal():
    assert reversals(j.array([0, 2, 1, 0, -2, 0, 3, -1])) == 3
    assert reversals(j.zeros(8, dtype=int)) == 0


def test_marks():
    assert (
        markout(
            j.array([1, 0, 0, 0, -1, 0]),
            j.array([-101, 0, 0, 0, 104, 0]),
            j.array([100, 101, 102, 103, 104, 105]),
        )
        == 2
    )


def test_pair():
    f = jax.jit(run_one)
    key = jax.random.PRNGKey(15)
    with patch.object(mk, '_learner_turn', turn):
        a = f(key, True, 0, False)
        b = f(key, True, 1, True)
        c = f(key, False, 1, False)
    assert a['volume'][a['rank'] == 2].sum() == 0
    assert not (a['bad'] | b['bad'] | c['bad'])
    for k in ('path', 'rank', 'target', 'risk', 'deadline', 'customer_signals'):
        np.testing.assert_array_equal(a[k], b[k])
        np.testing.assert_array_equal(c[k], b[k])
    np.testing.assert_array_equal(b['observations'], c['observations'])
