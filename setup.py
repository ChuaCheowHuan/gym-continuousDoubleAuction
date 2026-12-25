"""
Packaging for gym-continuousDoubleAuction.

Install (editable, for development, with the deprecated reference the tests compare against):
    pip install -r requirements.txt
    pip install -e ".[rllib,plot,dev]"

gym-CDA alone (no Ray, torch or gymnasium):
    pip install .

    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv)

The deprecated RLlib env, with the `rllib` extra, registers itself with gymnasium on
import of its top-level package:

    import gym_continuousDoubleAuction            # triggers register()
    env = gymnasium.make("continuousDoubleAuction-v0")

------------------------------------------------------------------------------
The RLlib implementation is deprecated
------------------------------------------------------------------------------
The JAX port (`gym_continuousDoubleAuction_jax/`, at the repo root) is gym-CDA now.
The RLlib package moved to `deprecated/gym_continuousDoubleAuction/` and keeps its
import name: `package_dir` below maps it, so an install still provides
`import gym_continuousDoubleAuction`. It stays because the JAX port's parity tests
run it as their reference (deprecated/MOVED.md). The distribution carries both:
`gym_continuousDoubleAuction_jax` from the repo root, which imports nothing of the
deprecated package at run time. The base requirements are gym-CDA's own (numpy, jax,
optax); the deprecated package's stack (Ray, torch, gymnasium, ...) is the `rllib`
extra (#550):

    pip install gym_continuousDoubleAuction            # gym-CDA, no Ray or torch
    pip install -e ".[rllib]"                          # plus the deprecated reference


------------------------------------------------------------------------------
The config tree ships inside the wheel
------------------------------------------------------------------------------
`config/` is checked in at the repo root, which is where `config_loader.
config_dir()` looks first and where every doc path points. That location is not
inside the package, so it was not in the built distribution at all: a wheel
built from this tree carried zero JSON files, and because the config reads are
default arguments evaluated at class-definition time (`Exchg_Helper`,
`Reward_Helper`, `Action_Helper`, `State_Helper`, `Trader`, `Account`), an
installed copy raised `FileNotFoundError` on *import* rather than on use.

`_BuildPyWithConfig` stages the root `config/*.json` into
`deprecated/gym_continuousDoubleAuction/config/` and `gym_continuousDoubleAuction_jax/config/`
at build time, and `package_data` puts both in the distribution - which is where each
package's `config_dir()` looks after the repository root. Nothing moves and no path in the docs
changes. The staged copies are build artefacts, are git-ignored, and is never
preferred in-tree because `config_dir()` checks the repo root first.
"""

import os
import shutil

from setuptools import setup, find_packages
from setuptools.command.build_py import build_py as _build_py

_HERE = os.path.abspath(os.path.dirname(__file__))
_PACKAGE = "gym_continuousDoubleAuction"
#: The folder the package sits in (deprecated/MOVED.md).
_SRC = "deprecated"
#: gym-CDA, at the repository root.
_JAX_PACKAGE = "gym_continuousDoubleAuction_jax"
_TEST_DIRS = ["*test", "*test.*", "test.*", "test"]

#: Canonical config tree (repo root) and the in-package copies built from it.
_CONFIG_SRC = os.path.join(_HERE, "config")
_CONFIG_DSTS = (
    os.path.join(_HERE, _SRC, _PACKAGE, "config"),
    os.path.join(_HERE, _JAX_PACKAGE, "config"),
)


def _stage_config():
    """Copy `config/*.json` into each package so the build can include it.

    Rebuilt from scratch each time rather than updated in place, so a file
    deleted from the canonical tree cannot survive in the staged one and end up
    shipped. Silently does nothing when the source is absent, which is the case
    when building from an unpacked sdist that already carries the staged copy.
    """
    if not os.path.isdir(_CONFIG_SRC):
        return
    for dst in _CONFIG_DSTS:
        shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst, exist_ok=True)
        for name in os.listdir(_CONFIG_SRC):
            if name.endswith(".json"):
                shutil.copy2(os.path.join(_CONFIG_SRC, name), os.path.join(dst, name))


class _BuildPyWithConfig(_build_py):
    """`build_py`, with the config tree staged into the package first."""

    def run(self):
        _stage_config()
        super().run()


