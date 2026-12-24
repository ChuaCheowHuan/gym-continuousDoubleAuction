"""Tests for ci configuration.

Moved from `test_s4_docs_and_tooling.py` by issue #361; the class docstrings keep the
original issue numbers.
"""

import re

import pytest


from pathlib import Path


_HISTORY = {"16_verification_log.md", "17_changelog.md", "27_agent_skills.md"}


def _leaves(tree, prefix=""):
    for key, value in tree.items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and value:
            yield from _leaves(value, prefix + key + ".")
        else:
            yield prefix + key


class TestCiSmokeRunIsDescribedAsCiRunsIt:
    """#266: CLAUDE.md and doc 27 called `CDA_rand --steps 200 --agents 4` the CI smoke run;
    the workflow runs it with no arguments."""

    @staticmethod
    def _ci_command():
        lines = Path(".github/workflows/tests.yml").read_text(encoding="utf-8").splitlines()
        at = next(i for i, line in enumerate(lines) if "Random-agent env smoke run" in line)
        return next(l.split("run:", 1)[1].strip() for l in lines[at:] if "run:" in l)

    def test_the_workflow_runs_the_defaults(self):
        assert self._ci_command() == "python deprecated/gym_continuousDoubleAuction/CDA_rand.py"

    def test_agents_md_quotes_the_command_ci_runs(self):
        assert self._ci_command() in Path("AGENTS.md").read_text(encoding="utf-8")


class TestCiRunsTheIntegrationSuiteOnce:
    """CI's first step runs `pytest deprecated/gym_continuousDoubleAuction/test` and its third runs
    `pytest deprecated/gym_continuousDoubleAuction/test/integration`. Without a default ignore the first
    step collected the integration suite as well, so CI built every real Algorithm twice."""

    INTEGRATION = "deprecated/gym_continuousDoubleAuction/test/integration"

    @staticmethod
    def _collected(*args):
        import subprocess
        import sys

        out = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", *args],
            capture_output=True,
            text=True,
            timeout=300,
        ).stdout
        return [line for line in out.splitlines() if "::" in line]

    def test_the_default_run_leaves_the_integration_suite_out(self):
        collected = self._collected("deprecated/gym_continuousDoubleAuction/test")
        assert collected, "nothing collected"
        assert not [t for t in collected if t.startswith(self.INTEGRATION)]


