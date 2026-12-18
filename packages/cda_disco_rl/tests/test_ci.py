"""The CI workflow is part of the supply chain this package ships (#35, #36).

Its read-only token and SHA-pinned actions are checked for every workflow by gym-CDA's
`test_ci_configuration.py`; this file holds what only this workflow promises.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The package lives in gym-CDA's repository under packages/cda_disco_rl; GitHub runs workflows
# only from the repository root.
REPO = ROOT.parent.parent
WORKFLOW = REPO / ".github" / "workflows" / "cda_discorl.yml"


def test_every_job_has_a_timeout():
    """A hung Ray session would otherwise hold a runner for GitHub's six-hour default."""
    text = WORKFLOW.read_text()
    jobs = re.findall(r"^\s+runs-on:", text, flags=re.M)
    assert jobs and len(re.findall(r"^\s+timeout-minutes:\s*\d+", text, flags=re.M)) == len(jobs)
