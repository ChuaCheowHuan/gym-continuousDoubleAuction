"""Where the config loader looks for `config/`: the checkout, the packaged copy, or the override."""

import json

import pytest

from gym_continuousDoubleAuction_jax import config_loader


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
