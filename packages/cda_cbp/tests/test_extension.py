"""The package as gym-CDA sees it: discovered, defaulted, validated, composed."""

import re
import tomllib
from importlib import metadata
from pathlib import Path

import pytest
from conftest import TEST_CFG, cbp

from gym_continuousDoubleAuction.train import extensions
from gym_continuousDoubleAuction.train.config import TrainConfig

import cda_cbp
from cda_cbp import _gym_cda
from cda_cbp.cbp import CBPConfig
from cda_cbp.config import DEFAULTS, NAME, to_cbp_config
from cda_cbp.learner import LEGACY_CONFIG_KEY, _as_config


def test_gym_cda_discovers_the_installed_package():
    assert extensions.discover()[NAME] is cda_cbp.EXTENSION


def test_the_version_comes_from_the_installed_metadata():
    """`pyproject.toml` is the one source, so a stale editable install fails here.

    gym-CDA writes `EXTENSION.version` beside every checkpoint that enables
    `cbp`; a hardcoded second copy could drift from the release it names.
    """
    pyproject = tomllib.loads(
        (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
    )
    assert cda_cbp.__version__ == pyproject["project"]["version"]


#: Keys whose `CBPConfig` value is the legacy one on purpose: a checkpoint is
#: rebuilt from its own recorded settings, and one written before the key
#: existed must keep behaving as it did. A new run gets the block's default.
LEGACY_WHEN_MISSING = {"optimizer": "torch_adam", "count_rule": "nature"}


def test_the_defaults_are_the_algorithms_defaults():
    """The block's defaults must not drift from `CBPConfig`'s, or "default" would mean two things."""
    settings = {**DEFAULTS, **LEGACY_WHEN_MISSING}
    assert to_cbp_config(settings) == CBPConfig(enabled=True)


def test_enabled_with_no_settings_fills_every_default():
    cfg = TrainConfig(**TEST_CFG, **cbp())
    assert extensions.resolve(cfg.extensions_enabled, cfg.extension_settings)[NAME] == DEFAULTS


def test_an_unknown_setting_is_refused():
    with pytest.raises(ValueError, match="unknown keys"):
        TrainConfig(**TEST_CFG, **cbp(enabled=True))


def test_a_bad_value_is_refused_when_the_config_is_built():
    """gym-CDA calls `validate` while building the TrainConfig; the values are in test_cbp.py."""
    with pytest.raises(ValueError, match="Unknown utility"):
        TrainConfig(**TEST_CFG, **cbp(utility="nope"))


class TestSettingsAreReadOffTheLearnerConfig:
    def test_the_extensions_settings_win(self):
        lcd = {
            "extensions": {
                "extensions_enabled": [NAME],
                "extension_settings": {NAME: dict(DEFAULTS, replacement_rate=0.5)},
            },
            LEGACY_CONFIG_KEY: {"cbp_enabled": True, "cbp_replacement_rate": 0.25},
        }
        config = _as_config(lcd)
        assert config.replaces and config.replacement_rate == 0.5

    def test_a_legacy_checkpoints_group_is_read(self):
        """A run written while CBP was part of gym-CDA must resume with CBP on."""
        lcd = {LEGACY_CONFIG_KEY: {"cbp_enabled": True, "cbp_replacement_rate": 0.25}}
        config = _as_config(lcd)
        assert config.replaces and config.replacement_rate == 0.25

    def test_metrics_only_measures_without_replacing(self):
        lcd = {
            "extensions": {
                "extensions_enabled": [NAME],
                "extension_settings": {NAME: dict(DEFAULTS, metrics_only=True)},
            }
        }
        config = _as_config(lcd)
        assert config.active and not config.replaces

    def test_nothing_configured_is_off(self):
        assert not _as_config(None).active


class TestGymCdaIsNotFetchedByName:
    """gym-CDA #400: nobody holds gym-CDA's name on PyPI, so a plain requirement would let pip
    install whatever is uploaded under it. The `gymcda` extra points at the repository, and an
    import-time check keeps the version range the plain requirement gave."""

    def test_no_requirement_names_gym_cda_for_pypi(self):
        project = tomllib.loads(
            (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
        )["project"]
        named = re.compile(r"gym[-_.]?continuousdoubleauction\s*(?:[<>=!~;\[]|$)", re.I)
        everything = project["dependencies"] + sum(project["optional-dependencies"].values(), [])
        assert [r for r in everything if named.match(r)] == []
        (extra,) = project["optional-dependencies"]["gymcda"]
        assert re.fullmatch(
            r"gym_continuousDoubleAuction @ git\+https://github\.com/ChuaCheowHuan/"
            r"gym-continuousDoubleAuction@[0-9a-f]{40}",
            extra,
        )

    def test_the_installed_gym_cda_passes(self):
        assert _gym_cda.check() == metadata.version("gym_continuousDoubleAuction")

    @pytest.mark.parametrize("installed", ["MIN", "2.99.0", "2.99.0.dev1+g1234"])
    def test_a_version_in_range_passes(self, installed):
        installed = installed.replace("MIN", "{}.{}.0".format(*_gym_cda.MINIMUM))
        assert _gym_cda.check(installed) == installed

    @pytest.mark.parametrize("installed", ["BELOW_MIN", "3.0.0", "garbage"])
    def test_a_version_out_of_range_is_refused(self, installed):
        major, minor = _gym_cda.MINIMUM
        installed = installed.replace("BELOW_MIN", f"{major}.{minor - 1}.9")
        with pytest.raises(ImportError, match="needs gym-CDA"):
            _gym_cda.check(installed)

    def test_a_missing_gym_cda_says_how_to_install_it(self, monkeypatch):
        def missing(name):
            raise metadata.PackageNotFoundError(name)

        monkeypatch.setattr(_gym_cda, "version", missing)
        with pytest.raises(ImportError, match=r"\[gymcda\]"):
            _gym_cda.check()
