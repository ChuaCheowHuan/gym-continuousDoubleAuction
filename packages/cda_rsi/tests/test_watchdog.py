"""scripts/windows/rsi_watchdog.py: restart a run task that is marked Running with no runner.

The decision is a pure function, so it is tested here on every platform; the PowerShell calls
that read the task state and restart it only run on the Windows PC.
"""

import importlib.util
import ntpath
import os

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(HERE, "scripts", "windows", "rsi_watchdog.py")


@pytest.fixture(scope="module")
def watchdog():
    spec = importlib.util.spec_from_file_location("rsi_watchdog", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # importing must not touch any task or file
    return module


def test_a_running_task_with_a_runner_is_left_alone(watchdog):
    assert watchdog.decide("Running", 1, suspect=False) == "ok"


def test_the_first_check_without_a_runner_only_marks_it_suspect(watchdog):
    """One check can fall between the runner exiting and Task Scheduler noticing."""
    assert watchdog.decide("Running", 0, suspect=False) == "suspect"


def test_the_second_check_without_a_runner_restarts_the_task(watchdog):
    assert watchdog.decide("Running", 0, suspect=True) == "restart"


@pytest.mark.parametrize("state", ["Ready", "Disabled", "", None])
def test_a_task_that_is_not_running_clears_the_mark(watchdog, state):
    assert watchdog.decide(state, 0, suspect=True) == "clear"
    assert watchdog.decide(state, 0, suspect=False) == "ok"


def test_a_runner_back_after_a_suspect_check_clears_the_mark(watchdog):
    assert watchdog.decide("Running", 2, suspect=True) == "clear"


def test_the_defaults_are_the_repository_layout(watchdog):
    args = watchdog.parse_args([])
    assert args.task == "RSI runner"
    assert args.runner_pattern == r"cda_rsi\.runner run"
    assert args.launcher_pattern == r"run_queue\.ps1"
    # the default is a Windows path; read it as one on any OS (os.path on Linux would not split it)
    assert ntpath.normpath(args.runs).endswith(r"gym-continuousDoubleAuction\runs")
