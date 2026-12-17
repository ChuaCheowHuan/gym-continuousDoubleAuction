"""scripts/dev_env.py: one venv with gym-CDA and every package under packages/, editable.

The plan (which pip commands, with which settings) is pure, so it is checked here without
installing anything; CONTRIBUTING §1 and cda_rsi's docs/runner.md say how it is run.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev_env.py"


@pytest.fixture(scope="module")
def dev_env():
    spec = importlib.util.spec_from_file_location("dev_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)  # importing must not install anything
    finally:
        del sys.modules[spec.name]
    return module


def test_every_package_is_installed(dev_env):
    """A package added under packages/ without an entry here would be missing from the venv."""
    packages = sorted(
        p.name for p in (ROOT / "packages").iterdir() if (p / "pyproject.toml").exists()
    )
    assert sorted(dev_env.PACKAGE_EXTRAS) == packages


def test_everything_is_editable_in_one_pip_call(dev_env, tmp_path):
    argv = dev_env.main_install(Path("py"), tmp_path / "lock.txt")
    assert argv[:4] == ["py", "-m", "pip", "install"]
    editables = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
    assert editables[0] == ".[dev,plot]"
    for name, extras in dev_env.PACKAGE_EXTRAS.items():
        assert f"packages/{name}" + (f"[{extras}]" if extras else "") in editables
    assert ["-r", str(tmp_path / "lock.txt")] == argv[argv.index("-r") : argv.index("-r") + 2]


def test_the_lock_file_is_used_without_its_torch_line(dev_env):
    text = "numpy==2.5.2\ntorch==2.13.0\nray==2.57.2\n# torch==9 in a comment stays\n"
    assert (
        dev_env.lock_without_torch(text)
        == "numpy==2.5.2\nray==2.57.2\n# torch==9 in a comment stays\n"
    )


@pytest.mark.parametrize(
    "variant, version, index",
    [
        ("cpu", "2.13.0", "https://download.pytorch.org/whl/cpu"),
        ("cu132", "2.15.0", "https://download.pytorch.org/whl/cu132"),
    ],
)
def test_the_torch_build(dev_env, variant, version, index):
    """CPU is what the lock file and CI use; cu132 is the build verified on the GPU PC."""
    argv = dev_env.torch_install(Path("py"), variant, None)
    assert f"torch=={version}" in argv and argv[argv.index("--index-url") + 1] == index
    assert "torch==2.14.1" in dev_env.torch_install(Path("py"), variant, "2.14.1")


def test_pip_never_writes_its_cache_and_git_checks_out_lf(dev_env):
    """pip hung writing its HTTP cache on Windows; the env var reaches build-isolation pips too.
    A git+ install (the lejepa extra) must check out LF, as cda_jepa's byte check expects."""
    env = dev_env.install_env({"PATH": "x", "GIT_DIR": "y"})
    assert env["PIP_NO_CACHE_DIR"] == "1"
    assert (env["GIT_CONFIG_COUNT"], env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == (
        "1",
        "core.autocrlf",
        "false",
    )
    assert "GIT_DIR" not in env and env["PATH"] == "x"
