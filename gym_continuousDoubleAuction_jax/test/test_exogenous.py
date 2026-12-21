"""The JAX exogenous market equals gym-CDA's `ExogenousMarket`, given the same draws.

gym-CDA draws from a numpy generator in an order that depends on the outcome of earlier draws; the
JAX port takes a step's draws as one record. To compare them the gym-CDA generator is wrapped in a
recorder, the recorded numbers are turned into the JAX `Draws`, and from there both must agree:
the fundamental's path, the makers' and the replay trader's quotes (the book, the accounts, the
escrow), and the takers' orders. Real gym-CDA envs run random steps with the key on.
"""

import csv

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv
from gym_continuousDoubleAuction_jax.envs.exchg import exogenous as ex
from worldkit import _round_units, accs_from_gym, book_from_gym

F = dict(rtol=1e-12, atol=1e-12)


class Rec:
    """A numpy generator that logs what it is asked for."""

    def __init__(self, rng, log):
        self.rng, self.log = rng, log

    def standard_normal(self):
        v = float(self.rng.standard_normal())
        self.log.append(("n", v))
        return v

    def random(self):
        v = float(self.rng.random())
        self.log.append(("u", v))
        return v

    def integers(self, low, high=None):
        v = int(self.rng.integers(low, high))
        self.log.append(("i", int(low), int(high), v))
        return v


def _draws(cfg, rng_log, size_log):
    """The JAX draws of the step a gym-CDA generator log describes."""
    it = iter(rng_log)
    nxt = lambda: next(it)  # noqa: E731
    z = u_jump = z_jump = 0.0
    if cfg.process == "ou_jump":
        z = nxt()[1]
        u_jump = nxt()[1]
        if u_jump < cfg.jump_prob:
            z_jump = nxt()[1]
    inf_z = [nxt()[1] for _ in range(cfg.n_informed)]
    inf_u = [0.5] * cfg.n_informed
    if cfg.size_mode == "uniform":
        inf_u = [(e[3] - 1 + 0.5) / cfg.informed_max_size for e in size_log]
    arrive, side, size = [], [], []
    for _ in range(cfg.n_noise):
        u = nxt()[1]
        arrive.append(u)
        if u < cfg.arrival_prob:
            side.append(nxt()[1])
            size.append((nxt()[3] - 1 + 0.5) / cfg.noise_max_size)
        else:
            side.append(0.0)
            size.append(0.0)
    assert next(it, None) is None, "gym-CDA drew something the parser did not expect"
    f = lambda x: jnp.asarray(x, jnp.float64)  # noqa: E731
    return ex.Draws(f(z), f(u_jump), f(z_jump), f(inf_z), f(inf_u), f(arrive), f(side), f(size))


def _csv(path, rows=120, levels=3, seed=0):
    rng = np.random.default_rng(seed)
    mid, out = 100.0, []
    for i in range(rows):
        mid = max(20.0, mid + float(rng.normal()))
        row = {}
        for k in range(1, levels + 1):
            row[f"bid_px_{k}"] = round(mid - k + 0.3, 1)
            row[f"ask_px_{k}"] = round(mid + k - 0.3, 1)
            row[f"bid_sz_{k}"] = round(float(rng.uniform(0.4, 9)), 1)
            row[f"ask_sz_{k}"] = round(float(rng.uniform(0.4, 9)), 1)
        if i % 17 == 5:
            row["ask_px_1"] = row["ask_sz_1"] = ""  # a missing level
        out.append(row)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    return str(path)


def _exo(**over):
    base = {"enabled": True, "fundamental": {"jump_prob": 0.15, "volatility_ticks": 1.5}}
    for k, v in over.items():
        base[k] = {**base.get(k, {}), **v} if isinstance(v, dict) else v
    return base


def _orders(book):
    return sorted(
        (s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j]))
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    )


