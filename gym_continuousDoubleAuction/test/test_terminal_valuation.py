"""`terminal_valuation`: the final step's NAV change measured at what the book would pay.

Under the default `"mark"` an episode ends with every open position valued at the mark, so a
policy can end long thousands of contracts in a book that bids for a few, at a mid its own
buying moved, and be paid for a profit no one could collect. Measured on a 4-agent PPO league
(cda_rsi docs/phase0.md): +36% per episode at the mark, -16% at liquidation value.

`"liquidation"` changes one number, the final step's `nav_term`: the position is valued as if
closed against the final book (best price first, the trader's own orders skipped, the taker
fee paid), and what the book cannot absorb at the deepest visible price moved
`terminal_haircut` against the holder. No trade is made and no account changes, so NAV
conservation is untouched.

The episode below ends with agent_0 long 11 and agent_1 short 11 (bought and sold at 50), and
one resting bid of 6 at 48 that belongs to agent_1.
"""

from decimal import Decimal

import numpy as np
import pytest

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction.envs.exchg.terminal_value import terminal_nav


def _act(category, price=0, offset=1, size=0.0):
    return {
        "category": np.int64(category),
        "order_slot": np.int64(0),
        "price": np.int64(price),
        "price_offset": np.int64(offset),
        "size": np.array([size], dtype=np.float32),
    }


PASS = _act(0)
SCRIPT = [
    {"agent_0": PASS, "agent_1": _act(6, 0, 1, 0.02)},  # agent_1 asks 11 @ 50
    {"agent_0": _act(1, size=0.2), "agent_1": PASS},  # agent_0 buys 11 at market
    {"agent_0": PASS, "agent_1": _act(2, 2, 1, 0.01)},  # agent_1 bids 6 @ 48
]


def _play(**config):
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 2,
            "max_step": len(SCRIPT),
            "init_cash": 10_000,
            "initial_price_min": 50,
            "initial_price_max": 50,
            **config,
        }
    )
    env.reset(seed=0)
    for actions in SCRIPT:
        _obs, rewards, _term, trunc, infos = env.step(actions)
    assert _term["__all__"] and not trunc["__all__"]  # the horizon terminates (#506)
    # The book and the positions the expected numbers below are worked from.
    assert [t.acc.net_position for t in env.traders] == [11, -11]
    assert {p: env.LOB.bids.get_price_list(p).volume for p in env.LOB.bids.prices} == {
        Decimal(48): 6
    }
    assert list(env.LOB.asks.prices) == []
    return env, rewards, infos


def test_default_values_the_final_position_at_the_mark():
    env, _rewards, infos = _play()
    assert env.terminal_valuation == "mark"
    assert infos["agent_0"]["reward_terms"]["nav_term"] == 0.0
    assert infos["agent_1"]["reward_terms"]["nav_term"] == 0.0


def test_liquidation_values_the_final_position_against_the_book():
    env, rewards, infos = _play(terminal_valuation="liquidation", terminal_haircut=0.5)
    # agent_0, long 11: sells 6 into the bid at 48, the other 5 at 48 x 0.5.
    # 10,000 - 11 x 50 + (6 x 48 + 5 x 24) = 9,858.
    assert infos["agent_0"]["reward_terms"]["nav_term"] == pytest.approx(-142 / 10_000)
    assert rewards["agent_0"] == pytest.approx(-142 / 10_000)
    # agent_1, short 11: its own bid is not liquidity, and there are no asks, so all 11 are
    # bought back at the mark x 1.5: 10,000 + 11 x 50 - 11 x 75 = 9,725.
    assert infos["agent_1"]["reward_terms"]["nav_term"] == pytest.approx(-275 / 10_000)
    # No trade was made: the accounts, the book and conservation are as under "mark".
    assert [t.acc.nav for t in env.traders] == [Decimal("10000.0")] * 2
    assert sum(t.acc.nav for t in env.traders) + env.fees_collected == 20_000


@pytest.mark.parametrize("haircut,expected", [(0.0, -22), (1.0, -262)])
def test_haircut_prices_only_what_the_book_cannot_take(haircut, expected):
    # 10,000 - 550 + 288 + 5 x 48 x (1 - haircut).
    _env, _rewards, infos = _play(terminal_valuation="liquidation", terminal_haircut=haircut)
    assert infos["agent_0"]["reward_terms"]["nav_term"] == pytest.approx(expected / 10_000)


