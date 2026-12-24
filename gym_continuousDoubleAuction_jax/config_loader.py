"""Single point of entry for every configured value gym-CDA reads (AGENTS.md rule 1).

The files in the root `config/` are the only place those values exist; this module is how the
package reads them:

    from gym_continuousDoubleAuction_jax.config_loader import constants

    layout = constants("observation_layout")

This package owns its loader. It was a re-export of the deprecated RLlib package's
(`deprecated/gym_continuousDoubleAuction/config_loader.py`), which made that package a run-time
dependency of this one; the copy keeps that module's rules and API so the reference and this
package read the same files the same way (`test/test_runtime_independence.py` checks both find
the same directory and return the same values). The reference keeps its own copy until it is
removed: it cannot import this one, because importing this package turns on JAX's 64-bit mode.

Rules:

* **A missing key raises.** There is no `.get(key, some_default)`: a default written in Python is
  the hardcoded value this module exists to remove. The error names the file, the group and the
  keys that are present.
* **`_`-prefixed keys are documentation.** `_source`, `_note`, `_description` are stripped
  recursively before anything sees the data.
* **Files are read once.** Results are cached per (directory, filename). Call `reload()` after
  pointing `CDA_CONFIG_DIR` somewhere else.

Derived quantities are not stored in the JSON; the files hold inputs and the code derives the rest.
"""

from __future__ import annotations

import copy
import json
import os
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, Mapping

#: Overrides where `config/` is looked for. Set this to run against an
#: alternative config tree without touching the checked-in one.
CONFIG_DIR_ENV_VAR = "CDA_CONFIG_DIR"

_PACKAGE_DIR = Path(__file__).resolve().parent

#: The file that says a `config/` directory is this project's.
CONFIG_MARKER_FILE = "train_config.json"


def _candidates() -> tuple:
    """Where `config/` may be, in order: beside the package (the repository root, from a
    checkout), then inside it (the copy `setup.py` stages into a wheel)."""
    return (
        _PACKAGE_DIR.parent / "config",
        _PACKAGE_DIR / "config",
    )


def config_dir() -> Path:
    """Locate the `config/` directory.

    Order: `$CDA_CONFIG_DIR`, then `<repo>/config` (this package sits at the repository root),
    then the copy packaged inside it, which is where an installed wheel has its files.
    """
    override = os.environ.get(CONFIG_DIR_ENV_VAR)
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_dir():
            raise FileNotFoundError(f"{CONFIG_DIR_ENV_VAR}={override!r} is not a directory.")
        return path

    # A directory counts only if it holds our files. For an installed wheel
    # `_PACKAGE_DIR.parent` is `site-packages`, and any other distribution that
    # installs a top-level `config/` would otherwise be taken for ours and read,
    # or fail on, the wrong files without ever reaching the packaged copy
    # (issue #241).
    for candidate in _candidates():
        if (candidate / CONFIG_MARKER_FILE).is_file():
            return candidate

    raise FileNotFoundError(
        f"Could not locate the config/ directory (one holding {CONFIG_MARKER_FILE}). Looked in "
        f"{', '.join(str(c) for c in _candidates())}. "
        f"Set {CONFIG_DIR_ENV_VAR} to point at it."
    )


def _strip_doc_keys(node: Any) -> Any:
    """Drop `_`-prefixed documentation keys at every level."""
    if isinstance(node, dict):
        return {key: _strip_doc_keys(sub) for key, sub in node.items() if not key.startswith("_")}
    return node


@lru_cache(maxsize=None)
def _load_from(directory: str, filename: str) -> Dict[str, Any]:
    path = Path(directory) / filename
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing config file {path}. Every configured value is read from "
            f"{directory}; the file cannot be omitted."
        )
    with open(path) as fh:
        try:
            raw = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    return _strip_doc_keys(raw)


def load(filename: str) -> Dict[str, Any]:
    """Whole config file as a dict, documentation keys removed.

    A deep copy of the cached parse, so no caller can change what the next one
    reads: handing out the cache itself would let one caller's change to a list
    or dict reach every later read until `reload()`.
    """
    return copy.deepcopy(_load_from(str(config_dir()), filename))


