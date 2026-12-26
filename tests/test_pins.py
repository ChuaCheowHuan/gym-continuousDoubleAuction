"""Each pinned version has one value across the repository (CONTRIBUTING §3, "Pins").

ruff, mypy and the gym-CDA refs the packages' CI pins are copied where a file cannot read them
(package extras, workflow steps), and these tests make the copies agree, so moving a pin is one
edit plus whatever these tests name. Ray, torch and gymnasium went with the RLlib implementation
(#553), and a test here keeps them out of every install.
"""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# packages/ holds none at present (the research material was removed, changelog 237); a new one is picked up.
PACKAGES = sorted(
    p
    for p in ((ROOT / "packages").iterdir() if (ROOT / "packages").is_dir() else ())
    if (p / "pyproject.toml").exists()
)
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


class TestTheRLlibStackIsGone:
    """Nothing imports Ray, torch or gymnasium since #553, so nothing installs them."""

    STACK = ("ray", "torch", "gymnasium")

    def test_the_lock_pins_none_of_them(self):
        pins = re.findall(r"^([A-Za-z][\w.-]*)", _text(ROOT / "requirements-lock.txt"), flags=re.M)
        assert not {p.lower() for p in pins} & set(self.STACK)

    @pytest.mark.parametrize("tool", STACK)
    def test_no_setup_extra_workflow_or_tool_installs_one(self, tool):
        assert _installs(tool) == {}, tool

    def test_no_workflow_uses_the_pytorch_index(self):
        for path in WORKFLOWS:
            assert "download.pytorch.org" not in _text(path), path.name


# Every install of the development set: CI's repository-checks job, the local CI, and the session hook.
DEV_INSTALLS = [
    *WORKFLOWS,
    ROOT / "tools" / "local_ci.py",
    ROOT / ".claude" / "hooks" / "session-start.sh",
]


def test_setup_py_is_the_one_list_of_direct_requirements():
    """requirements.txt repeated setup.py's install_requires and `plot` extra, so it is gone: a
    development install is `pip install -e ".[dev,plot]"`, and requirements-lock.txt is the resolved set."""
    assert not (ROOT / "requirements.txt").exists()
    for path in DEV_INSTALLS:
        text = _text(path).replace("requirements-lock.txt", "")
        assert "requirements.txt" not in text, path.relative_to(ROOT).as_posix()
    installs = "\n".join(_text(path) for path in DEV_INSTALLS)
    assert 'pip install -e ".[dev,plot]"' in _text(ROOT / ".github" / "workflows" / "tests.yml")
    assert '".[dev,plot]"' in _text(ROOT / "tools" / "local_ci.py")
    assert '-e ".[dev,plot]"' in _text(ROOT / ".claude" / "hooks" / "session-start.sh")
    assert ".[dev]\"" not in installs


def test_every_checkout_install_is_constrained_by_the_lock():
    """Issue #581: CI audited requirements-lock.txt and then installed whatever was newest."""
    for path in (ROOT / ".github" / "workflows" / "tests.yml", DEV_INSTALLS[-1]):
        installs = [
            line
            for line in _text(path).splitlines()
            if "pip install" in line and re.search(r"\s-e\s", line) and "#" not in line
        ]
        assert installs, path.name
        for line in installs:
            assert "-c requirements-lock.txt" in line, line.strip()
    local_ci = _text(ROOT / "tools" / "local_ci.py")
    assert '"-e", ".[dev,plot]", "-c", "requirements-lock.txt"' in local_ci


def test_the_gpu_image_takes_its_versions_from_the_lock():
    """`docker/gpu/Dockerfile` installs the lock, then the CUDA wheel of the lock's own jax, read from
    the lock at build time, so the image has no second copy of a pin; its base is pinned by digest, and it
    installs none of the RLlib stack."""
    text = _text(ROOT / "docker" / "gpu" / "Dockerfile")
    steps = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert re.search(r"^FROM [\w./-]+@sha256:[0-9a-f]{64}\s*$", steps, flags=re.M), (
        "base not pinned by digest"
    )
    assert "pip install -r /tmp/requirements-lock.txt" in steps
    assert "s/^jax==//p" in steps and 'jax[cuda12]==${JAX_VERSION}' in steps
    assert not re.search(r"==\d", steps), (
        "a version written into the image instead of read from the lock"
    )
    for name in TestTheRLlibStackIsGone.STACK:
        assert not re.search(rf"\b{name}\b", steps), name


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
    out = {}
    # {package: its workflow file}. Empty: the packages that had workflows were removed. Add an
    # entry here, and an Area in tools/local_ci.py, when a package gets a workflow of its own.
    package_workflows: dict[str, str] = {}
    for package, name in package_workflows.items():
        import yaml  # PyYAML came with Ray; it is needed only once a package has a workflow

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