def test_taker_fee_is_paid_on_the_close():
    _env, _rewards, infos = _play(
        terminal_valuation="liquidation", terminal_haircut=0.5, taker_fee_bps=100
    )
    # The 1% fee comes off the close's 408 of proceeds. The opening buy's own fee was paid on
    # step 2, so it is already in the previous NAV that this step's change starts from.
    assert infos["agent_0"]["reward_terms"]["nav_term"] == pytest.approx(
        (-550 + 408 * 0.99) / 10_000
    )


def test_only_the_final_step_changes():
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 2,
            "max_step": len(SCRIPT) + 1,
            "init_cash": 10_000,
            "initial_price_min": 50,
            "initial_price_max": 50,
            "terminal_valuation": "liquidation",
        }
    )
    env.reset(seed=0)
    for actions in SCRIPT:
        _obs, _r, _t, trunc, infos = env.step(actions)
    # Step 3 of 4: still marked, though the same position is open.
    assert not trunc["__all__"]
    assert infos["agent_0"]["reward_terms"]["nav_term"] == 0.0


def test_a_flat_trader_is_worth_its_nav():
    env, _r, _i = _play()
    env.traders[0].acc.net_position = 0
    assert terminal_nav(env.LOB, env.traders[0], 0.5, 0) == env.traders[0].acc.nav


@pytest.mark.parametrize(
    "key,value",
    [("terminal_valuation", "book"), ("terminal_haircut", -0.1), ("terminal_haircut", 1.5)],
)
def test_bad_values_are_refused(key, value):
    with pytest.raises(ValueError, match=key):
        continuousDoubleAuctionEnv({"num_of_agents": 2, key: value})


def test_training_values_the_final_position_at_liquidation_by_default():
    # Training defaults to "liquidation" (train_config.json); a bare env keeps "mark".
    from gym_continuousDoubleAuction.train.config import TrainConfig

    cfg = TrainConfig()
    assert cfg.terminal_valuation == "liquidation"
    assert cfg.terminal_haircut == 0.5
    assert cfg.env_config["terminal_valuation"] == "liquidation"
    env = continuousDoubleAuctionEnv(cfg.env_config)
    assert env.terminal_valuation == "liquidation"


def _play_steps(episodes=1, **config):
    """SCRIPT plus one step where both pass; every step's nav_term, per episode."""
    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": 2,
            "max_step": len(SCRIPT) + 1,
            "init_cash": 10_000,
            "initial_price_min": 50,
            "initial_price_max": 50,
            "terminal_valuation": "liquidation",
            "terminal_haircut": 0.5,
            **config,
        }
    )
    runs = []
    for _ in range(episodes):
        env.reset(seed=0)
        terms = []
        for actions in SCRIPT + [{"agent_0": PASS, "agent_1": PASS}]:
            _obs, _r, _t, trunc, infos = env.step(actions)
            terms.append(infos["agent_0"]["reward_terms"]["nav_term"])
        assert _t["__all__"] and not trunc["__all__"]  # the horizon terminates (#506)
        runs.append(terms)
    return env, runs


def test_step_valuation_liquidation_charges_the_position_while_it_is_held():
    env, [terms] = _play_steps(step_valuation="liquidation")
    assert env.step_valuation == "liquidation"
    # Step 2: agent_0 buys 11 @ 50 and no one bids, so all 11 are worth 50 x 0.5:
    # 10,000 - 550 + 275 = 9,725. Step 3: agent_1 bids 6 @ 48, so 6 x 48 + 5 x 24 = 408:
    # 9,858. Step 4, the last: the same book, so no change.
    assert terms == pytest.approx([0.0, -275 / 10_000, 133 / 10_000, 0.0])


def test_step_valuation_moves_the_charge_without_changing_its_total():
    _env, [marked] = _play_steps()
    _env, [stepped] = _play_steps(step_valuation="liquidation")
    assert marked == pytest.approx([0.0, 0.0, 0.0, -142 / 10_000])
    assert sum(stepped) == pytest.approx(sum(marked))


def test_step_valuation_starts_each_episode_from_the_starting_cash():
    _env, runs = _play_steps(episodes=2, step_valuation="liquidation")
    assert runs[1] == pytest.approx(runs[0])


def test_bad_step_valuation_is_refused():
    with pytest.raises(ValueError, match="step_valuation"):
        continuousDoubleAuctionEnv({"num_of_agents": 2, "step_valuation": "settlement"})
