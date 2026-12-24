from typing import ClassVar

"""The episode-end NAV conservation check, in both halves.

The sum of every agent's NAV must equal the cash the system started with: the
ledger is Decimal end to end, so nothing is created or destroyed by trading,
only moved. A violation means the ledger is corrupt and every reward computed
from NAV after it is meaningless, which is why the run stops.

**The check is in two pieces, and the split is the point.** It used to be one:
`on_episode_end` raised, and the raise was the stop. That works only at
`num_env_runners=0`. The hook runs on the env runner, so with remote sampling
the raise arrives as a `RayTaskError` from `sample()`, RLlib's
`restart_failed_env_runners` (True by default) logs it through Ray's own logger
and restarts the actor, and `algo.train()` returns normally - the run carries on
training on the ledger the check just condemned. The raise also destroyed the
evidence: `synchronous_parallel_sample` asks each runner for
`(sample(), get_metrics())` in one call, so a throwing `sample()` means the
metrics for that runner are discarded with the error. See docs/11 §5.2.1.

So now the callback *reports* - the ERROR, `nav_conservation_error`, and a
`nav_conservation_violations` count - and `train._check_nav_conservation` acts
on it, on the driver, where an exception genuinely ends a run. These tests cover
both halves and the seam between them.
"""

import logging
import math
import sys
import os
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

# Add the project root to sys.path to allow imports from gym_continuousDoubleAuction
# Assuming the tests are run from the project root or the test directory
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from ray.rllib.utils.metrics import ENV_RUNNER_RESULTS

from gym_continuousDoubleAuction.train.callbk.league_based_self_play_callback import (
    NAV_VIOLATIONS_METRIC,
    SelfPlayCallback,
)
from gym_continuousDoubleAuction.train.train import (
    NavConservationError,
    TrainConfig,
    _check_nav_conservation,
    nav_violations,
)

LOGGER = "gym_continuousDoubleAuction"


class MockEpisode:
    def __init__(self, id, last_info):
        self.id_ = id
        self.last_info = last_info

    def get_infos(self, index, **kwargs):
        if index == -1:
            return self.last_info
        return {}


class MockEnv:
    def __init__(self, init_cash, num_of_agents):
        self.init_cash = init_cash
        self.num_of_agents = num_of_agents


def _emitted(metrics, name):
    """The last call that logged `name`, or None."""
    found = None
    for call in metrics.log_value.call_args_list:
        if call.args and call.args[0] == name:
            found = call
    return found


