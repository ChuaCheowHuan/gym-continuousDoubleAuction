"""`market_variety` on the JAX exchange (issue #538): the matching rule and the fees redrawn at every reset, as gym-CDA does.

gym-CDA's `_draw_market` draws one value per listed key from the env's generator at each reset, and applies the fees to every
trader. The JAX reset draws the same keys, uniformly, from a key folded out of the reset key, so the exchange's own draws are
the same with the variety on or off; `step_clearing` stays refused (issue #537, option A).
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp

from gym_continuousDoubleAuction_jax.envs.account import money
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

BASE = {"num_of_agents": 3, "max_step": 30}


def _env(**config):
    return continuousDoubleAuctionEnv({**BASE, **config})


def _play(env, key, n_steps=30):
    """Reset from `key` and play `n_steps` of sampled actions; the final state."""
    k_reset, k_play = jax.random.split(key)
    state, _, _ = env.reset(k_reset)

    def body(s, k):
        ka, ks = jax.random.split(k)
        s, _ = env.step(s, env.sample_action(ka), ks)
        return s, None

    state, _ = jax.lax.scan(body, state, jax.random.split(k_play, n_steps))
    return state


# --- the config ---------------------------------------------------------------------------------


def test_the_default_config_has_no_variety_and_no_drawn_market():
    env = _env()
    assert env.cfg.variety == ()
    state, _, info = env.reset(jax.random.PRNGKey(0))
    assert state.market is None
    assert "market" not in info


def test_a_variety_of_rules_and_fees_is_accepted():
    cfg = xh.from_config(
        {
            **BASE,
            "market_variety": {
                "taker_fee_bps": [5.0, 10.0],
                "matching_rule": ["fifo", "pro_rata"],
                "maker_fee_bps": [-1.0, 0.0, 2.0],
            },
        }
    )
    # held in gym-CDA's key order, whatever order the config lists them in
    assert [k for k, _ in cfg.variety] == ["matching_rule", "maker_fee_bps", "taker_fee_bps"]
    assert dict(cfg.variety)["matching_rule"] == (ob.FIFO, ob.PRO_RATA)


@pytest.mark.parametrize(
    "variety, match",
    [
        ({"fee": [1.0]}, "may only name"),
        ({"matching_rule": []}, "non-empty list"),
        ({"matching_rule": "fifo"}, "non-empty list"),
        ({"matching_rule": ["fifo", "price"]}, "may only hold"),
        ({"taker_fee_bps": [-1.0]}, "taker_fee_bps must be >= 0"),
        (
            {"maker_fee_bps": [-5.0], "taker_fee_bps": [1.0, 10.0]},
            "maker_fee_bps \\+ taker_fee_bps",
        ),
        (["matching_rule"], "dict of lists"),
    ],
)
def test_a_variety_gym_cda_would_refuse_is_refused(variety, match):
    with pytest.raises(ValueError, match=match):
        xh.from_config({**BASE, "market_variety": variety})


def test_a_variety_of_step_clearing_is_refused_naming_the_decision():
    with pytest.raises(NotImplementedError, match="#537"):
        xh.from_config({**BASE, "market_variety": {"step_clearing": ["sequential", "batch"]}})


def test_a_variety_with_the_research_overlay_is_refused():
    with pytest.raises(NotImplementedError, match="research"):
        xh.from_config(
            {**BASE, "market_variety": {"matching_rule": ["fifo"]}, "research": {"value": {}}}
        )


# --- the draw -----------------------------------------------------------------------------------


def test_each_listed_key_is_drawn_uniformly_and_applied_to_every_account():
    env = _env(
        init_cash=1_000_000,
        market_variety={"matching_rule": ["fifo", "pro_rata"], "maker_fee_bps": [-1.0, 0.0, 2.0]},
        taker_fee_bps=7.0,
    )
    states, _, infos = env.reset_batch(jax.random.split(jax.random.PRNGKey(1), 3000))
    m = states.market
    rule, maker = np.asarray(m.rule), np.asarray(m.maker_bps)
    assert set(rule) == {ob.FIFO, ob.PRO_RATA} and abs((rule == ob.PRO_RATA).mean() - 0.5) < 0.04
    for v in (-1.0, 0.0, 2.0):
        assert abs((maker == v).mean() - 1 / 3) < 0.04
    assert np.all(np.asarray(m.taker_bps) == 7.0)  # a key not listed keeps its configured value
    # the rates on every account, agents and background alike, are the drawn ones
    units = np.vectorize(money.rate_to_units)(maker)
    assert np.all(np.asarray(states.accs.maker_rate) == units[:, None])
    assert np.all(np.asarray(states.accs.taker_rate) == money.rate_to_units(7.0))
    # and the reset info names the market, as gym-CDA's does
    assert np.array_equal(np.asarray(infos["market"].rule), rule)


def test_the_rule_and_the_fees_are_drawn_independently():
    env = _env(market_variety={"matching_rule": ["fifo", "pro_rata"], "taker_fee_bps": [1.0, 9.0]})
    states, _, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(2), 4000))
    pro = np.asarray(states.market.rule) == ob.PRO_RATA
    high = np.asarray(states.market.taker_bps) == 9.0
    assert abs((pro & high).mean() - 0.25) < 0.03


def test_a_seeded_reset_repeats_its_market():
    env = _env(market_variety={"matching_rule": ["fifo", "pro_rata"], "maker_fee_bps": [0.0, 3.0]})
    a, _, _ = env.reset(jax.random.PRNGKey(5))
    b, _, _ = env.reset(jax.random.PRNGKey(5))
    assert jax.tree_util.tree_all(jax.tree_util.tree_map(jnp.array_equal, a.market, b.market))


def test_the_variety_leaves_the_exchanges_own_draws_alone():
    """The opening price and the horizon do not move when a variety is switched on."""
    key = jax.random.PRNGKey(9)
    base, _, _ = _env(episode_length_mode="random").reset(key)
    varied, _, _ = _env(
        episode_length_mode="random", market_variety={"matching_rule": ["fifo", "pro_rata"]}
    ).reset(key)
    assert float(base.last_price) == float(varied.last_price)
    assert int(base.horizon) == int(varied.horizon)


# --- the market an episode runs under -----------------------------------------------------------


@pytest.mark.parametrize("clearing", ["sequential", "batch"])
@pytest.mark.parametrize(
    "rule, maker, taker", [("pro_rata", 2.0, 5.0), ("fifo", -1.0, 3.0), ("pro_rata", 0.0, 0.0)]
)
def test_an_episode_under_a_drawn_market_equals_one_configured_with_it(
    clearing, rule, maker, taker
):
    """A one-value variety draws the market a fixed config sets: same fills, cash, fees and book, step for step."""
    fixed = _env(
        step_clearing=clearing, matching_rule=rule, maker_fee_bps=maker, taker_fee_bps=taker
    )
    varied = _env(
        step_clearing=clearing,
        market_variety={
            "matching_rule": [rule],
            "maker_fee_bps": [maker],
            "taker_fee_bps": [taker],
        },
    )
    key = jax.random.PRNGKey(11)
    a, b = _play(fixed, key), _play(varied, key)
    assert jax.tree_util.tree_all(
        jax.tree_util.tree_map(jnp.array_equal, a._replace(market=None), b._replace(market=None))
    )
    assert (
        int(jnp.sum(a.accs.num_trades)) > 0
    )  # the episode traded, so the rule and the fees were exercised


def test_the_drawn_rule_changes_the_fills():
    """A pro-rata draw must give a different episode from a first-in first-out one, or the draw would not reach the book."""
    key, crowd = (
        jax.random.PRNGKey(3),
        {"num_of_agents": 6, "max_step": 100},
    )  # enough resting orders that the rule matters
    fifo = _play(_env(**crowd, market_variety={"matching_rule": ["fifo"]}), key, 100)
    pro = _play(_env(**crowd, market_variety={"matching_rule": ["pro_rata"]}), key, 100)
    assert not np.array_equal(np.asarray(fifo.accs.cash), np.asarray(pro.accs.cash))


def test_the_terminal_valuation_charges_the_drawn_taker_fee():
    fixed = _env(terminal_valuation="liquidation", taker_fee_bps=40.0)
    varied = _env(terminal_valuation="liquidation", market_variety={"taker_fee_bps": [40.0]})
    key = jax.random.PRNGKey(4)
    sa, sb = _play(fixed, key, 29), _play(varied, key, 29)
    k = jax.random.PRNGKey(8)
    act = fixed.sample_action(k)
    _, oa = fixed.step(sa, act, k)
    _, ob_ = varied.step(sb, act, k)
    assert np.array_equal(np.asarray(oa.reward), np.asarray(ob_.reward))