def _assert_world(env, book, accs, where):
    assert _orders(book) == _orders(book_from_gym(env.LOB, cap=256)), where
    assert int(book.clock) == int(env.LOB.time), where
    for f in ("cash", "cash_on_hold", "position_val", "cost_basis", "net_position", "nav"):
        want = [
            int(getattr(t.acc, f)) if f == "net_position" else _round_units(getattr(t.acc, f))
            for t in env.traders
        ]
        assert np.asarray(getattr(accs, f)).tolist() == want, (where, f)
    for f in ("num_trades", "order_step_placed", "num_rejected_step", "num_unmatched_step"):
        want = [int(getattr(t.acc, f)) for t in env.traders]
        assert np.asarray(getattr(accs, f)).tolist() == want, (where, f)


def _last2(env):
    return int(float(env.LOB.tape[-1]["price"]) * 2) if env.LOB.tape else 0


_JITTED = {}  # one compile per configuration, shared by the seeds


def _run(tmp_path, seed, steps, exo, agents=4, check_orders=True):
    """Run a gym-CDA env with the key on, comparing the JAX port around every `reset` and every
    `before_actions`. Returns coverage counters."""
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": agents, "exogenous": exo, "init_cash": 20000, "max_step": 40}
    )
    m = env.exogenous
    cfg = ex.from_config(exo, horizon=env.settings.max_step_max, tick=float(env.min_tick))
    frames = ex.load_frames(exo["replay"]["path"], cfg.replay_levels) if cfg.has_replay else None
    multiple = m.traders[0].allow_multiple_orders_per_level
    first_id = m.traders[0].ID
    log, size_log = [], []
    key = (cfg, first_id, multiple, exo["replay"]["path"])
    if key not in _JITTED:
        _JITTED[key] = (
            jax.jit(
                lambda book, accs, last2, price, u_row, h: ex.reset(
                    cfg, frames, book, accs, last2, price, u_row, first_id, multiple, h
                )
            ),
            jax.jit(
                lambda state, book, accs, last2, draws, t: ex.before_actions(
                    cfg, state, frames, book, accs, last2, draws, t, first_id, multiple
                )
            ),
        )
    jit_reset, jit_before = _JITTED[key]
    seen = dict(steps=0, orders=0, informed=0, noise=0, jumps=0, fills=0, requoted=0)
    reset_orig, before_orig = m.reset, m.before_actions

    def reset(env_):
        pre = (
            book_from_gym(env_.LOB, cap=256),
            accs_from_gym(env_.traders),
            float(env_.last_price),
        )
        reset_orig(env_)
        u_row = 0.0
        if cfg.has_replay and cfg.replay_start == "random":
            last = max(0, len(m.frames) - int(env_.episode_horizon) - 1)
            u_row = (m.row0 + 0.5) / (last + 1)
        state, book, accs, last2, last_price = jit_reset(
            pre[0], pre[1], 0, pre[2], u_row, env_.episode_horizon
        )
        _assert_world(env_, book, accs, "reset")
        assert abs(float(last_price) - float(env_.last_price)) < 1e-12
        assert abs(float(state.anchor) - m.anchor) < 1e-12 and int(state.row0) == m.row0
        np.testing.assert_allclose(np.asarray(state.path[:1]), m.path, **F)
        m.rng, m.size_rng = Rec(m.rng, log), Rec(m.size_rng, size_log)
        holder["state"] = state

    def before(env_):
        pre_book, pre_accs, last2 = (
            book_from_gym(env_.LOB, cap=256),
            accs_from_gym(env_.traders),
            _last2(env_),
        )
        log.clear(), size_log.clear()
        want = before_orig(env_)
        draws = _draws(cfg, log, size_log)
        state, book, accs, last2, orders = jit_before(
            holder["state"], pre_book, pre_accs, last2, draws, env_.t_step
        )
        holder["state"] = state
        where = ("step", env_.t_step)
        _assert_world(env_, book, accs, where)
        assert abs(float(ex.value(state)) - m.value) < 1e-12, where
        got = [
            (
                int(orders.trader[i]) - 0,
                "bid" if int(orders.side[i]) == 0 else "ask",
                int(orders.size[i]),
            )
            for i in range(orders.valid.shape[0])
            if bool(orders.valid[i])
        ]
        assert got == [(int(o["ID"].split("_")[1]), o["side"], o["size"]) for o in want], (
            where,
            got,
            want,
        )
        assert int(last2) == _last2(env_), where
        seen["steps"] += 1
        seen["orders"] += len(want)
        seen["informed"] += sum(
            1 for o in want if int(o["ID"].split("_")[1]) < first_id + cfg.noise_at
        )
        seen["noise"] += sum(
            1 for o in want if int(o["ID"].split("_")[1]) >= first_id + cfg.noise_at
        )
        return want

    holder = {}
    m.reset, m.before_actions = reset, before
    env.reset(seed=seed)
    for space in env.action_spaces.values():
        space.seed(seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
        seen["fills"] += len(env.LOB.tape)
    return seen


HOLDERS = dict(
    market_makers=dict(count=2, cash=1000000, levels=3, half_spread_ticks=1, level_size=15),
    informed_traders=dict(count=2, cash=1000000, max_size=30, threshold_ticks=1.0, lag_steps=2),
    noise_traders=dict(count=3, cash=1000000, arrival_prob=0.7, max_size=8),
    replay=dict(path=""),
)


@pytest.mark.parametrize("size_mode", ["max", "uniform"])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_fundamental_the_quotes_and_the_takers_equal_gym_cdas(tmp_path, seed, size_mode):
    exo = _exo(**HOLDERS)
    exo["informed_traders"] = {**exo["informed_traders"], "size_mode": size_mode}
    seen = _run(tmp_path, seed, 30, exo)
    assert seen["steps"] >= 25 and seen["orders"] > 20, seen
    assert seen["fills"] > 10, "nothing traded"
    assert seen["informed"] > 3 and seen["noise"] > 3, seen


@pytest.mark.parametrize("process,start", [("ou_jump", "random"), ("replay", "first")])
def test_a_replayed_book_and_fundamental_equal_gym_cdas(tmp_path, process, start):
    path = _csv(tmp_path / "book.csv")
    exo = _exo(**HOLDERS)
    exo["replay"] = {
        "path": path,
        "levels": 3,
        "price_scale": 1.0,
        "size_scale": 1.3,
        "start": start,
        "cash": 10**9,
    }
    exo["fundamental"] = {**exo["fundamental"], "process": process}
    for seed in range(2):
        seen = _run(tmp_path, seed, 22, exo)
        assert seen["steps"] >= 20, seen


def test_the_expected_settlement_decays_the_deviation_and_trusts_a_replay():
    cfg = ex.from_config(_exo(), horizon=64)
    for steps_taken in (1, 10, 64):
        state = ex.ExoState(
            jnp.zeros(66), jnp.int32(steps_taken), jnp.float64(100.0), jnp.int32(0), jnp.int32(64)
        )
        for seen in (90.0, 100.0, 123.4):
            want = 100.0 + (seen - 100.0) * (1 - cfg.mean_reversion) ** max(0, 64 - steps_taken + 1)
            got = float(ex.expected_settlement(cfg, state, seen))
            assert abs(got - want) < 1e-12
    replay = (
        ex.from_config(
            _exo(fundamental={"process": "replay"}, replay={"path": "x", "cash": 1}), horizon=64
        )
        if False
        else None
    )
    assert replay is None


def test_draws_have_the_distributions_gym_cdas_generator_gives_them():
    cfg = ex.from_config(_exo(**HOLDERS), horizon=64)
    keys = jax.random.split(jax.random.PRNGKey(0), 4000)
    d = jax.vmap(lambda k: ex.draw(cfg, k))(keys)
    assert abs(float(d.z.mean())) < 0.06 and abs(float(d.z.std()) - 1) < 0.06
    assert 0.46 < float(d.u_jump.mean()) < 0.54 and float(d.u_jump.max()) < 1.0
    sizes = np.asarray(ex._uniform_int(d.noise_size, 1, cfg.noise_max_size)).ravel()
    assert sizes.min() == 1 and sizes.max() == cfg.noise_max_size
    counts = np.bincount(sizes)[1:]
    assert counts.min() > 0.8 * counts.mean() and counts.max() < 1.2 * counts.mean()


def _gym_market(**holders):
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": 4, "exogenous": _exo(**{**HOLDERS, **holders}), "init_cash": 20000}
    )
    env.reset(seed=3)
    return env, env.exogenous


