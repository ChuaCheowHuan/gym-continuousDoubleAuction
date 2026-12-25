"""gym-CDA runs without the deprecated RLlib package: no module of it is imported at run time.

The package used to re-export the reference's `config_loader` and most of its `visualize/` charts,
so `deprecated/gym_continuousDoubleAuction` had to be installed beside it. Its own loader now reads
the same root `config/` (AGENTS.md rule 1): these tests check that every run-time module imports
none of the reference, and that the loader offers every function the reference's did (its public
names are in `golden/train_cases.json`). The test that the two loaders read the same values went with
the reference (issue #548): both read the one root `config/`.
"""

import json
import os
import subprocess
import sys

import pytest

from gym_continuousDoubleAuction_jax import config_loader

#: Every module of the package but the tests, imported in a fresh interpreter. `bench/` is a folder of
#: scripts with no `__init__`, and none of them imports the reference since its RLlib comparison
#: (`bench/env.py --gym`) was removed (issue #552).
_IMPORT_ALL = """
import importlib, json, pkgutil, sys
import gym_continuousDoubleAuction_jax as pkg
names = [m.name for m in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + ".")
         if ".test" not in m.name]
for name in names:
    importlib.import_module(name)
ref = sorted(m for m in sys.modules if m.split(".")[0] == "gym_continuousDoubleAuction")
print(json.dumps({"imported": len(names), "reference": ref}))
"""


def test_no_run_time_module_imports_the_deprecated_package():
    pytest.importorskip("matplotlib")
    pytest.importorskip("pyarrow")
    out = subprocess.run(
        [sys.executable, "-c", _IMPORT_ALL],
        capture_output=True,
        text=True,
        cwd=".",
        env={**os.environ, "MPLBACKEND": "Agg"},
    )
    assert out.returncode == 0, out.stderr[-1200:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["imported"] > 50, result
    assert result["reference"] == [], result["reference"]


def test_the_loader_is_this_packages_own():
    assert config_loader.load.__module__ == "gym_continuousDoubleAuction_jax.config_loader"


def test_the_loader_offers_every_function_the_references_did():
    from frozen import load

    public = set(load("train_cases.json")["loader_api"])
    assert public <= set(vars(config_loader)), public - set(vars(config_loader))
    for path in sorted(config_loader.config_dir().glob("*.json")):  # every file reads
        assert isinstance(config_loader.load(path.name), dict), path.name
    for name in ("train_config.json", "env_defaults.json"):  # the files read flat
        assert isinstance(config_loader.flat(name), dict), name


def _tree(root, with_marker=True):
    root.mkdir(parents=True)
    files = {"env_defaults.json": {"environment": {"x": 1, "_note": "doc"}}}
    if with_marker:
        files["train_config.json"] = {}
    for name, data in files.items():
        (root / name).write_text(json.dumps(data))
    return root


@pytest.fixture
def relocated(tmp_path, monkeypatch):
    """The loader as if the package sat at `tmp_path/site/gym_continuousDoubleAuction_jax`."""
    package = tmp_path / "site" / "gym_continuousDoubleAuction_jax"
    package.mkdir(parents=True)
    monkeypatch.delenv(config_loader.CONFIG_DIR_ENV_VAR, raising=False)
    monkeypatch.setattr(config_loader, "_PACKAGE_DIR", package)
    yield package
    config_loader.reload()


def test_the_repository_root_comes_first_then_the_packaged_copy(relocated):
    inside = _tree(relocated / "config")
    assert config_loader.config_dir() == inside  # a wheel: only the packaged copy
    beside = _tree(relocated.parent / "config")
    assert config_loader.config_dir() == beside  # a checkout: the root config/ wins


def test_a_config_folder_without_the_marker_is_not_taken_for_ours(relocated):
    _tree(relocated.parent / "config", with_marker=False)  # another distribution's config/
    inside = _tree(relocated / "config")
    assert config_loader.config_dir() == inside
    (inside / "train_config.json").unlink()
    with pytest.raises(FileNotFoundError, match="CDA_CONFIG_DIR"):
        config_loader.config_dir()


def test_the_override_wins_and_a_missing_key_raises(relocated, tmp_path, monkeypatch):
    other = _tree(tmp_path / "other")
    monkeypatch.setenv(config_loader.CONFIG_DIR_ENV_VAR, str(other))
    config_loader.reload()
    assert config_loader.config_dir() == other.resolve()
    assert config_loader.env_defaults() == {"x": 1}  # the `_note` documentation key is stripped
    with pytest.raises(KeyError, match="Keys present"):
        config_loader.env_default("y")
    monkeypatch.setenv(config_loader.CONFIG_DIR_ENV_VAR, str(tmp_path / "missing"))
    with pytest.raises(FileNotFoundError, match="not a directory"):
        config_loader.config_dir()