def group(filename: str, group_name: str) -> Dict[str, Any]:
    """One top-level group of a config file.

    Raises if the group is absent rather than returning an empty dict - an
    empty group would silently produce missing-key errors further away from
    the actual cause.
    """
    data = load(filename)
    if group_name not in data:
        raise KeyError(f"{filename}: no group {group_name!r}. Groups present: {sorted(data)}.")
    section = data[group_name]
    if not isinstance(section, dict):
        raise TypeError(
            f"{filename}: {group_name!r} is {type(section).__name__}, "
            f"expected a group of key/value pairs."
        )
    return section


def value(filename: str, group_name: str, key: str) -> Any:
    """One value from one group. Raises, with context, if it is missing."""
    section = group(filename, group_name)
    if key not in section:
        raise KeyError(
            f"{filename}: {group_name!r} has no key {key!r}. Keys present: {sorted(section)}."
        )
    return section[key]


def flatten(raw: Dict[str, Any], label: str = "config") -> Dict[str, Any]:
    """Flatten a grouped config mapping one level into a single dict.

    The config files are grouped for readability while several consumers
    (the run config, the env config dict) are flat. Top-level scalars are kept
    as-is, so a file may mix grouped and ungrouped keys. Documentation keys are
    stripped at both levels.

    Raises if two groups define the same key - with the groups collapsed, a
    duplicate silently resolves to whichever group is later in the file.
    """
    result: Dict[str, Any] = {}
    origin: Dict[str, str] = {}
    for key, node in _strip_doc_keys(raw).items():
        items = node.items() if isinstance(node, dict) else [(key, node)]
        for sub_key, sub_value in items:
            if sub_key in result:
                raise ValueError(
                    f"{label}: key {sub_key!r} appears in both "
                    f"{origin[sub_key]!r} and {key!r}; flattened groups must "
                    f"not overlap."
                )
            result[sub_key] = sub_value
            origin[sub_key] = key
    return result


@lru_cache(maxsize=None)
def _flat_from(directory: str, filename: str) -> Mapping[str, Any]:
    return MappingProxyType(flatten(_load_from(directory, filename), filename))


def flat(filename: str) -> Dict[str, Any]:
    """A config file's groups flattened one level into a single dict.

    A deep copy of the cached flattening, for the same reason as `load`.
    """
    return copy.deepcopy(dict(_flat_from(str(config_dir()), filename)))


def flat_view(filename: str) -> Mapping[str, Any]:
    """The cached flattening itself, read-only at the top level and NOT copied.

    For a caller that wants one value out of a file many times in a row.
    A caller that reads many fields would otherwise re-flatten and deep-copy the whole
    file for each (issue #247). The mapping cannot
    be assigned into, but the values in it are the cache's: `copy.deepcopy` the
    one you take if it is a list or dict.
    """
    return _flat_from(str(config_dir()), filename)


def reload() -> None:
    """Forget every cached file. Call after changing `$CDA_CONFIG_DIR`."""
    _load_from.cache_clear()
    _flat_from.cache_clear()


# --- Convenience accessors for the most-read groups -------------------------
#
# These exist so the rest of the package names a group once, here, instead of
# repeating a filename string at every call site.


def env_default(key: str) -> Any:
    """A fallback used when the env is constructed without that config key.

    These are the *standalone* env defaults and deliberately differ from the
    training defaults in `train_config.json` (a bare env is small and renders;
    a training env is not). See `config/env_defaults.json`.
    """
    return value("env_defaults.json", "environment", key)


def env_defaults() -> Dict[str, Any]:
    """All standalone env fallbacks in one dict."""
    return group("env_defaults.json", "environment")


def constant(group_name: str, key: str) -> Any:
    """A structural constant from `config/tunable_constants.json`."""
    return value("tunable_constants.json", group_name, key)


def constants(group_name: str) -> Dict[str, Any]:
    """A whole group of structural constants."""
    return group("tunable_constants.json", group_name)


def cli_default(command: str, key: str) -> Any:
    """A command-line flag default from `config/cli_defaults.json`."""
    return value("cli_defaults.json", command, key)


def check_money_config() -> None:
    """Refuse a starting cash or a fee rate the money scale cannot hold (see envs/account/money.py)."""
    from .envs.account import money

    money.check_config(
        init_cash=env_default("init_cash"),
        maker_fee_bps=env_default("maker_fee_bps"),
        taker_fee_bps=env_default("taker_fee_bps"),
    )
