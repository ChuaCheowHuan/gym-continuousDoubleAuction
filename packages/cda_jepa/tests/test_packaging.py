"""What this package installs, and how gym-CDA finds it.

Three claims:

  1. **The default wheel holds no fork code.** I-JEPA stays a submodule and is not
     installed (#24). `lejepa` is optional, and when installed from its pinned fork every
     installed file must equal its submodule file byte for byte.
  2. **LeJEPA is opt-in.** It is not in the default wheel; `cda-jepa[lejepa]`
     installs the pinned fork and the scipy it imports (#19).
  3. **gym-CDA finds the encoder through entry points.** It imports nothing from this
     package by name: the `gym_cda.extensions` and `gym_cda.encoders` entries are the
     whole contract.
"""

import importlib
import importlib.util
import os
import re
import subprocess
import sys
import tomllib
from importlib import metadata
from importlib.metadata import entry_points
from pathlib import Path

import pytest

import cda_jepa
from cda_jepa import _gym_cda

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Installed package -> the submodule directory it is built from.
FORKS = {
    "lejepa": os.path.join(ROOT, "third_party", "lejepa", "lejepa"),
}


def _installed_files(package):
    # A namespace package's `__path__` can also hold an editable install's finder hook,
    # which is not a directory (#8); only real directories hold installed files.
    (path,) = [p for p in importlib.import_module(package).__path__ if os.path.isdir(p)]
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if name.endswith(".py"):
                full = os.path.join(dirpath, name)
                yield os.path.relpath(full, path), full


@pytest.mark.parametrize("package", sorted(FORKS))
def test_every_installed_fork_file_equals_the_submodule(package):
    source = FORKS[package]
    if not os.path.isdir(source) or not os.listdir(source):
        pytest.skip("submodules not checked out (git submodule update --init)")
    if package == "lejepa":
        # The LeJEPA code still ships, but its only dependency (scipy) is an
        # optional extra now (#19); importing it without that extra skips here.
        pytest.importorskip("lejepa", reason="install the lejepa extra")

    installed = dict(_installed_files(package))
    assert installed, f"nothing installed for {package}"
    for relpath, full in installed.items():
        with open(full, "rb") as got, open(os.path.join(source, relpath), "rb") as want:
            assert got.read() == want.read(), f"{package}/{relpath} differs from the submodule"


def test_the_default_wheel_ships_no_ijepa_code():
    """#24: I-JEPA's CC BY-NC `src` was installed as a top-level package nothing imports."""
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
        setuptools = tomllib.load(handle)["tool"]["setuptools"]
    packages = setuptools["packages"]
    assert all(p == "cda_jepa" or p.startswith("cda_jepa.") for p in packages), packages
    assert "package-dir" not in setuptools
    assert importlib.util.find_spec("src") is None


def test_the_encoder_imports_from_a_directory_that_shadows_src(tmp_path):
    """A user's own top-level `src/` must not break `import cda_jepa.encoder` (#5).

    I-JEPA was installed as a namespace package named `src`, and a regular
    package anywhere earlier on `sys.path` won. The encoder used to import
    `src.masks.utils` at module level, so a normal `src/` layout made it fail
    far from the cause. The gather is written here now, so the import must work
    with a shadowing `src/__init__.py` present.
    """
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [ROOT, env["PYTHONPATH"]] if env.get("PYTHONPATH") else [ROOT]
    )
    output = tmp_path / "result.txt"
    with open(output, "w") as handle:
        completed = subprocess.run(
            [sys.executable, "-c", "import cda_jepa.encoder"],
            cwd=tmp_path,
            env=env,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )

    assert completed.returncode == 0, output.read_text()


def test_lejepa_and_scipy_are_optional():
    """The fork is unused, so a default install must not pull either in (#19)."""
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
        document = tomllib.load(handle)

    project = document["project"]
    assert "scipy" not in project["dependencies"]
    assert "lejepa" not in document["tool"]["setuptools"]["packages"]
    extra = project["optional-dependencies"]["lejepa"]
    assert "scipy" in extra
    assert any(d.startswith("lejepa @ git+https://github.com/ChuaCheowHuan/lejepa@") for d in extra)


def _submodule_commit(path):
    """The commit `path` is pinned to in this checkout, or None outside a git checkout."""
    try:
        out = subprocess.run(
            ["git", "ls-tree", "HEAD", path],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return None
    return out[2] if len(out) >= 3 and out[1] == "commit" else None


def test_the_lejepa_extra_installs_the_submodules_commit():
    """Moving the submodule pin without the extra would install the old fork (#36)."""
    commit = _submodule_commit("third_party/lejepa")
    if commit is None:
        pytest.skip("not a git checkout: no submodule pin to compare")
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as handle:
        extra = tomllib.load(handle)["project"]["optional-dependencies"]["lejepa"]
    (url,) = [d for d in extra if d.startswith("lejepa @ ")]
    assert url.split("@")[-1].strip() == commit, (url, commit)


def test_the_extension_entry_point_is_this_packages():
    (entry,) = [ep for ep in entry_points(group="gym_cda.extensions") if ep.name == "jepa"]
    extension = entry.load()

    assert extension is cda_jepa.EXTENSION
    assert extension.name == "jepa"
    assert extension.version == cda_jepa.__version__


def test_the_encoder_entry_point_names_the_encoder_module():
    (entry,) = [ep for ep in entry_points(group="gym_cda.encoders") if ep.name == "jepa"]

    assert entry.value == "cda_jepa.encoder"


def test_the_encoder_belongs_to_the_extension():
    from gym_continuousDoubleAuction.train.model.encoders import encoder_extension

    assert encoder_extension("jepa") == "jepa"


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

    def test_the_floor_is_the_version_the_gymcda_extra_installs(self):
        """#23: 2.2, which still shipped gym-CDA's own `jepa`, is no longer supported; the
        floor is 2.7, the gym-CDA commit the `gymcda` extra pins."""
        assert _gym_cda.MINIMUM == (2, 7)
        with pytest.raises(ImportError, match="needs gym-CDA >=2.7,<3"):
            _gym_cda.check("2.2.0")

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
