"""What this package pins for CI (#18).

The workflow's read-only token and SHA-pinned actions (#16, #20, #21) are checked for every
workflow by gym-CDA's `test_ci_configuration.py`.
"""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_ruff_is_pinned_in_the_test_extra():
    """#18: CI runs `ruff format --check`, so an unpinned ruff that reformats turns it red."""
    with open(ROOT / "pyproject.toml", "rb") as handle:
        extra = tomllib.load(handle)["project"]["optional-dependencies"]["test"]
    (ruff,) = [r for r in extra if r.startswith("ruff")]
    assert ruff.startswith("ruff=="), ruff
