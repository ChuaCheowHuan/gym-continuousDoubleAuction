from typing import ClassVar

"""The pure half of `train.evaluate`: unbatching, summarising, rendering."""

import numpy as np
import pytest
import torch
import tree

from gym_continuousDoubleAuction.train import evaluate


def _row(agent, module, ret, nav, trades=3, passf=0.1, rej=0.0, unm=0.2, share=0.5, term=False):
    return {
        "agent": agent,
        "module": module,
        "return": ret,
        "final_nav": nav,
        "nav_change_frac": None if nav is None else nav / 1e6 - 1,
        "num_trades": trades,
        "pass_fraction": passf,
        "rejection_fraction": rej,
        "unmatched_fraction": unm,
        "passive_fill_share": share,
        "terminated": term,
    }


EPISODES = [
    {
        "episode": 0,
        "steps": 10,
        "agents": [
            _row("agent_0", "policy_0", 1.0, 1_010_000),
            _row("agent_1", "policy_2", -1.0, 990_000, share=None),
        ],
    },
    {
        "episode": 1,
        "steps": 10,
        "agents": [
            _row("agent_0", "policy_0", 3.0, 1_030_000, term=True),
            _row("agent_1", "policy_2", -3.0, 970_000, share=None),
        ],
    },
]


def test_unbatch_handles_dicts_tensors_and_discrete():
    batched = {
        "category": torch.tensor([4]),
        "size": torch.tensor([[0.25]]),
        "order_slot": np.array([2]),
    }
    out = evaluate._unbatch(batched)
    assert out["category"] == 4 and isinstance(out["category"], int)
    assert out["order_slot"] == 2
    assert out["size"].shape == (1,) and float(out["size"][0]) == 0.25


def test_summarise_means_per_module():
    s = evaluate.summarise(EPISODES)
    assert set(s) == {"policy_0", "policy_2"}
    assert s["policy_0"]["agent_episodes"] == 2
    assert s["policy_0"]["return"] == 2.0
    assert s["policy_0"]["nav_change_frac"] == pytest.approx(0.02)
    assert s["policy_0"]["terminated"] == 1
    assert s["policy_2"]["passive_fill_share"] is None, "no fills -> no share, not 0"


def test_render_has_a_row_per_module():
    text = evaluate.render(evaluate.summarise(EPISODES))
    lines = text.splitlines()
    assert lines[0].startswith("| module | agent-eps | return | nav change |")
    assert any(l.startswith("| policy_0 | 2 | 2 | 2.00% |") for l in lines), text
    assert any("| - |" in l for l in lines if l.startswith("| policy_2"))


def test_the_parser_builds_from_the_cli_defaults(capsys):
    """Every flag's default comes from config (`cda_evaluate`); a missing key fails here."""
    with pytest.raises(SystemExit) as exit_:
        evaluate.main(["--help"])
    assert exit_.value.code == 0 and "--episodes" in capsys.readouterr().out


class _ScriptedEnv:
    """Two agents; agent_1 goes bankrupt on step 2 and leaves, agent_0 runs to
    the truncation at step 4 - the shape the real env gives a mid-episode
    bankruptcy: the terminated agent is absent from every later step."""

    possible_agents: ClassVar[list[str]] = ["agent_0", "agent_1"]
    init_cash = 100

    def reset(self, seed=None):
        self.t = 0
        self.agents = list(self.possible_agents)
        return {a: None for a in self.agents}, {}

    def step(self, actions):
        self.t += 1
        acting = list(self.agents)
        infos = {
            a: {
                "NAV": "100",
                "is_pass_action": 1,
                "num_rejected_step": 0,
                "num_unmatched_step": 0,
                "num_passive_fills_step": 0,
                "num_trades_step": 0,
                "num_trades": 0,
            }
            for a in acting
        }
        terminateds = {a: False for a in acting}
        if self.t == 2:
            terminateds["agent_1"] = True
            infos["agent_1"]["NAV"] = "0"
            self.agents = ["agent_0"]
        terminateds["__all__"] = False
        truncateds = {"__all__": self.t >= 4}
        return ({a: None for a in acting}, {a: 0.0 for a in acting}, terminateds, truncateds, infos)


