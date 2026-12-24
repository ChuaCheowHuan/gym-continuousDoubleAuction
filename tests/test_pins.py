"""Each pinned version has one value across the repository (CONTRIBUTING §3, "Pins").

torch is read from `requirements-lock.txt` wherever a file can read it; ruff, pyflakes, mypy and
the gym-CDA refs the packages' CI pins are copied where a file cannot (package extras, workflow
steps), and these tests make the copies agree, so moving a pin is one edit plus whatever these
tests name.
"""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = sorted(p for p in (ROOT / "packages").iterdir() if (p / "pyproject.toml").exists())
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
# Where a tool can be pinned: gym-CDA's setup.py, the packages' extras, the workflows, the
# local CI. (The docs quote versions too; they say what was run, not what is installed.)
PIN_SOURCES = [ROOT / "setup.py", *(p / "pyproject.toml" for p in PACKAGES), *WORKFLOWS]
PIN_SOURCES += [ROOT / "tools" / "local_ci.py", ROOT / "tools" / "dev_env.py"]


def _text(path):
    return path.read_text(encoding="utf-8")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    return module


def _lock_torch():
    (version,) = re.findall(r"^torch==(\S+)$", _text(ROOT / "requirements-lock.txt"), flags=re.M)
    return version


def _installs(tool):
    """{file: [the requirement as written]} for every install of `tool` in PIN_SOURCES."""
    found = {}
    pattern = re.compile(rf"""(?<![\w.-]){tool}(?:==[\w.]+|[<>]=?[\w.]+)?(?=["'\s,\]]|$)""")
    for path in PIN_SOURCES:
        text = _text(path)
        if path.suffix == ".yml":
            text = "\n".join(line for line in text.splitlines() if "pip install" in line)
        elif path.suffix == ".py" and path.parent.name == "tools":
            text = "\n".join(line for line in text.splitlines() if "PIP +" in line)
        else:  # setup.py and pyproject.toml: requirement strings only, not comments
            text = "\n".join(re.findall(r'"([^"]*)"', text))
        hits = pattern.findall(text)
        if hits:
            found[path.relative_to(ROOT).as_posix()] = hits
    return found


class TestTorchComesFromTheLockFile:
    def test_no_workflow_or_tool_writes_its_own_torch_version(self):
        for path in [*WORKFLOWS, ROOT / "tools" / "local_ci.py", ROOT / "tools" / "dev_env.py"]:
            assert not re.search(r"torch==\d", _text(path)), path.name

    def test_every_workflow_that_installs_torch_reads_the_lock_file(self):
        for path in WORKFLOWS:
            text = _text(path)
            if "download.pytorch.org" in text:
                assert "grep '^torch==' " in text and "requirements-lock.txt" in text, path.name

    def test_the_local_ci_and_the_dev_env_read_it(self, tmp_path):
        lock = tmp_path / "requirements-lock.txt"
        lock.write_text("numpy==1\ntorch==9.9.9\n")
        assert _load("local_ci").torch_requirement(tmp_path) == "torch==9.9.9"
        assert "torch==9.9.9" in _load("dev_env").torch_install(Path("py"), "cpu", None, lock)
        assert _load("local_ci").torch_requirement(ROOT) == f"torch=={_lock_torch()}"

    def test_the_docker_image_pins_the_same_torch(self):
        assert f"torch=={_lock_torch()}" in _text(
            ROOT / "deprecated" / "docker" / "ml" / "dockerfile_ray_torch"
        )


# pyflakes was pinned only by the removed packages' workflows; ruff's F rules replace it here.
@pytest.mark.parametrize("tool", ["ruff"])
def test_a_lint_tool_is_pinned_to_one_version_everywhere(tool):
    installs = _installs(tool)
    assert installs, tool
    unpinned = {f: r for f, rs in installs.items() for r in rs if "==" not in r}
    assert unpinned == {}, f"{tool} installed without a pin: {unpinned}"
    versions = {r for rs in installs.values() for r in rs}
    assert len(versions) == 1, f"{tool} pinned to more than one version: {installs}"


def _workflow_pins():
    """{package: the gym-CDA ref its workflow's pinned job installs, or None (tree only)}."""
    import yaml

    out = {}
    # {package: its workflow file}. Empty: the packages that had workflows were removed. Add an
    # entry here, and an Area in tools/local_ci.py, when a package gets a workflow of its own.
    package_workflows: dict[str, str] = {}
    for package, name in package_workflows.items():
        jobs = yaml.safe_load(_text(ROOT / ".github" / "workflows" / name))["jobs"]
        refs = [
            r
            for job in jobs.values()
            for r in job.get("strategy", {}).get("matrix", {}).get("gym_cda_ref", [])
            if r != "tree"
        ]
        out[package] = refs[0] if refs else None
    return out


def test_the_local_ci_pins_what_the_workflows_pin():
    local_ci = _load("local_ci")
    assert {name: area.ci_ref for name, area in local_ci.AREAS.items() if name != "gym-cda"} == (
        _workflow_pins()
    )
