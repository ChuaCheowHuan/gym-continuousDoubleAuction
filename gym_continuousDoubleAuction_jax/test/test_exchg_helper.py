"""The JAX exchange steps as gym-CDA's env does.

A real gym-CDA env ran each configuration with seeded random actions; the generator
(`golden/generate_env.py` (tag `rllib-final`)) recorded, per step, the actions, the order gym-CDA shuffled its orders
into and, with the background traders on, the numbers its generator drew, with what the env
answered (`golden/exchg_episodes.json`). The JAX exchange starts from the same opening price and
horizon and takes the same inputs, so the two differ only in what they compute. After the reset
and after every step the book, every account and the done set must equal gym-CDA's (a digest),
and the rewards, the terminated and truncated flags and the info fields too; the observations of
every live agent are stored, and compared, at the reset and every `OBS_EVERY` steps.
Configurations: sequential and batch clearing, background traders, gradual liquidation with fees,
pro rata matching, and the terminal and step valuations.
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from frozen import digest, load, unpack
from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.exchg import exogenous as ex
from test_exogenous import HOLDERS, _csv, _draws, _exo

F32 = dict(rtol=1e-5, atol=1e-5)
CASES = "exchg_episodes.json"
OBS_EVERY = 4
LEDGER = ("cash", "cash_on_hold", "position_val", "cost_basis", "nav", "prev_nav", "max_nav")
COUNTS = ("net_position", "num_trades", "num_trades_step", "num_passive_fills_step",
          "fill_qty_step", "order_step_placed", "num_rejected_step", "num_unmatched_step")  # fmt: skip
INFO_INTS = ("net_position", "num_trades_step", "order_step_placed", "num_rejected_step",
             "num_unmatched_step", "num_liquidations_step", "liquidated_book_qty_step",
             "liquidated_adl_qty_step", "adl_qty_step", "liquidation_steps_left",
             "num_obs_clipped_step", "fill_qty_step")  # fmt: skip
TERMS = ("nav_term", "order_penalty", "trade_penalty", "drawdown_penalty", "passive_bonus",
         "dead_action_penalty")  # fmt: skip
_JITTED = {}


def world_answer(orders, clock, ledger, counts, done, t_step):
    """The book's orders (side, price, qty, owner), its clock, the ledger in integer units, the
    counters, the finished agents and the step: what both sides build, and the fixture digests."""
    return [sorted(list(o) for o in orders), int(clock), ledger, counts, sorted(done), int(t_step)]


def _world(state):
    book = state.book
    orders = [
        (s, int(book.price[s, j]), int(book.qty[s, j]), int(book.owner[s, j]))
        for s in (0, 1)
        for j in range(book.qty.shape[1])
        if int(book.qty[s, j]) > 0
    ]
    return world_answer(
        orders,
        book.clock,
        {f: np.asarray(getattr(state.accs, f)).tolist() for f in LEDGER},
        {f: np.asarray(getattr(state.accs, f)).tolist() for f in COUNTS},
        np.flatnonzero(np.asarray(state.done)).tolist(),
        state.t_step,
    )


def _check_world(state, stored, where):
    assert digest(_world(state)) == stored["world"], (where, _world(state))
    assert abs(float(state.last_price) - stored["last_price"]) < 1e-9, where


def _run(key, env_cfg, frames=None, shocks=None):
    """Replay one stored gym-CDA episode through the JAX exchange. Returns coverage counters."""
    run = load(CASES)[key]
    cfg = xh.from_config(env_cfg)
    jkey = (cfg, None if frames is None else id(frames))
    if jkey not in _JITTED:
        _JITTED[jkey] = (
            jax.jit(lambda lp, h, u: xh.reset_from(cfg, frames, lp, h, u)),
            jax.jit(lambda s, a, order, draws: xh.step_core(cfg, s, a, order, draws, frames)),
        )
    jit_reset, jit_step = _JITTED[jkey]
    r = run["reset"]
    state, first = jit_reset(r["price"], r["horizon"], r["u_row"])
    _check_world(state, r, "reset")
    np.testing.assert_allclose(np.asarray(first), unpack(r["obs"]), **F32, err_msg="reset obs")
    n_a = cfg.n_agents
    seen = dict(steps=0, term=0, liq=0, reported=0, fills=0, passes=0, clipped=0)
    for s, step in enumerate(run["steps"]):
        for agent, amount in (shocks or {}).get(s, ()):  # cash lost outside the market
            state = state._replace(
                accs=state.accs._replace(
                    cash=state.accs.cash.at[agent].add(-money.to_units(amount))
                )
            )
        codes, size = step["act"]
        cat, px, off, slot = (jnp.asarray(c, jnp.int32) for c in unpack(codes))
        action = xh.Action(cat, jnp.asarray(unpack(size)), px, off, slot)
        draws = (
            None if step["log"] is None else _draws(cfg.exogenous, step["log"], step["size_log"])
        )
        state_before = state
        state, out = jit_step(state, action, jnp.asarray(step["order"], jnp.int32), draws)
        where = (key, s)
        _check_world(state, step, where)
        live = step["live"]
        assert np.asarray(out.reported).nonzero()[0].tolist() == [
            i for i in range(n_a) if not bool(state_before.done[i])
        ], where
        if "obs" in step:
            np.testing.assert_allclose(
                np.asarray(out.obs)[live], unpack(step["obs"]), **F32, err_msg=str(where)
            )
        terms, ints = unpack(step["terms"]), unpack(step["ints"]).tolist()
        floats, flags = unpack(step["floats"]), unpack(step["flags"]).tolist()
        for k, i in enumerate(live):
            reward, nav, cash = floats[k]
            terminated, passed = flags[k]
            assert abs(float(out.reward[i]) - reward) < 1e-9, (where, i)
            assert bool(out.terminated[i]) == terminated, (where, i)
            assert abs(float(out.info.nav[i]) - nav) < 1e-6 * max(1, abs(nav)), where
            assert abs(float(out.info.cash[i]) - cash) < 1e-6 * max(1, abs(cash)), where
            assert bool(out.info.is_pass_action[i]) == passed, where
            got = [int(getattr(out.info, f)[i]) for f in INFO_INTS]
            assert got == ints[k], (where, i, dict(zip(INFO_INTS, got)), ints[k])
            for j, name in enumerate(TERMS):
                assert abs(float(out.info.reward_terms[i, j]) - terms[k, j]) < 1e-9, (where, name)
            seen["liq"] += ints[k][INFO_INTS.index("num_liquidations_step")]
            seen["passes"] += passed
            seen["clipped"] += ints[k][INFO_INTS.index("num_obs_clipped_step")]
            seen["term"] += terminated
        assert [bool(out.all_terminated), bool(out.all_truncated)] == step["all"], where
        assert np.flatnonzero(np.asarray(out.agents)).tolist() == step["agents"], where
        seen["steps"] += 1
        seen["reported"] += len(live)
        seen["fills"] += step["fills"]
        if step["fundamental"] is not None:
            assert abs(float(out.fundamental) - step["fundamental"]) < 1e-9, where
    return seen


SHOCKS = {5: [(1, 19000)], 9: [(2, 26000)], 14: [(3, 18500)]}  # cash lost outside the market
BASE = {"num_of_agents": 6, "init_cash": 20000, "max_step": 30, "maintenance_margin": 0.9}
PRO_RATA = {**BASE, "matching_rule": "pro_rata", "liquidation": "gradual_adl",
            "maintenance_margin": 0.8, "liquidation_horizon": 3}  # fmt: skip
PRO_RATA_SEEDS = (2, 3, 4, 5)
VALUATIONS = (("liquidation", "mark"), ("mark", "liquidation"), ("liquidation", "liquidation"))


def episodes(csv_path):
    """key -> (env config, seed, steps, shocks, exo): the episodes `golden/generate_env.py` (tag `rllib-final`)
    records. `csv_path` is the replay file `_csv` wrote."""
    exo = _exo(**HOLDERS)
    exo["noise_traders"] = {**exo["noise_traders"], "count": 2}
    replay = _exo(**HOLDERS)
    replay["replay"] = {"path": csv_path, "levels": 3, "price_scale": 1.0, "size_scale": 1.3,
                        "start": "first", "cash": 10**9}  # fmt: skip
    out = {f"sequential/{seed}": ({**BASE, "taker_fee_bps": 5, "maker_fee_bps": 1}, seed, 30, SHOCKS, None)
           for seed in (0, 1)}  # fmt: skip
    out["batch/0"] = ({**BASE, "step_clearing": "batch"}, 0, 30, SHOCKS, None)
    out.update({f"pro_rata/{seed}": (PRO_RATA, seed, 30, SHOCKS, None) for seed in PRO_RATA_SEEDS})
    for terminal, step in VALUATIONS:
        cfg = {**BASE, "max_step": 10, "terminal_valuation": terminal, "step_valuation": step,
               "taker_fee_bps": 3}  # fmt: skip
        out[f"valuation/{terminal}/{step}"] = (cfg, 1, 12, SHOCKS, None)
    cfg = {
        **BASE,
        "init_cash": 20000,
        "max_step": 10,
        "exogenous": exo,
        "terminal_valuation": "settlement",
    }
    out["background/0"] = (cfg, 0, 12, {4: [(1, 19500)]}, exo)
    out["replay/1"] = (
        {**BASE, "init_cash": 20000, "max_step": 8, "exogenous": replay},
        1,
        8,
        None,
        replay,
    )
    return out


def _episode(key, tmp_path):
    path = _csv(tmp_path / "book.csv")
    env_cfg, _seed, _steps, shocks, exo = episodes(path)[key]
    frames = None
    if exo is not None and exo["replay"].get("path"):
        frames = ex.load_frames(exo["replay"]["path"], 3)
    return _run(key, env_cfg, frames=frames, shocks=shocks)


@pytest.mark.parametrize("seed", [0, 1])
def test_sequential_steps_equal_gym_cdas_through_liquidations_and_bankruptcy(seed, tmp_path):
    seen = _episode(f"sequential/{seed}", tmp_path)
    assert seen["steps"] >= 20 and seen["fills"] > 5, seen
    assert seen["term"] >= 1 and seen["liq"] >= 1, seen


def test_batch_clearing_steps_equal_gym_cdas(tmp_path):
    seen = _episode("batch/0", tmp_path)
    assert seen["steps"] >= 20 and seen["fills"] > 3 and seen["liq"] >= 1, seen


def test_pro_rata_matching_and_gradual_liquidation_equal_gym_cdas(tmp_path):
    frozen = 0
    for seed in PRO_RATA_SEEDS:
        seen = _episode(f"pro_rata/{seed}", tmp_path)
        assert seen["steps"] >= 20, seen
        frozen += seen["liq"]
    assert frozen >= 3, frozen


def test_the_terminal_and_step_valuations_equal_gym_cdas(tmp_path):
    for terminal, step in VALUATIONS:
        seen = _episode(f"valuation/{terminal}/{step}", tmp_path)
        assert seen["steps"] == 10, (terminal, step, seen)


def test_the_background_traders_and_settlement_equal_gym_cdas(tmp_path):
    seen = _episode("background/0", tmp_path)
    assert seen["steps"] == 10, seen


def test_a_replayed_book_steps_as_gym_cdas(tmp_path):
    seen = _episode("replay/1", tmp_path)
    assert seen["steps"] == 8, seen


BAD_SETTINGS = [
    ("step_clearing", "Batch"),
    ("matching_rule", "FIFO"),
    ("episode_length_mode", "Random"),
    ("terminal_valuation", "liquidate"),
    ("terminal_valuation", "settlement"),  # with no background traders there is no fundamental
    ("step_valuation", "liquid"),
    ("liquidation_sharing", "prorata"),
    ("terminal_haircut", -5),
    ("terminal_haircut", 1.5),
    ("terminal_haircut", float("nan")),
    ("tick_size", 0),
    ("tick_size", float("inf")),
    ("max_step", 0),
    ("max_step", 2.5),
    ("max_step_max", 0),
    ("initial_price_min", 0),
    ("initial_price_max", 5),  # below the default initial_price_min
    ("num_of_agents", 0),
    ("num_of_agents", True),
    ("init_cash", 0),
    ("allow_multiple_orders_per_level", "false"),
    ("order_penalty", float("nan")),
    ("position_limit", -1),
    ("max_resting_orders", -1),
    ("max_resting_orders", 2.5),
]


@pytest.mark.parametrize("key, value", BAD_SETTINGS)
def test_a_setting_outside_its_values_or_range_is_refused_by_name(key, value):
    """Issue #578: a misspelt setting fell through to the other branch and a different market ran."""
    with pytest.raises(ValueError, match=key):
        xh.from_config({key: value})