class TestMidEpisodeBankruptcy:
    """An agent bankrupted before the last step was reported as not
    terminated - it is missing from the final `terminateds` - and its activity
    fractions were divided by the whole episode's length."""

    @staticmethod
    def _roll(monkeypatch):
        class _Algo:
            config = type("C", (), {"normalize_actions": True, "clip_actions": False})()

            def get_module(self, module_id):
                return None

        monkeypatch.setattr(evaluate, "act", lambda *args, **kwargs: {})
        record = evaluate.roll_episode(
            _Algo(),
            _ScriptedEnv(),
            lambda agent, ep: "policy_0",
            episode_index=0,
            seed=0,
            deterministic=True,
        )
        return {row["agent"]: row for row in record["agents"]}

    def test_it_is_reported_terminated(self, monkeypatch):
        rows = self._roll(monkeypatch)
        assert rows["agent_1"]["terminated"] is True
        assert rows["agent_0"]["terminated"] is False

    def test_its_fractions_cover_the_steps_it_played(self, monkeypatch):
        rows = self._roll(monkeypatch)
        assert rows["agent_1"]["pass_fraction"] == 1.0, "it passed on both of its 2 steps"
        assert rows["agent_0"]["pass_fraction"] == 1.0


class TestARelativeCheckpointPath:
    """Every command in docs/26 passes `results/chkpt/iter_<n>`, and Ray's
    `Algorithm.from_checkpoint` reads a bare relative path as a URI with no
    scheme and raises (#316). The path reaches Ray absolute."""

    def test_it_reaches_ray_as_an_absolute_path(self, tmp_path, monkeypatch):
        from ray.rllib.algorithms.algorithm import Algorithm

        class _Stop(Exception):
            pass

        seen = {}

        def _from_checkpoint(path, *args, **kwargs):
            seen["path"] = path
            raise _Stop

        monkeypatch.setattr(Algorithm, "from_checkpoint", staticmethod(_from_checkpoint))
        (tmp_path / "iter_00001").mkdir()
        monkeypatch.chdir(tmp_path)
        with pytest.raises(_Stop):
            evaluate.evaluate("iter_00001", episodes=1, seed=0, deterministic=True)
        assert seen["path"] == str(tmp_path / "iter_00001")


class TestARestoreIsGuardedLikeTraining:
    """`train.evaluate` restores with the same two guards as a training resume
    (#336). Without them RLlib swallows the unpickle ImportError of a checkpoint
    trained with an extension that is not installed here, builds with no config,
    and fails with "'NoneType' object has no attribute 'to_dict'"."""

    @staticmethod
    def _never_restore(monkeypatch):
        from ray.rllib.algorithms.algorithm import Algorithm

        def _from_checkpoint(path, *args, **kwargs):
            raise AssertionError("from_checkpoint must not be reached")

        monkeypatch.setattr(Algorithm, "from_checkpoint", staticmethod(_from_checkpoint))

    def test_a_checkpoint_whose_extension_is_missing_names_it(self, tmp_path, monkeypatch):
        import json

        from gym_continuousDoubleAuction.envs.layout_version import LAYOUT_KEY, layout_stamp
        from gym_continuousDoubleAuction.train import extensions
        from gym_continuousDoubleAuction.train.checkpoint import LEAGUE_STATE_FILE

        self._never_restore(monkeypatch)
        (tmp_path / LEAGUE_STATE_FILE).write_text(
            json.dumps(
                {
                    LAYOUT_KEY: layout_stamp(),
                    extensions.EXTENSIONS_STATE_KEY: {"no_such_extension": "0.1.0"},
                }
            )
        )
        with pytest.raises(ValueError, match="no_such_extension 0.1.0, which are not installed"):
            evaluate.evaluate(str(tmp_path), episodes=1, seed=0, deterministic=True)

    def test_a_class_that_cannot_be_imported_is_named(self, tmp_path, monkeypatch):
        from ray.rllib.utils.checkpoints import Checkpointable

        self._never_restore(monkeypatch)
        # A protocol-0 pickle of a global from a module that does not exist.
        (tmp_path / Checkpointable.CLASS_AND_CTOR_ARGS_FILE_NAME).write_bytes(
            b"cno_such_module_for_336\nThing\n."
        )
        with pytest.raises(ImportError, match="Cannot restore .*no_such_module_for_336"):
            evaluate.evaluate(str(tmp_path), episodes=1, seed=0, deterministic=True)

    def test_a_checkpoint_from_another_python_minor_is_named(self, tmp_path, monkeypatch):
        """#367: the version check runs before RLlib unpickles anything."""
        import json
        import sys

        from gym_continuousDoubleAuction.envs.layout_version import LAYOUT_KEY, layout_stamp
        from gym_continuousDoubleAuction.train.checkpoint import (
            LEAGUE_STATE_FILE,
            PYTHON_VERSION_KEY,
        )

        self._never_restore(monkeypatch)
        other = [sys.version_info[0], sys.version_info[1] + 1]
        (tmp_path / LEAGUE_STATE_FILE).write_text(
            json.dumps({LAYOUT_KEY: layout_stamp(), PYTHON_VERSION_KEY: other})
        )
        with pytest.raises(ValueError, match="was written by Python"):
            evaluate.evaluate(str(tmp_path), episodes=1, seed=0, deterministic=True)


