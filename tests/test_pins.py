"""Each pinned version has one value across the repository (CONTRIBUTING §3, "Pins").

ruff, mypy and the gym-CDA refs the packages' CI pins are copied where a file cannot read them
(package extras, workflow steps), and these tests make the copies agree, so moving a pin is one
edit plus whatever these tests name. A checkout install also takes its versions from the lock file.
"""

import re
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
    the lock at build time, so the image has no second copy of a pin; its base is pinned by digest."""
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


# pyflakes was pinned only by the removed packages' workflows; ruff's F rules replace it here.
@pytest.mark.parametrize("tool", ["ruff"])
def test_a_lint_tool_is_pinned_to_one_version_everywhere(tool):
    installs = _installs(tool)
    assert installs, tool
    unpinned = {f: r for f, rs in installs.items() for r in rs if "==" not in r}
    assert unpinned == {}, f"{tool} installed without a pin: {unpinned}"
    versions = {r for rs in installs.values() for r in rs}
    assert len(versions) == 1, f"{tool} pinned to more than one version: {installs}"
