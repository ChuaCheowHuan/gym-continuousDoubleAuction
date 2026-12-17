"""The CI workflow is part of the supply chain this package ships (#16, #20, #21)."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The package lives in gym-CDA's repository under packages/cda_jepa; GitHub runs workflows
# and reads Dependabot's config only from the repository root.
REPO = ROOT.parent.parent
WORKFLOW = REPO / ".github" / "workflows" / "cda_jepa.yml"


def test_the_token_is_read_only():
    text = WORKFLOW.read_text()
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", text, flags=re.M)


def test_every_action_is_pinned_to_a_commit():
    """A movable tag lets the action's owner change what CI runs."""
    uses = re.findall(r"^\s*-\s*uses:\s*(\S+)(?:\s+#.*)?$", WORKFLOW.read_text(), flags=re.M)
    assert uses
    for action in uses:
        ref = action.rsplit("@", 1)[-1]
        assert re.fullmatch(r"[0-9a-f]{40}", ref), action


def test_dependabot_keeps_the_pins_current():
    config = (REPO / ".github" / "dependabot.yml").read_text()
    assert 'package-ecosystem: "github-actions"' in config


def test_ruff_is_pinned_in_the_test_extra():
    """#18: CI runs `ruff format --check`, so an unpinned ruff that reformats turns it red."""
    with open(ROOT / "pyproject.toml", "rb") as handle:
        extra = tomllib.load(handle)["project"]["optional-dependencies"]["test"]
    (ruff,) = [r for r in extra if r.startswith("ruff")]
    assert ruff.startswith("ruff=="), ruff