@pytest.fixture(scope="module")
def stateful_setup():
    """An untrained `lstm` and `transformer` module, and one observation."""
    from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction.test.test_encoder_architectures import build_module

    env = continuousDoubleAuctionEnv({})
    agent = env.agents[0]
    spaces = (env.get_observation_space(agent), env.get_action_space(agent))
    obs, _ = env.reset(seed=0)
    return build_module(spaces, "lstm"), build_module(spaces, "transformer"), obs[agent]


class TestAStatefulModule:
    """`act` on an `lstm` module (issue #401).

    `act` fed one observation with no time rank and no recurrent state, so a
    stateful module could not be played at all: evaluate.py and every scorer
    built on `act` (cda_rsi's evaluator) crashed on the first step.
    """

    def test_plays_several_steps_and_carries_its_state(self, stateful_setup):
        module, _, obs = stateful_setup
        assert module.is_stateful()
        memory: dict = {}
        action = evaluate.act(module, obs, True, True, False, memory=memory)
        first = [t.clone() for t in tree.flatten(memory["state"])]
        evaluate.act(module, obs, True, True, False, memory=memory)
        second = tree.flatten(memory["state"])

        assert module.action_space.contains(action)
        assert any(not torch.equal(a, b) for a, b in zip(first, second))

    def test_without_memory_it_says_why(self, stateful_setup):
        module, _, obs = stateful_setup
        with pytest.raises(ValueError, match="memory"):
            evaluate.act(module, obs, True, True, False)

    def test_a_stateless_module_ignores_memory(self, stateful_setup):
        _, module, obs = stateful_setup
        memory: dict = {}
        torch.manual_seed(0)
        with_memory = evaluate.act(module, obs, False, True, False, memory=memory)
        torch.manual_seed(0)
        without = evaluate.act(module, obs, False, True, False)

        assert memory == {}
        for key in without:
            assert np.array_equal(np.asarray(with_memory[key]), np.asarray(without[key]))

    def test_roll_episode_plays_it_with_a_state_per_agent(self, stateful_setup):
        """The evaluate loop gives each agent its own state, fresh each episode."""
        from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import (
            continuousDoubleAuctionEnv,
        )

        module, _, _ = stateful_setup

        class _Algo:
            config = type("C", (), {"normalize_actions": True, "clip_actions": False})()

            def get_module(self, module_id):
                return module

        env = continuousDoubleAuctionEnv({"max_step": 5})
        record = evaluate.roll_episode(
            _Algo(), env, lambda agent, ep: "policy_0", 0, seed=0, deterministic=True
        )
        assert record["steps"] == 5


class _HorizonEnv(_ScriptedEnv):
    """`_ScriptedEnv` with the horizon reported as the env reports it since #506: every agent still
    in the episode is terminated on the last step, and nothing truncates."""

    def step(self, actions):
        obs, rewards, terminateds, truncateds, infos = super().step(actions)
        if self.t >= 4:
            terminateds = {a: True for a in terminateds}
            truncateds = {"__all__": False}
            self.agents = []
        return obs, rewards, terminateds, truncateds, infos


def test_the_horizon_is_not_a_bankruptcy(monkeypatch):
    """Only an agent whose NAV reached zero is reported terminated ("bankrupt" in the table): the
    horizon terminates everyone still in the episode, and they are solvent."""

    class _Algo:
        config = type("C", (), {"normalize_actions": True, "clip_actions": False})()

        def get_module(self, module_id):
            return None

    monkeypatch.setattr(evaluate, "act", lambda *args, **kwargs: {})
    record = evaluate.roll_episode(
        _Algo(),
        _HorizonEnv(),
        lambda agent, ep: "policy_0",
        episode_index=0,
        seed=0,
        deterministic=True,
    )
    rows = {row["agent"]: row for row in record["agents"]}
    assert record["steps"] == 4
    assert rows["agent_1"]["terminated"] is True  # NAV 0 on step 2
    assert rows["agent_0"]["terminated"] is False  # terminated by the horizon, NAV 100