def test_a_random_horizon_needs_its_bounds_in_order():
    bad = {"episode_length_mode": "random", "max_step_min": 9, "max_step_max": 3}
    with pytest.raises(ValueError, match="max_step_min"):
        xh.from_config(bad)
    xh.from_config({**bad, "episode_length_mode": "fixed"})  # the bounds are not used


@pytest.mark.parametrize(
    "key, value",
    [("min_size", 0), ("mkt_max_size", 0), ("limit_size_multiple", 0), ("n_hist", 0)],
)
def test_an_order_or_frame_shape_that_cannot_work_is_refused(monkeypatch, key, value):
    """Read from `env_defaults.json` only, so the file's value is what is replaced here."""
    real = config_loader.env_default
    monkeypatch.setattr(config_loader, "env_default", lambda k: value if k == key else real(k))
    with pytest.raises(ValueError, match=key):
        xh.from_config({})


@pytest.mark.parametrize("clearing", ["sequential", "batch"])
def test_random_play_stays_inside_the_position_limit_and_conserves_money(clearing):
    """Issue #592: no seat passes the limit in either clearing mode, orders are refused for it, and
    the same play with no limit does pass it."""
    from gym_continuousDoubleAuction_jax.envs import continuousDoubleAuction_env as ce

    def play(limit):
        env = ce.continuousDoubleAuctionEnv(
            {"num_of_agents": 4, "max_step": 60, "step_clearing": clearing, "position_limit": limit}
        )
        states, _, _ = jax.vmap(env.reset)(jax.random.split(jax.random.PRNGKey(0), 8))

        def one(s, k):
            ka, ks = jax.random.split(k)
            s2, out = env.step(s, env.sample_action(ka), ks)
            return s2, (
                jnp.abs(s2.accs.net_position).max(),
                out.info.num_rejected_step.sum(),
                ce.nav_residual(s2.accs),
            )

        run = jax.jit(jax.vmap(lambda s, k: jax.lax.scan(one, s, jax.random.split(k, 60))[1]))
        most, refused, residual = run(states, jax.random.split(jax.random.PRNGKey(1), 8))
        assert not np.asarray(residual).any()
        return int(most.max()), int(refused.sum())

    most, refused = play(200)
    free_most, free_refused = play(0)
    assert 0 < most <= 200 < free_most
    assert refused > free_refused


