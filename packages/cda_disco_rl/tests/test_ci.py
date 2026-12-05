"""The CI workflow is part of the supply chain this package ships (#35, #36)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "cda_discorl.yml"

#: The workflow patch needs a push with the `workflow` scope, which an agent session lacks.
PENDING = pytest.mark.xfail(strict=True, reason="waits for the workflow patch (#37)")


def test_the_token_is_read_only():
    text = WORKFLOW.read_text()
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", text, flags=re.M)


@PENDING
def test_every_action_is_pinned_to_a_commit():
    """A movable tag lets the action's owner change what CI runs."""
    uses = re.findall(r"^\s*-\s*uses:\s*(\S+)(?:\s+#.*)?$", WORKFLOW.read_text(), flags=re.M)
    assert uses
    for action in uses:
        ref = action.rsplit("@", 1)[-1]
        assert re.fullmatch(r"[0-9a-f]{40}", ref), action


@PENDING
def test_every_job_has_a_timeout():
    """A hung Ray session would otherwise hold a runner for GitHub's six-hour default."""
    text = WORKFLOW.read_text()
    jobs = re.findall(r"^\s+runs-on:", text, flags=re.M)
    assert jobs and len(re.findall(r"^\s+timeout-minutes:\s*\d+", text, flags=re.M)) == len(jobs)


def test_dependabot_keeps_the_pins_current():
    config = (ROOT / ".github" / "dependabot.yml").read_text()
    assert 'package-ecosystem: "github-actions"' in config