class TestNAVCallback:
    def setup_method(self):
        self.init_cash = 1000000
        self.num_agents = 4
        self.mock_env = MockEnv(self.init_cash, self.num_agents)
        self.mock_runner = MagicMock()
        # Mocking the config in env_runner to test the robust parameter retrieval
        self.mock_runner.config = MagicMock()
        self.mock_runner.config.env_config = {
            "init_cash": self.init_cash,
            "num_of_agents": self.num_agents,
        }

    def _callback(self, **kwargs):
        """A callback that writes no episode record.

        The previous version of these tests left `episode_data_dir` at its
        configured default, so running them dropped files into the repo's
        `episode_data/` - which is where the two committed .pkl fixtures came
        from.
        """
        kwargs.setdefault("episode_data_dir", None)
        return SelfPlayCallback(num_trainable_policies=2, num_random_policies=2, **kwargs)

    def _end_episode(self, callback, episode_id, nav_each, metrics_logger=None):
        info = {f"agent_{i}": {"NAV": str(float(nav_each))} for i in range(self.num_agents)}
        callback.on_episode_end(
            episode=MockEpisode(episode_id, info),
            env_runner=self.mock_runner,
            metrics_logger=metrics_logger,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

    def test_conserved_navs_pass_and_log_zero_error(self):
        callback = self._callback()
        metrics = MagicMock()

        self._end_episode(callback, "ep_success", self.init_cash, metrics)

        assert _emitted(metrics, "nav_conservation_error").args[1] == pytest.approx(0.0)

    def test_a_conserved_episode_reports_zero_violations(self):
        """The counter is emitted every episode, not only on a violation.

        A key that only appears when something is wrong forces the driver to
        distinguish "no violations" from "the metric never arrived" - which are
        different states with the same reading, and the second one is what a
        crashed runner produces.
        """
        callback = self._callback()
        metrics = MagicMock()

        self._end_episode(callback, "ep_success", self.init_cash, metrics)

        call = _emitted(metrics, NAV_VIOLATIONS_METRIC)
        assert call.args[1] == 0.0
        assert call.kwargs["reduce"] == "sum"

    def test_a_violation_is_counted_and_does_not_raise(self):
        """The hook reports; the driver decides.

        Raising here is what used to happen, and on an env runner it is
        swallowed by RLlib's fault tolerance - so it stopped nothing and cost
        the iteration its metrics.
        """
        callback = self._callback()
        assert callback.strict_nav_check is True
        metrics = MagicMock()

        self._end_episode(callback, "ep_failure", self.init_cash - 1000, metrics)

        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0
        assert _emitted(metrics, "nav_conservation_error").args[1] == pytest.approx(
            1000.0 * self.num_agents
        )

    def test_a_violation_is_logged_as_an_error(self, caplog):
        callback = self._callback()

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            self._end_episode(callback, "ep_failure", self.init_cash - 1000)

        assert "NAV conservation VIOLATED" in caplog.text
        assert any(r.levelno == logging.ERROR for r in caplog.records)

    def test_a_sub_cent_violation_prints_the_exact_gap(self, caplog):
        """#409: the report rounded the gap to cents, so a real sub-cent break read
        "difference 0.00" and said neither how large it was nor its sign."""
        callback = self._callback()

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            self._end_episode(callback, "ep_sub_cent", Decimal(self.init_cash) - Decimal("0.001"))

        assert "difference -0.004 exceeds" in caplog.text

    def test_a_violation_names_the_market_it_happened_in(self, caplog):
        """#409: a regime-sampling run draws each episode's market, and the report did not
        say which one broke. The curriculum wrapper's `regime_name` and the env's market
        settings go on the violation."""
        self.mock_env.regime_name = "exo_taker_10bps"
        self.mock_env.terminal_valuation = "settlement"
        self.mock_env.step_clearing = "sequential"
        callback = self._callback()

        with caplog.at_level(logging.ERROR, logger=LOGGER):
            self._end_episode(callback, "ep_market", self.init_cash - 1000)

        assert "Market: regime exo_taker_10bps" in caplog.text
        assert "terminal_valuation settlement" in caplog.text
        assert "step_clearing sequential" in caplog.text

    def test_tolerance_admits_a_difference_below_it(self):
        """The tolerance is headroom for real cash leaving the system, not
        arithmetic slack: the check is Decimal end to end, so it is what
        separates a legitimate difference from a corrupt ledger."""
        drift = 0.001
        per_agent = self.init_cash + drift / self.num_agents

        tolerant = self._callback(nav_tolerance=1.0)
        metrics = MagicMock()
        self._end_episode(tolerant, "ep_within", per_agent, metrics)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 0.0

        strict = self._callback(nav_tolerance=1e-9)
        metrics = MagicMock()
        self._end_episode(strict, "ep_outside", per_agent, metrics)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0

    def test_a_breach_is_caught_at_an_account_size_float_cannot_resolve(self):
        """The check must be Decimal end to end, not float.

        At init_cash 1e15 the spacing between adjacent floats near the total is
        0.5, so a real quarter-dollar of destroyed cash rounds to exactly 0.0 -
        the old float() round trip reported perfect conservation and the run
        continued on a corrupt ledger. Decimal sees the 0.25. The cliff is at
        roughly init_cash 1e10; see docs/16 §16.10.
        """
        self.init_cash = 10**15
        self.mock_env = MockEnv(self.init_cash, self.num_agents)
        callback = self._callback()
        metrics = MagicMock()

        # 0.0625 short per agent = 0.25 destroyed across the four of them.
        info = {
            f"agent_{i}": {"NAV": str(Decimal(self.init_cash) - Decimal("0.0625"))}
            for i in range(self.num_agents)
        }
        callback.on_episode_end(
            episode=MockEpisode("ep_large", info),
            env_runner=self.mock_runner,
            metrics_logger=metrics,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0
        assert _emitted(metrics, "nav_conservation_error").args[1] == pytest.approx(0.25)

    def test_one_bad_episode_is_not_hidden_by_later_good_ones(self):
        """Through a real MetricsLogger, not a mock. The error was logged with
        `window=1`, which reduces to the *last* episode's value: one broken
        episode followed by conserved ones read 0.0 for the iteration, the
        opposite of what the comment beside it promised."""
        from ray.rllib.utils.metrics.metrics_logger import MetricsLogger

        callback = self._callback()
        metrics = MetricsLogger(root=True)
        self._end_episode(callback, "ep_bad", self.init_cash - 125, metrics)
        self._end_episode(callback, "ep_ok_1", self.init_cash, metrics)
        self._end_episode(callback, "ep_ok_2", self.init_cash, metrics)

        assert metrics.peek("nav_conservation_error") == pytest.approx(500.0)

    def test_conservation_error_is_exactly_zero_not_merely_close(self):
        """Decimal end to end means the expected error is 0, so a tolerance of
        0 is a usable setting rather than an impossible one."""
        callback = self._callback(nav_tolerance=0.0)
        metrics = MagicMock()

        # Long fractional tails that cancel exactly - what the ledger produces.
        tails = [
            "0.000000000000000000001",
            "-0.000000000000000000001",
            "0.000000000000000000002",
            "-0.000000000000000000002",
        ]
        info = {
            f"agent_{i}": {"NAV": str(Decimal(self.init_cash) + Decimal(t))}
            for i, t in enumerate(tails)
        }
        callback.on_episode_end(
            episode=MockEpisode("ep_exact", info),
            env_runner=self.mock_runner,
            metrics_logger=metrics,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

        assert _emitted(metrics, "nav_conservation_error").args[1] == 0.0
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 0.0

    def test_no_metrics_logger_is_tolerated(self):
        """The hook is also driven by tests and by a runner mid-restore."""
        callback = self._callback()
        self._end_episode(callback, "ep_failure", self.init_cash - 1000, None)

    def test_config_supplies_the_defaults(self):
        """Neither knob is a literal in the callback."""
        from gym_continuousDoubleAuction.config_loader import group

        league = group("train_config.json", "league_self_play")
        callback = self._callback()

        assert callback.nav_tolerance == league["nav_tolerance"]
        assert callback.strict_nav_check == league["strict_nav_check"]


class TestATerminatedAgentStillCounts:
    """A bankrupt agent drops out of `info`; its NAV must not drop out too.

    docs/29 S2-4. Once a bankrupt agent is terminated it stops appearing in
    `info` from its terminal step onward, and the check reads the *final*
    step's info. Summing only what is there leaves the total short by exactly
    that agent's NAV, so every episode containing a bankruptcy would read as a
    conservation violation - and in a strict run, halt it - for a ledger that
    is entirely intact. `on_episode_step` therefore carries each agent's last
    reported NAV forward.
    """

    def setup_method(self):
        self.init_cash = 1000000
        self.num_agents = 4
        self.mock_env = MockEnv(self.init_cash, self.num_agents)
        self.mock_runner = MagicMock()
        self.mock_runner.config = MagicMock()
        self.mock_runner.config.env_config = {
            "init_cash": self.init_cash,
            "num_of_agents": self.num_agents,
        }

    def _callback(self):
        return SelfPlayCallback(
            num_trainable_policies=2,
            num_random_policies=2,
            episode_data_dir=None,
        )

    def _step(self, callback, episode, info):
        episode.last_info = info
        callback.on_episode_step(
            episode=episode,
            env_runner=self.mock_runner,
            metrics_logger=None,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

    def test_the_last_reported_nav_is_carried_forward(self):
        callback = self._callback()
        metrics = MagicMock()
        episode = MockEpisode("ep_bankrupt", {})

        # Every agent alive, each holding a quarter of the system's cash.
        share = self.init_cash
        self._step(callback, episode, {f"agent_{i}": {"NAV": str(float(share))} for i in range(4)})

        # agent_0 goes bankrupt at a NAV of -60 - non-zero deliberately, so
        # the total is only right if that number is actually carried. The
        # survivors hold what it lost plus the 60 it went under by.
        survivor = (Decimal(4 * share) + Decimal(60)) / 3
        self._step(
            callback,
            episode,
            {
                "agent_0": {"NAV": "-60"},
                **{f"agent_{i}": {"NAV": str(survivor)} for i in (1, 2, 3)},
            },
        )
        final = {f"agent_{i}": {"NAV": str(survivor)} for i in (1, 2, 3)}
        self._step(callback, episode, final)

        episode.last_info = final
        callback.on_episode_end(
            episode=episode,
            env_runner=self.mock_runner,
            metrics_logger=metrics,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

        assert _emitted(metrics, "nav_conservation_error").args[1] == pytest.approx(0.0)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 0.0

    def test_a_genuine_breach_is_still_caught_when_an_agent_terminated(self):
        """The guard against a carry-forward that hides real corruption."""
        callback = self._callback()
        metrics = MagicMock()
        episode = MockEpisode("ep_broken", {})

        share = self.init_cash
        self._step(callback, episode, {f"agent_{i}": {"NAV": str(float(share))} for i in range(4)})
        # agent_0 terminates at 0, and the survivors do NOT absorb its loss -
        # a quarter of the system's cash has simply evaporated.
        final = {f"agent_{i}": {"NAV": str(float(share))} for i in (1, 2, 3)}
        self._step(callback, episode, {"agent_0": {"NAV": "0.0"}, **final})
        self._step(callback, episode, final)

        episode.last_info = final
        callback.on_episode_end(
            episode=episode,
            env_runner=self.mock_runner,
            metrics_logger=metrics,
            env=self.mock_env,
            env_index=0,
            rl_module=None,
        )

        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0


class _Acc:
    def __init__(self, nav):
        self.nav = Decimal(nav)


class _Trader:
    def __init__(self, ID, nav):
        self.ID = ID
        self.acc = _Acc(nav)


class _LedgerEnv(MockEnv):
    """A finished env whose accounts can be read, as RLlib's sub-env can be."""

    def __init__(self, init_cash, navs):
        super().__init__(init_cash, len(navs))
        self.traders = [_Trader(i, nav) for i, nav in enumerate(navs)]

    @property
    def unwrapped(self):
        return self


class _VectorEnv:
    """The shape RLlib passes on an env runner: sub-envs under `.envs`."""

    def __init__(self, *envs):
        self.envs = list(envs)

    @property
    def unwrapped(self):
        return self


class TestATerminatedAgentWithAPositionStillCounts:
    """A bankrupt agent's NAV keeps moving after its last report.

    `set_done` pulls a bankrupt trader's resting orders but leaves its
    position, and `mark_to_mkt` keeps marking every trader. So after its last
    report the terminated agent's real NAV moves one way and the survivors on
    the other side of its position move the other. Adding its *frozen* NAV to
    the survivors' *live* ones reports a breach of `position * price move` on a
    ledger that is exact - which halted CDA_train.ipynb on iteration 1 with a
    578,800 "violation". The check reads the finished env's own accounts.
    """

    init_cash = 1000000

    def setup_method(self):
        self.mock_runner = MagicMock()
        self.mock_runner.config = MagicMock()
        self.mock_runner.config.env_config = {
            "init_cash": self.init_cash,
            "num_of_agents": 4,
        }

    def _callback(self):
        return SelfPlayCallback(
            num_trainable_policies=2,
            num_random_policies=2,
            episode_data_dir=None,
        )

    def _run(self, env, final_navs):
        """agent_0 reports -60 then terminates; the market moves on without it."""
        callback = self._callback()
        metrics = MagicMock()
        episode = MockEpisode("ep_short_squeeze", {})
        for info in (
            {"agent_0": {"NAV": "-60"}, **{f"agent_{i}": {"NAV": "1333353.33"} for i in (1, 2, 3)}},
            {f"agent_{i}": {"NAV": final_navs[i]} for i in (1, 2, 3)},
        ):
            episode.last_info = info
            callback.on_episode_step(
                episode=episode,
                env_runner=self.mock_runner,
                metrics_logger=None,
                env=env,
                env_index=0,
                rl_module=None,
            )
        callback.on_episode_end(
            episode=episode,
            env_runner=self.mock_runner,
            metrics_logger=metrics,
            env=env,
            env_index=0,
            rl_module=None,
        )
        return metrics

    # agent_0 is short; the price rose after it terminated, so it lost a further
    # 174,105 and the survivors gained exactly that between them.
    FINAL: ClassVar[list[str]] = ["-174165", "1391388", "1391388", "1391389"]

    def test_the_ledger_is_read_from_the_finished_env(self):
        env = _LedgerEnv(self.init_cash, self.FINAL)
        metrics = self._run(env, self.FINAL)
        assert _emitted(metrics, "nav_conservation_error").args[1] == 0.0
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 0.0

    def test_the_sub_env_is_found_under_a_vector_env(self):
        other = _LedgerEnv(self.init_cash, ["1"] * 4)
        env = _VectorEnv(_LedgerEnv(self.init_cash, self.FINAL), other)
        metrics = self._run(env, self.FINAL)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 0.0

    def test_the_frozen_nav_alone_would_have_read_as_a_breach(self):
        """Without accounts to read, the carry is all there is - and it is short."""
        metrics = self._run(MockEnv(self.init_cash, 4), self.FINAL)
        assert _emitted(metrics, "nav_conservation_error").args[1] == 174105.0
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0

    def test_an_env_that_is_not_this_episode_is_not_trusted(self):
        """Accounts that disagree with what was reported are ignored (e.g. a reset)."""
        env = _LedgerEnv(self.init_cash, ["1000000"] * 4)
        metrics = self._run(env, self.FINAL)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0

    def test_a_genuine_breach_in_the_ledger_is_still_caught(self):
        broken = ["-174165", "1391388", "1391388", "1000000"]
        env = _LedgerEnv(self.init_cash, broken)
        metrics = self._run(env, broken)
        assert _emitted(metrics, NAV_VIOLATIONS_METRIC).args[1] == 1.0


class TestDriverCheck:
    """The half that actually stops the run.

    Everything here reads the result dict RLlib hands back, because that is the
    only channel a violation on a remote env runner travels on.
    """

    def _cfg(self, **kwargs):
        return TrainConfig(episode_data_dir=None, **kwargs)

    def _result(self, violations):
        return {ENV_RUNNER_RESULTS: {NAV_VIOLATIONS_METRIC: violations}}

    def test_a_clean_iteration_passes(self):
        _check_nav_conservation(3, self._result(0.0), self._cfg())

    def test_a_violation_stops_a_strict_run(self):
        cfg = self._cfg(strict_nav_check=True)

        with pytest.raises(NavConservationError, match="iteration 7"):
            _check_nav_conservation(7, self._result(2.0), cfg)

    def test_it_is_still_an_assertion_error(self):
        """docs/11 §1.5 has always documented this as an AssertionError, and any
        `except AssertionError` written around a training call still works."""
        assert issubclass(NavConservationError, AssertionError)

    def test_a_non_strict_run_warns_and_continues(self, caplog):
        cfg = self._cfg(strict_nav_check=False)

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            _check_nav_conservation(7, self._result(2.0), cfg)

        assert "strict_nav_check is off" in caplog.text

    def test_the_driver_says_where_the_detail_is(self, caplog):
        """With remote runners the per-episode ERROR is in a *worker's* file.
        A driver log that only said "violated" would send a reader to the one
        file that does not have the numbers."""
        cfg = self._cfg(strict_nav_check=False)

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            _check_nav_conservation(1, self._result(1.0), cfg)

        assert "run.<pid>.<worker>.log" in caplog.text

    def test_a_missing_metric_reads_as_no_violations(self):
        """An iteration that completed no episode never emits the counter, and
        that must not look like a failure of its own."""
        assert nav_violations({}) == 0.0
        assert nav_violations({ENV_RUNNER_RESULTS: {}}) == 0.0
        _check_nav_conservation(1, {}, self._cfg(strict_nav_check=True))

    def test_an_unreadable_metric_reads_as_no_violations(self):
        """RLlib nests metrics differently across versions. A shape this cannot
        parse must degrade to "nothing seen", not stop a healthy run."""
        assert nav_violations({ENV_RUNNER_RESULTS: {NAV_VIOLATIONS_METRIC: {}}}) == 0.0

    def test_a_nan_metric_reads_as_no_violations(self):
        """RLlib reduces an empty window to NaN: at 9 runners x 4 envs no episode
        of 512 steps ends in the first iterations. That is "nothing checked", not
        a broken ledger, and must not stop a strict run."""
        assert nav_violations(self._result(float("nan"))) == 0.0
        _check_nav_conservation(3, self._result(float("nan")), self._cfg(strict_nav_check=True))

    @staticmethod
    def _runner_stats(this_iteration):
        """One env runner's reduced metrics for its second iteration. The first
        iteration ended a clean episode, so the key exists; `this_iteration`
        holds the counts of episodes that ended in the second (maybe none)."""
        from ray.rllib.utils.metrics.metrics_logger import MetricsLogger

        runner = MetricsLogger()
        runner.log_value(NAV_VIOLATIONS_METRIC, 0.0, reduce="sum")
        runner.reduce()
        for value in this_iteration:
            runner.log_value(NAV_VIOLATIONS_METRIC, value, reduce="sum")
        return runner.reduce()

    def _driver_result(self, *runners):
        """The driver's result as RLlib's own MetricsLogger reduces it, so the
        NaN here is RLlib's and not a value this test chose."""
        from ray.rllib.utils.metrics.metrics_logger import MetricsLogger

        driver = MetricsLogger()
        driver.aggregate(list(runners), key=ENV_RUNNER_RESULTS)
        reduced = driver.reduce()[ENV_RUNNER_RESULTS]
        return {ENV_RUNNER_RESULTS: {k: v.peek() for k, v in reduced.items()}}

    def test_runners_that_ended_no_episode_do_not_stop_a_strict_run(self):
        result = self._driver_result(self._runner_stats([]), self._runner_stats([]))
        assert math.isnan(result[ENV_RUNNER_RESULTS][NAV_VIOLATIONS_METRIC])
        _check_nav_conservation(3, result, self._cfg(strict_nav_check=True))

    def test_a_violation_beside_an_idle_runner_still_stops_the_run(self):
        """The NaN guard must not hide a real violation: an idle runner's empty
        window is dropped by RLlib's sum, and the other runner's 1 survives."""
        result = self._driver_result(self._runner_stats([]), self._runner_stats([0.0, 1.0]))
        with pytest.raises(NavConservationError, match="1 episode"):
            _check_nav_conservation(4, result, self._cfg(strict_nav_check=True))


def test_episode_account_metrics_include_an_agent_terminated_midway():
    """Through a real MultiAgentEpisode. `get_infos(-1)` is the last *env*
    step, which an agent bankrupted earlier is not part of, so it was missing
    from `episode_nav_min` - exactly the extreme loss that metric exists to
    show. Each agent's own last info (`env_steps=False`) still has it."""
    from ray.rllib.env.multi_agent_episode import MultiAgentEpisode
    from ray.rllib.utils.metrics.metrics_logger import MetricsLogger

    episode = MultiAgentEpisode(agent_module_ids={"agent_0": "policy_0", "agent_1": "policy_0"})
    episode.add_env_reset(
        observations={"agent_0": 0, "agent_1": 0},
        infos={"agent_0": {"NAV": "100"}, "agent_1": {"NAV": "100"}},
    )
    episode.add_env_step(
        observations={"agent_0": 1, "agent_1": 1},
        actions={"agent_0": 0, "agent_1": 0},
        rewards={"agent_0": 0.0, "agent_1": 0.0},
        infos={"agent_0": {"NAV": "110"}, "agent_1": {"NAV": "0"}},
        terminateds={"agent_1": True, "__all__": False},
        truncateds={"__all__": False},
    )
    episode.add_env_step(
        observations={"agent_0": 2},
        actions={"agent_0": 0},
        rewards={"agent_0": 0.0},
        infos={"agent_0": {"NAV": "200"}},
        terminateds={"__all__": False},
        truncateds={"agent_0": True, "__all__": True},
    )

    runner = MagicMock()
    runner.config.env_config = {"init_cash": 100, "num_of_agents": 2}
    metrics = MetricsLogger(root=True)
    SelfPlayCallback(
        num_trainable_policies=1, num_random_policies=1, episode_data_dir=None
    ).on_episode_end(
        episode=episode,
        env_runner=runner,
        metrics_logger=metrics,
        env=MockEnv(100, 2),
        env_index=0,
        rl_module=None,
    )

    assert metrics.peek("episode_nav_min") == 0.0
    assert metrics.peek("episode_nav_max") == 200.0
