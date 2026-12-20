"""The order book, the accounts and the traders import without Ray.

`gym_continuousDoubleAuction.envs` used to import the Gymnasium env eagerly, and the env
subclasses RLlib's `MultiAgentEnv`, so importing `envs.orderbook`, `envs.account` or
`envs.agent` loaded Ray as a side effect. A caller that only wants the matching engine
and the ledger (the JAX market's checks against gym-CDA, for one) paid for the whole RL
stack, and could not run where Ray is not installed.

The env is now loaded on first use of the name `continuousDoubleAuctionEnv`, which is
what `gymnasium.make("continuousDoubleAuction-v0")` asks for. Each import below runs in
a fresh interpreter, because Ray may already be loaded in this one.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run(code: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True
    )


@pytest.mark.parametrize(
    "stmt",
    [
        "from gym_continuousDoubleAuction.envs.orderbook.orderbook import OrderBook",
        "from gym_continuousDoubleAuction.envs.account.account import Account",
        "from gym_continuousDoubleAuction.envs.agent.trader import Trader",
    ],
)
def test_matching_engine_ledger_and_trader_do_not_load_ray(stmt):
    done = _run(f"import sys\n{stmt}\nassert 'ray' not in sys.modules, 'ray was imported'")
    assert done.returncode == 0, done.stderr


def test_the_env_is_still_reachable_from_the_package_and_from_gymnasium():
    done = _run(
        "import gymnasium\n"
        "import gym_continuousDoubleAuction.envs as envs\n"
        "from gym_continuousDoubleAuction.envs import continuousDoubleAuctionEnv\n"
        "assert envs.continuousDoubleAuctionEnv is continuousDoubleAuctionEnv\n"
        "assert 'continuousDoubleAuctionEnv' in envs.__all__\n"
        "env = gymnasium.make('continuousDoubleAuction-v0').unwrapped\n"
        "assert type(env) is continuousDoubleAuctionEnv\n"
        "try:\n"
        "    envs.not_a_name\n"
        "except AttributeError:\n"
        "    pass\n"
        "else:\n"
        "    raise SystemExit('a missing name must raise AttributeError')\n"
    )
    assert done.returncode == 0, done.stderr
