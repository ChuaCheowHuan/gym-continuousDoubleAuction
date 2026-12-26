"""What mypy checks type-checks clean (issue #148, #152), the coverage floor stays configured, and
the tree is formatted.

mypy's files are `[tool.mypy] files` in pyproject.toml: gym-CDA's whole `envs/` (the exchange step,
the layout and the research overlays as well as the ledger, traders and book) and its whole `train/`
(the policy, rollout, PPO, league, checkpoints and probes). Until issue #553 they were the deleted
RLlib package's `envs/`.
"""

import subprocess
import sys

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_what_mypy_checks_is_clean():
    result = subprocess.run(
        [sys.executable, "-m", "mypy"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=300
    )
    assert result.returncode == 0, (
        "mypy found problems in the files [tool.mypy] lists in pyproject.toml "
        "(install the dev extra: pip install -e '.[dev]'):\n"
        + result.stdout[-3000:]
        + result.stderr[-500:]
    )


def test_mypy_covers_all_of_envs():
    """The exchange step and the research overlays were left out once; keep all of `envs/` in."""
    import tomllib

    files = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "mypy"
    ]
    assert "gym_continuousDoubleAuction_jax/envs" in files["files"], files["files"]


def test_mypy_covers_all_of_train():
    """The trainer was left out until it was annotated to `envs/`'s standard; keep it in."""
    import tomllib

    files = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "mypy"
    ]
    assert "gym_continuousDoubleAuction_jax/train" in files["files"], files["files"]


def test_the_coverage_floor_is_configured():
    """`pytest --cov` fails below `fail_under` (issue #148); keep the floor from being dropped."""
    import tomllib

    with open(REPO_ROOT / "pyproject.toml", "rb") as fh:
        config = tomllib.load(fh)
    floor = config["tool"]["coverage"]["report"]["fail_under"]
    assert 80 <= floor < 100
    assert config["tool"]["coverage"]["run"]["branch"] is True


def test_the_tree_is_formatted():
    """`ruff format --check` finds nothing to change (issue #148).

    The tree was formatted in one pass; this keeps it from drifting back. The ruff version is
    pinned in the dev extra because formatter output can change between releases.
    """
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        "ruff would reformat these files (run `ruff format .`; install the dev extra if "
        "ruff is missing: pip install -e '.[dev]'):\n"
        + result.stdout[-2000:]
        + result.stderr[-500:]
    )
