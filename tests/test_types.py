"""What mypy checks type-checks clean (issues #148, #152).

mypy's files are `[tool.mypy] files` in pyproject.toml: gym-CDA's whole `envs/` (the exchange step
and the layout as well as the ledger, traders and book) and its whole `train/`
(the policy, rollout, PPO, league, checkpoints and probes).
"""

import subprocess
import sys
import tomllib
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


def test_mypy_covers_all_of_envs_and_train():
    """Both were partly left out once; keep the whole directories in."""
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    files = config["tool"]["mypy"]["files"]
    for name in ("envs", "train"):
        assert f"gym_continuousDoubleAuction_jax/{name}" in files, files
