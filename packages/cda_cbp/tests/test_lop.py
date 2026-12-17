"""The loss-of-plasticity code this package imports, shipped unchanged.

`lop` is the authors' repository (ChuaCheowHuan/loss-of-plasticity, a fork of
shibhansh/loss-of-plasticity), a git submodule at `third_party/` that the
wheel installs as the top-level package `lop`. Its own `setup.py` packages
nothing (there is no `lop/__init__.py`), so a pip dependency on it would
install no code; see docs/development.md.
"""

import hashlib
import importlib
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SUBMODULE = ROOT / "third_party" / "loss-of-plasticity"

#: The modules this package and its tests import from lop. Importing each is part of the
#: byte check below, so a module that stops importing fails there.
USED = ("lop.utils.AdamGnT", "lop.algos.gnt", "lop.algos.cbp_linear")


@pytest.mark.parametrize("module", USED)
def test_the_installed_file_is_the_submodules_unchanged(module):
    """No local copy and no local edit: the bytes are the pinned commit's."""
    if not (SUBMODULE / ".git").exists():
        pytest.skip("no submodule checkout (an installed wheel)")
    installed = pathlib.Path(importlib.import_module(module).__file__)
    relative = pathlib.Path(*module.split(".")).with_suffix(".py")
    committed = subprocess.run(
        ["git", "-C", str(SUBMODULE), "show", f"HEAD:{relative.as_posix()}"],
        check=True,
        capture_output=True,
    ).stdout
    assert hashlib.sha256(installed.read_bytes()).digest() == hashlib.sha256(committed).digest()


def test_the_experiment_code_is_not_installed():
    """`lop.envs` needs gym 0.23 and mujoco; nothing here uses it."""
    with pytest.raises(ImportError):
        importlib.import_module("lop.envs")


def test_no_class_here_extends_a_lop_class():
    """lop's code is called, never copied in: a subclass that overrides a lop method
    (as `CBPAdamGnT` did with `AdamGnT.step`) carries the authors' code here."""
    import inspect
    import pkgutil

    import cda_cbp

    lop_classes = [
        cls
        for name in USED
        for _, cls in inspect.getmembers(importlib.import_module(name), inspect.isclass)
        if cls.__module__ == name
    ]
    assert lop_classes
    found = []
    for info in pkgutil.iter_modules(cda_cbp.__path__, "cda_cbp."):
        module = importlib.import_module(info.name)
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == info.name and issubclass(cls, tuple(lop_classes)):
                found.append(f"{info.name}.{cls.__name__}")
    assert found == []