setup(
    name="gym_continuousDoubleAuction",
    # Matches CITATION.cff and the README's citation block. They said 2.0.0
    # while this said 0.1.0, so `pip show` reported a version no document
    # mentioned.
    version="2.8.0",
    description=(
        "Multi-agent continuous double auction (limit order book) environment with "
        "league-based self-play, in JAX (gym_continuousDoubleAuction_jax), with the "
        "deprecated RLlib implementation it replaced kept as its reference."
    ),
    package_dir={"": _SRC, _JAX_PACKAGE: _JAX_PACKAGE},
    packages=find_packages(where=_SRC, exclude=_TEST_DIRS)
    + find_packages(include=[_JAX_PACKAGE, _JAX_PACKAGE + ".*"], exclude=_TEST_DIRS),
    package_data={_PACKAGE: ["config/*.json"], _JAX_PACKAGE: ["config/*.json"]},
    cmdclass={"build_py": _BuildPyWithConfig},
    # Only 3.12 is CI-tested (see .github/workflows/tests.yml). >=3.10 is not
    # claimed: numpy stopped shipping 3.10/3.11 wheels partway through its 2.x
    # series, which is exactly what broke the old 3.11 CI job. <3.13 until 3.13
    # is tested: a checkpoint does not cross minor versions (#353, #369).
    python_requires=">=3.12,<3.13",
    # gym-CDA's own requirements: what `gym_continuousDoubleAuction_jax` imports at module level,
    # outside test/, bench/ and visualize/ (#550). The deprecated reference package's stack
    # (Ray, torch, gymnasium) is the `rllib` extra, so installing gym-CDA no longer pulls it in.
    install_requires=[
        # See requirements.txt for why the floor is 2.2, not 2.5: numpy has no
        # 3.10 wheels from 2.3.0 onward, and no 3.11 wheels from 2.5.0 onward.
        "numpy>=2.2,<3",
        # CPU wheels from PyPI; the versions the `jax-port` CI job installs. On a GPU box,
        # install the CUDA wheel of the same jax over them.
        "jax==0.12.1",
        "optax==0.2.9",
    ],
    extras_require={
        # pip install -e ".[rllib]"
        #
        # Everything the deprecated RLlib package (deprecated/gym_continuousDoubleAuction) needs:
        # its env and its training stack. It stays an extra while deprecated/ remains, because
        # gym-CDA's parity tests run that package as their reference (deprecated/MOVED.md).
        "rllib": [
            # Base class of the reference env. Ray 2.57.x hard-pins gymnasium==1.2.2, so
            # the two are pinned together and cannot be bumped independently.
            "ray[rllib]==2.57.2",
            "gymnasium==1.2.2",
            "pandas>=3.0,<4",
            "sortedcontainers>=2.4",
            # Imported directly by the reference's train/episode_record.py and
            # probe/corpus.py. Transitive through ray[rllib], which is the reasoning that
            # produced S3-6 - so it is declared rather than relied on.
            "pyarrow>=15",
            "tabulate>=0.10",
            "torch>=2.13.0,<3",
            "tensorboardX>=2.6.5",
        ],
        # pip install -e ".[plot]": gym-CDA's charts (visualize/), which read the episode
        # record's Parquet through pandas.
        "plot": [
            "matplotlib>=3.11,<4",
            "scipy>=1.18,<2",
            "pandas>=3.0,<4",
            "pyarrow>=15",
        ],
        # pip install -e ".[parquet]": writing and reading the per-step episode record
        # (train/episode_record.py, train/probe/corpus.py). pyarrow is imported only there,
        # and only when a file is read or written.
        "parquet": ["pyarrow>=15"],
        # jax and optax are base requirements now; the name stays so that
        # `pip install -e ".[jax]"` in older instructions keeps working.
        "jax": [],
        # pytest runs the suite; ruff is what `test_lint.py` runs over the
        # package, tools and skill scripts, so lint is enforced by the same CI
        # step as the tests without a workflow change; hypothesis drives the
        # order-book invariant tests. pytest-cov for `pytest --cov` (the
        # [tool.coverage] tables in pyproject.toml scope it); the measured
        # number is in docs/10 section 7.
        "dev": [
            "pytest>=8",
            "hypothesis>=6.100",
            "pytest-cov>=5",
            "mypy==2.4.1",  # the version cda_cbp pins; one venv holds one mypy
            "ruff==0.17.4",
        ],
    },
)
