import numpy as np
import jax.numpy as j
from stage1c import benefit, choose, close_cost, capacity, execute, cfg, mk, jax


def test_preference():
    pos = j.array([0, 3, 8, 2, -3, 0])
    x = benefit(pos, 5, 32)
    np.testing.assert_array_equal(x, [0, 96, 160, 64, 0, 0])
    assert j.diff(x).sum() == 0
    assert benefit(-5, -5, 32) == 160


def request(
    goal=10, b=32, q=0, legacy=False, remaining=512, life=512, risk=0.0, signal=False, estimate=1000
):
    return int(
        choose(
            q, goal, b, legacy, remaining, life, risk, signal, estimate, 984, 1016, 5, 5, 0.008, 50
        )
    )


def test_customer():
    assert request() == 5 and request(goal=-10) == -5
    assert request(b=24) == 0 and request(goal=-10, b=24) == -5
    assert request(q=8) == 2 and request(q=10) == 0
    assert request(b=0) == 0 and request(legacy=True, life=0) == 0
    assert request(legacy=True, life=1) == 5
    assert request(legacy=True, life=1, risk=0.02, q=9) == 0
    assert request(risk=0.02) == 0 and request(remaining=1, risk=0.02) == 5


def test_signal():
    assert request(goal=0, signal=True, estimate=1030, q=49) == 1
    assert request(goal=0, signal=True, estimate=970, q=-49) == -1
    assert request(goal=0, signal=True) == 0


def test_depth():
    assert close_cost(0, 1, 1000, [], 0.008, 16) == 0
    np.testing.assert_allclose(close_cost(5, 1, 1000, [], 0.008, 16), 5 * (16 + 0.008 * 984))
    np.testing.assert_allclose(
        close_cost(-5, 1, 1000, [(1, 1010, 5), (3, 1040, 2)], 0.008, 16), 5 * (40 + 0.008 * 1040)
    )
    assert close_cost(5, 1, 1000, [(2, 1000, 3), (3, 999, 2)], 0, 16) == 2


def test_bound():
    for d in range(-8, 9):
        assert capacity(d, 4) == min(abs(d + x) for x in range(-4, 5))


def test_exchange():
    s = mk.reset(cfg, jax.random.PRNGKey(1))
    c = (s.book, s.cash, s.pos, s.fees_paid, s.last, s.tape, s.trades, s.rec)
    for seat, amount, width in [(0, 0, 16), (1, 1, 0), (2, -1, 0)]:
        c = execute(s.ep, c, seat, amount, width, 1000)
    np.testing.assert_allclose(c[1][:3] + 1000 * c[2][:3], [24, -24.128, -23.872], atol=0.001)
    assert abs(float(c[3].sum()) - 24) < 0.001
    assert c[2][0] == 0
    c = execute(s.ep, c, 0, 0, 0, 1000)
    assert c[0].qty.sum() == 0
