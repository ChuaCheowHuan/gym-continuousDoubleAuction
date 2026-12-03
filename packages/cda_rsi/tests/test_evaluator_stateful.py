"""The evaluator's `Module` seat with a stateful (lstm) module (gym-CDA issue #401).

The seat called gym-CDA's `act` with one observation and no recurrent state, so an lstm
candidate crashed on its first step and Phase 3b had to run without lstm. The seat now keeps
the module's state between steps and drops it at `reset`. A stateless module must play exactly
as before: the change may not move any score already on record.
"""

import copy

import numpy as np
import pytest

from cda_rsi.evaluator import opponents, panel as panel_mod
from cda_rsi.evaluator.play import make_env, play_episode

torch = pytest.importorskip("torch")
tree = pytest.importorskip("tree")
evaluate = pytest.importorskip("gym_continuousDoubleAuction.train.evaluate")
if "memory" not in evaluate.act.__code__.co_varnames:  # pragma: no cover - old gym-CDA
    pytest.skip("needs gym-CDA with stateful act (PR #402)", allow_module_level=True)
arch = pytest.importorskip("gym_continuousDoubleAuction.test.test_encoder_architectures")

MAX_STEP = 12


def env_config():
    config = copy.deepcopy(panel_mod.load_panel()["protocol"]["env"])
    config["max_step"] = MAX_STEP
    return config


@pytest.fixture(scope="module")
def modules():
    """An untrained lstm and mlp module for one seat of the evaluator's market."""
    env = make_env(dict(env_config(), num_of_agents=2))
    agent = env.possible_agents[0]
    spaces = (env.get_observation_space(agent), env.get_action_space(agent))
    obs, _ = env.reset(seed=0)
    return arch.build_module(spaces, "lstm"), arch.build_module(spaces, "mlp"), obs[agent]


def test_a_stateful_module_plays_a_whole_episode(modules):
    lstm, _, _ = modules
    seats = [opponents.Module(lstm), opponents.Random()]
    result = play_episode(env_config(), seats, seed=3)

    assert result["steps"] == MAX_STEP
    assert result["seats"][0]["steps"] == MAX_STEP


def test_the_seat_carries_the_state_and_reset_drops_it(modules):
    lstm, _, obs = modules
    seat = opponents.Module(lstm, deterministic=True)
    seat.reset(0)
    seat.act(None, 0, obs)
    first = [t.clone() for t in tree.flatten(seat.memory["state"])]
    seat.act(None, 0, obs)
    second = tree.flatten(seat.memory["state"])
    assert any(not torch.equal(a, b) for a, b in zip(first, second))

    seat.reset(0)
    assert seat.memory == {}


def test_a_stateless_module_acts_exactly_as_before(modules):
    _, mlp, obs = modules
    seat = opponents.Module(mlp)
    seat.reset(7)
    via_seat = [seat.act(None, 0, obs) for _ in range(3)]

    torch.manual_seed(7)
    direct = [evaluate.act(mlp, obs, False, True, clip=False) for _ in range(3)]

    assert seat.memory == {}
    for a, b in zip(via_seat, direct):
        for key in b:
            assert np.array_equal(np.asarray(a[key]), np.asarray(b[key]))