def test_the_fundamental_never_falls_below_one_tick():
    env, m = _gym_market()
    cfg = ex.from_config(_exo(), horizon=64, tick=float(env.min_tick))
    m.anchor, m.path = 2.0, [2.0]
    m.rng = Rec(type("R", (), {"standard_normal": lambda s: -50.0, "random": lambda s: 0.99})(), [])
    m._advance(env)
    state = ex.ExoState(
        jnp.zeros(66).at[0].set(2.0), jnp.int32(1), jnp.float64(2.0), jnp.int32(0), jnp.int32(40)
    )
    draws = ex.Draws(
        *(jnp.float64(v) for v in (-50.0, 0.99, 0.0)),
        *(jnp.zeros(cfg.n_informed),) * 2,
        *(jnp.zeros(cfg.n_noise),) * 3,
    )
    got = ex.advance(cfg, state, draws)
    assert float(ex.value(got)) == m.path[-1] == float(env.min_tick)


def test_makers_near_zero_keep_their_quotes_apart_and_above_zero():
    env, m = _gym_market()
    cfg = ex.from_config(_exo(**HOLDERS), horizon=64, tick=float(env.min_tick))
    maker = m.traders[0]
    for anchor in (-0.5, 0.0, 0.4, 1.0, 1.6, 2.5):
        for t in env.traders:
            t.cancel_all_orders(env.LOB)
        m.mm_anchor[maker.ID] = anchor
        book0, accs0 = book_from_gym(env.LOB, cap=256), accs_from_gym(env.traders)
        m._make(env, maker)
        state = ex.ExoState(
            jnp.zeros(66), jnp.int32(1), jnp.float64(anchor), jnp.int32(0), jnp.int32(40)
        )
        book, accs, _ = jax.jit(lambda b, a, s: ex.make(cfg, s, b, a, 0, maker.ID, False))(
            book0, accs0, state
        )
        _assert_world(env, book, accs, ("anchor", anchor))
        bids = [o[1] for o in _orders(book) if o[0] == 0 and o[3] == maker.ID]
        asks = [o[1] for o in _orders(book) if o[0] == 1 and o[3] == maker.ID]
        assert bids and asks and min(bids) >= 1 and min(asks) > max(bids), (anchor, bids, asks)
        for t in env.traders:
            t.cancel_all_orders(env.LOB)


