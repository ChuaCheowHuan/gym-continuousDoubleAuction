"""cda_rsi's CI workflow: read-only, pinned, bounded, and run with what the package offers.

The workflow is the repository root's `.github/workflows/cda_rsi.yml` (GitHub runs workflows
and reads Dependabot's config only from the root of gym-CDA's repository).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent.parent
WORKFLOW = REPO / ".github" / "workflows" / "cda_rsi.yml"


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


def test_every_job_has_a_timeout():
    """A hung Ray session would otherwise hold a runner for GitHub's six-hour default."""
    text = WORKFLOW.read_text()
    jobs = re.findall(r"^\s+runs-on:", text, flags=re.M)
    assert jobs and len(re.findall(r"^\s+timeout-minutes:\s*\d+", text, flags=re.M)) == len(jobs)


def test_the_packages_it_offers_as_methods_are_installed_from_the_same_commit():
    """jepa, ppo_cbp and ppo_discorl come from cda_jepa, cda_cbp and cda_disco_rl; the L2
    search tests refuse a plan whose methods are not installed."""
    text = WORKFLOW.read_text()
    for package in ("../cda_jepa", "../cda_cbp", "../cda_disco_rl"):
        assert package in text, package


def test_it_runs_the_checks_of_rule_4():
    """CLAUDE.md rule 4: pytest, then ruff format and pyflakes."""
    text = WORKFLOW.read_text()
    assert "python -m pytest -q" in text
    assert "ruff format --check ." in text
    assert "pyflakes cda_rsi tests" in text


def test_dependabot_keeps_the_pins_current():
    config = (REPO / ".github" / "dependabot.yml").read_text()
    assert 'package-ecosystem: "github-actions"' in config