@pytest.mark.parametrize("clearing", ["sequential", "batch"])
def test_random_play_stays_inside_max_resting_orders_and_conserves_money(clearing):
    """No seat rests more than the limit on a side in either clearing mode, orders are refused for it,
    the same play with no limit does rest more, and the market maker keeps its three quotes a side."""
    from gym_continuousDoubleAuction_jax.envs import continuousDoubleAuction_env as ce

    env = ce.continuousDoubleAuctionEnv(
        {
            "num_of_agents": 4,
            "max_step": 60,
            "step_clearing": clearing,
            "max_resting_orders": 2,
            "exogenous": {"enabled": True},
        }
    )
    seats = jnp.arange(env.cfg.n_traders)[:, None, None]

    def one(s, k):
        ka, ks = jax.random.split(k)
        s2, out = env.step(s, env.sample_action(ka), ks)
        resting = ((s2.book.qty > 0) & (s2.book.owner == seats)).sum(-1).max(-1)
        return s2, (
            resting[:4].max(),
            resting[4:].max(),
            out.info.num_rejected_step.sum(),
            ce.nav_residual(s2.accs),
        )

    run = jax.jit(jax.vmap(lambda s, k: jax.lax.scan(one, s, jax.random.split(k, 60))[1]))
    states, _, _ = jax.vmap(env.reset)(jax.random.split(jax.random.PRNGKey(0), 8))
    accs = states.accs
    free = states._replace(  # the same compiled play with the limit taken off
        accs=accs._replace(max_resting_orders=jnp.zeros_like(accs.max_resting_orders))
    )

    def play(states):
        most, background, refused, residual = run(
            states, jax.random.split(jax.random.PRNGKey(1), 8)
        )
        assert not np.asarray(residual).any()
        return int(most.max()), int(background.max()), int(refused.sum())

    most, background, refused = play(states)
    free_most, _, free_refused = play(free)
    assert most == 2 < free_most
    assert background == 3
    assert refused > free_refused