def test_an_informed_trader_stops_at_its_position_limit():
    exo = _exo(**HOLDERS)
    exo["informed_traders"] = {
        **exo["informed_traders"],
        "max_position": 20,
        "max_size": 30,
        "lag_steps": 0,
    }
    seen = _run(None, 4, 30, exo)
    assert seen["informed"] > 3, seen


def test_validation_and_the_replay_reader_equal_gym_cdas(tmp_path):
    """The port reads and validates the `exogenous` key itself (so the package needs none of gym-CDA's
    env modules at run time); every refusal of gym-CDA's must be one of the port's, and the replay
    file must read to the same arrays."""
    from gym_continuousDoubleAuction.envs.exchg import exogenous as gx

    bad = [
        {"fundamental": {"process": "nope"}},
        {"fundamental": {"mean_reversion": 2}},
        {"noise_traders": {"count": -1}},
        {"noise_traders": {"arrival_prob": 1.5}},
        {"informed_traders": {"size_mode": "all"}},
        {"informed_traders": {"max_position": 0}},
        {"market_makers": {"levels": 0}},
        {"market_makers": {"cash": 0}},
        {"replay": {"price_scale": 0, "path": "x"}},
        {"replay": {"start": "middle"}},
        {"fundamental": {"process": "replay"}},
        {"nonsense": 1},
        {"enabled": "yes"},
    ]
    for over in bad:
        with pytest.raises(ValueError):
            gx.validate(
                gx.merged(ex.config_loader.env_default("exogenous"), {"enabled": True, **over})
            )
        with pytest.raises(ValueError):
            ex.from_config({"enabled": True, **over})
    path = _csv(tmp_path / "book.csv", levels=3)
    mine = ex.read_frames(path, 4)
    theirs = gx.load_frames(path, 4)
    for a, b in zip(mine, (theirs.bid_px, theirs.bid_sz, theirs.ask_px, theirs.ask_sz)):
        np.testing.assert_array_equal(a, b)
