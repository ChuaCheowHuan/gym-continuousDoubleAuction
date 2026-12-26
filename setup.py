"""
Packaging for gym-continuousDoubleAuction: gym-CDA, the JAX package `gym_continuousDoubleAuction_jax`.

Install (editable, for development):
    pip install -e ".[dev,plot]"

setup.py is the one list of direct requirements; requirements-lock.txt is the resolved set
that CI audits.

gym-CDA alone:
    pip install .

    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv)

The RLlib implementation it replaced was deprecated into `deprecated/` and deleted with issue #553;
its code is in git history at the tag `rllib-final` (docs/history/rllib/MOVED.md).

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

`_BuildPyWithConfig` stages the root `config/*.json` into `gym_continuousDoubleAuction_jax/config/`
at build time, and `package_data` puts it in the distribution - which is where the package's
`config_dir()` looks after the repository root. Nothing moves and no path in the docs changes. The
staged copy is a build artefact, is git-ignored, and is never preferred in-tree because
`config_dir()` checks the repo root first.
"""

import os
import shutil

from setuptools import setup, find_packages
from setuptools.command.build_py import build_py as _build_py

_HERE = os.path.abspath(os.path.dirname(__file__))
#: gym-CDA, at the repository root.
_JAX_PACKAGE = "gym_continuousDoubleAuction_jax"
_TEST_DIRS = ["*test", "*test.*", "test.*", "test"]

#: Canonical config tree (repo root) and the in-package copy built from it.
_CONFIG_SRC = os.path.join(_HERE, "config")
_CONFIG_DSTS = (os.path.join(_HERE, _JAX_PACKAGE, "config"),)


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
        "league-based self-play, in JAX (gym_continuousDoubleAuction_jax)."
    ),
    packages=find_packages(include=[_JAX_PACKAGE, _JAX_PACKAGE + ".*"], exclude=_TEST_DIRS),
    package_data={_JAX_PACKAGE: ["config/*.json"]},
    cmdclass={"build_py": _BuildPyWithConfig},
    # Only 3.12 is CI-tested (see .github/workflows/tests.yml). >=3.10 is not
    # claimed: numpy stopped shipping 3.10/3.11 wheels partway through its 2.x
    # series, which is exactly what broke the old 3.11 CI job. <3.13 until 3.13
    # is tested: a checkpoint does not cross minor versions (#353, #369).
    python_requires=">=3.12,<3.13",
    # gym-CDA's own requirements: what `gym_continuousDoubleAuction_jax` imports at module level,
    # outside test/, bench/ and visualize/ (#550).
    install_requires=[
        # The floor is 2.2, not 2.5: numpy has no 3.10 wheels from 2.3.0 onward and no
        # 3.11 wheels from 2.5.0 onward, and a floor should not break an install that
        # skips python_requires (pip install --ignore-requires-python, an older pip).
        "numpy>=2.2,<3",
        # CPU wheels from PyPI; the versions the `jax-port` CI job installs. On a GPU box,
        # install the CUDA wheel of the same jax over them.
        "jax==0.12.1",
        "optax==0.2.9",
    ],
    extras_require={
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
