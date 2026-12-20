from unittest.mock import patch
import numpy as np
import jax
from stage1c import mk, cfg, execute, choose, turn, settings, simulate, P, j


def test_after_partial():
    s = mk.reset(cfg, jax.random.PRNGKey(7))
    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    c = execute(s.ep, c, 0, 0, 16, 1000)
    c = execute(s.ep, c, 1, 3, 0, 1000)
    assert c[2][0] == -3
    c = execute(s.ep, c, 0, 0, 16, 1000)
    assert c[2][0] == -3 and c[0].qty.sum() == 10
    c = execute(s.ep, c, 0, 0, 0, 1000)
    assert c[2][0] == -3 and c[0].qty.sum() == 0


def test_round_trip():
    s = mk.reset(cfg, jax.random.PRNGKey(1))
    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    for ref, amount in [(984, 2), (1016, -2)]:
        c = execute(s.ep, c, 0, 0, 16, ref)
        c = execute(s.ep, c, 1, amount, 0, ref)
    np.testing.assert_allclose(c[1] + c[3], 0, atol=0.001)
    assert not c[2].any()


def test_touch_and_limits():
    for goal in (10, -10):
        assert (
            abs(choose(0, goal, 48, False, 10, 5, 0, False, 1000, 984, 1016, 2, 2, 0.008, 50)) == 2
        )
        assert choose(0, goal, 48, False, 10, 5, 0, False, 1000, 984, 1016, 0, 0, 0.008, 50) == 0


def test_script_paths_and_restart():
    run = jax.jit(simulate)
    key = jax.random.PRNGKey(124)
    with patch.object(mk, '_learner_turn', turn):
        classic = run(key, *settings('legacy', 'primary'))
        proposed = run(key, *settings('v2', 'primary'))
        again = run(key, *settings('v2', 'primary'))
        none = run(key, *settings('v2', 'no_need'))
        balanced = run(key, *settings('v2', 'balanced'))
        flat = run(key, *settings('legacy', 'flat'))
    assert balanced['target'].sum() == 0
    assert not none['target'].any()
    assert (flat['path'] == cfg.start_price).all()
    for k in ('path', 'quality', 'target', 'deadline', 'risk', 'rank'):
        np.testing.assert_array_equal(classic[k], proposed[k])
    for k in proposed:
        np.testing.assert_array_equal(proposed[k], again[k])
    for d in [classic, proposed, again, none, balanced, flat]:
        assert not d['bad']
        assert abs((d['fees'] + d['nav']).sum()) < P['tolerance']
        assert d['path'].shape == (P['steps'],)
        np.testing.assert_allclose(d['u'], d['nav'] + d['private'] - d['charge'], atol=0.01)


def test_own_input_only():
    s = mk.reset(cfg, jax.random.PRNGKey(2))
    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    c = execute(s.ep, c, 0, 0, 16, 1000)
    a = j.array([0, 10, 32, 0, 10, 0, 0, 0, 1000.0])

    def fill(ctx):
        return turn(cfg, s.ep, ctx, 1, a, 1000, None, None)[0][2][1]

    assert fill(c) == fill((c[0], c[1].at[2].set(123456.0), c[2].at[3].set(-25)) + c[3:]) == 5
