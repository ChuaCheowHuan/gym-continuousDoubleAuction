"""Tests for train module split.

Moved from `test_refactors.py` by issue #361; the class docstrings keep the
original issue numbers.
"""

import inspect
import os
import sys

import pytest


_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


_MOVED = {
    "config": "generate_run_id _default TrainConfig ENV_NAME TRAIN_CONFIG_FILE PROGRESS_FILE "
    "_BROADCAST_TIMEOUT_S VF_EXPLAINED_VAR_KEY",
    "build": "register_env make_spaces _next_obs_connector OPTIMIZER_CONFIG_KEY "
    "_learner_class _learner_config_dict build_config build_algo log_module_sizes",
    "checkpoint": "CHECKPOINT_PREFIX CHECKPOINT_TMP_SUFFIX LEAGUE_STATE_FILE _is_checkpoint "
    "list_checkpoints save_checkpoint _prune_checkpoints warn_about_foreign_checkpoints "
    "algo_callback _write_league_state _read_league_state _reconcile_league_state "
    "STRUCTURAL_CONFIG_KEYS UNRESTORABLE_CONFIG_KEYS "
    "PRE_FEATURE_BEHAVIOUR _config_fingerprint _check_restored_config restore_candidates "
    "_fix_checkpoint_optimizer_betas",
    "progress": "NavConservationError nav_violations _check_nav_conservation _apply_iteration "
    "_broadcast_iteration _json_safe _append_progress vf_explained_var _log_iteration",
    "cli": "_parse_args configure_run_logging ray_logging_config main",
}


class TestTrainModuleIsSplit:
    """#254: `train/train.py` was 2,224 lines holding config, build, checkpointing, progress and CLI."""

    @pytest.mark.parametrize("module", sorted(_MOVED))
    def test_every_name_is_still_importable_from_train_train(self, module):
        import importlib

        train_mod = importlib.import_module("gym_continuousDoubleAuction.train.train")
        owner = importlib.import_module(f"gym_continuousDoubleAuction.train.{module}")
        for name in _MOVED[module].split():
            assert getattr(train_mod, name) is getattr(owner, name), name

    @pytest.mark.parametrize("module", sorted(set(_MOVED) - {"cli"}))
    def test_a_moved_definition_lives_in_its_new_module(self, module):
        import importlib

        owner = importlib.import_module(f"gym_continuousDoubleAuction.train.{module}")
        for name in _MOVED[module].split():
            obj = getattr(owner, name)
            if inspect.isfunction(obj) or inspect.isclass(obj):
                assert obj.__module__ == owner.__name__, name

    def test_the_command_line_names_resolve_lazily_to_cli(self):
        from gym_continuousDoubleAuction.train import cli
        from gym_continuousDoubleAuction.train import train as train_mod

        assert train_mod.main is cli.main and train_mod._parse_args is cli._parse_args
        with pytest.raises(AttributeError, match="no attribute 'nope'"):
            _ = train_mod.nope

    def test_any_module_can_be_imported_first(self):
        """No import cycle: each module imports on its own, in one fresh interpreter.

        One subprocess, not one per module: the heavy third-party imports (Ray,
        torch) load once, and the package's own modules are dropped from
        `sys.modules` before each import, which is what a cycle depends on.
        """
        import subprocess

        script = (
            "import importlib, sys\n"
            "for first in ('cli', 'checkpoint', 'progress'):\n"
            "    for name in [m for m in sys.modules if m.startswith('gym_continuousDoubleAuction')]:\n"
            "        del sys.modules[name]\n"
            "    importlib.import_module('gym_continuousDoubleAuction.train.' + first)\n"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            capture_output=True,
            text=True,
            timeout=240,
            cwd=_REPO,
        )
        assert result.returncode == 0, result.stderr[-600:]

    def test_the_documented_command_still_runs(self, capsys):
        """`python -m ...train.train --help`: the entry point parses and lists its flags."""
        from gym_continuousDoubleAuction.train import train as train_mod

        with pytest.raises(SystemExit) as exit_:
            train_mod.main(["--help"])
        assert exit_.value.code == 0 and "--iters" in capsys.readouterr().out

    def test_log_lines_keep_the_logger_name_they_always_had(self):
        from gym_continuousDoubleAuction.train import build, checkpoint, cli, progress

        for module in (build, checkpoint, cli, progress):
            assert module.logger.name == "gym_continuousDoubleAuction.train.train"