class TestThe20261108ReviewHardening:
    """#357/#362-#365: the security items that are configuration and prose."""

    @staticmethod
    def _workflow():
        return Path(".github/workflows/tests.yml").read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        "name", sorted(p.name for p in Path(".github/workflows").glob("*.yml")) or ["missing"]
    )
    def test_the_token_is_read_only_and_every_action_is_sha_pinned(self, name):
        """Every workflow, the packages' included: their own suites checked only some of them,
        and cda_cbp's none."""
        workflow = Path(".github/workflows", name).read_text(encoding="utf-8")
        assert re.search(r"^permissions:\n  contents: read$", workflow, re.M)
        uses = re.findall(r"^ +- uses: +(\S+)(.*)$", workflow, re.M)
        assert uses, "no `uses:` steps found"
        for action, tail in uses:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", action), action
            assert re.search(r"#\s*v\d+", tail), f"{action} has no tag comment"

    @pytest.mark.parametrize(
        "name", sorted(p.name for p in Path(".github/workflows").glob("*.yml")) or ["missing"]
    )
    def test_every_job_has_a_timeout(self, name):
        """#433: a hung job (a Ray session that never exits) held a runner for GitHub's
        six-hour default. Every workflow, the packages' included."""
        workflow = Path(".github/workflows", name).read_text(encoding="utf-8")
        jobs = re.findall(r"^\s+runs-on:", workflow, re.M)
        timeouts = re.findall(r"^\s+timeout-minutes:\s*\d+", workflow, re.M)
        assert jobs and len(timeouts) == len(jobs), name

    def test_dependabot_keeps_the_action_pins_current(self):
        dependabot = Path(".github/dependabot.yml").read_text(encoding="utf-8")
        assert "github-actions" in dependabot
        assert re.search(r"interval:\s*\"?weekly", dependabot)

    def test_ci_audits_the_lockfile(self):
        workflow = self._workflow()
        assert "pip-audit -r requirements-lock.txt --no-deps --disable-pip" in workflow

    def test_an_ignored_vulnerability_names_its_reason_and_local_ci_ignores_the_same_ones(self):
        """The audit may skip a finding that has no fix yet, but only by ID and with the reason in
        the comment above it (the workflow's own rule), and the local CI must skip the same."""
        workflow = self._workflow()
        lines = workflow.splitlines()
        code = [line for line in lines if not line.strip().startswith("#")]
        ids = re.findall(r"--ignore-vuln (\S+)", "\n".join(code))
        for vuln in ids:
            at = next(
                i
                for i, line in enumerate(lines)
                if f"--ignore-vuln {vuln}" in line and not line.strip().startswith("#")
            )
            reason = " ".join(
                line for line in lines[max(0, at - 8) : at] if line.strip().startswith("#")
            )
            assert vuln in reason and "fix" in reason, f"{vuln} is ignored with no reason beside it"
        local = Path("tools/local_ci.py").read_text(encoding="utf-8")
        assert re.findall(r'"--ignore-vuln",\s*"(\S+?)"', local) == ids

    def test_the_docker_usage_keeps_jupyter_local_and_warns_about_the_socket(self):
        ml = Path("deprecated/docker/ml/dockerfile_ray_torch").read_text(encoding="utf-8")
        assert "-p 127.0.0.1:8888:8888" in ml
        assert "root-equivalent" in ml or "loopback" in ml
        gemini = Path("docker/gemini/dockerfile").read_text(encoding="utf-8")
        assert "root-equivalent" in gemini
        docs = Path("deprecated/docs/19_docker.md").read_text(encoding="utf-8")
        assert "-p 127.0.0.1:8888:8888" in docs

    def test_the_docker_images_run_unprivileged_from_pinned_bases(self):
        # #377/#378: no root, no world-writable tree, bases by digest, tools by version.
        for path in ("deprecated/docker/ml/dockerfile_ray_torch", "docker/gemini/dockerfile"):
            text = Path(path).read_text(encoding="utf-8")
            users = re.findall(r"^USER\s+(\S+)", text, re.M)
            assert users and users[-1] not in ("root", "0"), path
            assert "--allow-root" not in text and "chmod -R 777" not in text, path
            bases = re.findall(r"^FROM\s+(\S+)", text, re.M)
            assert bases and all("@sha256:" in b for b in bases), path
            assert "--extra-index-url" not in text, path
        ml = Path("deprecated/docker/ml/dockerfile_ray_torch").read_text(encoding="utf-8")
        assert re.search(r"jupyterlab==\S+ notebook==\S", ml)
        # The CUDA minor of the base names the wheel index (19_docker.md §19.3).
        cuda = re.search(r"nvidia/cuda:(\d+)\.(\d+)\.\d+-cudnn-runtime", ml)
        assert cuda and f"/whl/cu{cuda[1]}{cuda[2]}" in ml
        gemini = Path("docker/gemini/dockerfile").read_text(encoding="utf-8")
        assert re.search(r"@google/gemini-cli@\d", gemini)
        assert "# node:22-bookworm" in gemini

    def test_every_checkpoint_loader_warns_that_it_unpickles_code(self):
        for relative in (
            "deprecated/gym_continuousDoubleAuction/train/cli.py",
            "deprecated/gym_continuousDoubleAuction/train/evaluate.py",
            "deprecated/gym_continuousDoubleAuction/train/export.py",
            "deprecated/gym_continuousDoubleAuction/train/probe/__main__.py",
        ):
            source = Path(relative).read_text(encoding="utf-8")
            assert "produced or trust" in source, relative
        for relative in ("docs/18_configuration.md", "docs/26_runbook.md"):
            text = Path(relative).read_text(encoding="utf-8")
            assert "weights_only=True" in text, relative


class TestPythonVersionIsPinnedToWhatCiTests:
    """#369/#398: `python_requires` said `>=3.12`, so pip installed on 3.13, which CI does not
    test and where a 3.12 checkpoint cannot load (#353). Pinned to the minor CI runs."""

    def test_python_requires_admits_only_the_tested_minor(self):
        setup = Path("setup.py").read_text(encoding="utf-8")
        assert 'python_requires=">=3.12,<3.13"' in setup
        workflow = Path(".github/workflows/tests.yml").read_text(encoding="utf-8")
        assert set(re.findall(r'python-version:\s*"([\d.]+)"', workflow)) == {"3.12"}


class TestEveryPackageIsTestedAgainstTheGymCdaBesideIt:
    """A package under packages/ with a pyproject.toml needs a workflow of its own. None has one at
    present: cda_jepa, cda_cbp, cda_disco_rl and cda_rsi, which had, were removed, and cda_selfplay
    has no pyproject.toml, so its tests run in tests.yml."""

    def test_every_package_has_a_workflow(self):
        packages = sorted(
            p.name for p in Path("packages").iterdir() if (p / "pyproject.toml").exists()
        )
        for name in packages:
            workflows = [
                w.read_text(encoding="utf-8")
                for w in Path(".github/workflows").glob("*.yml")
                if w.name != "tests.yml"
            ]
            assert any(f"packages/{name}/**" in w for w in workflows), name
