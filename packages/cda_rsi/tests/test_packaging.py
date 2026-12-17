"""gym-CDA is never resolved by name from PyPI (#33, gym-CDA #400).

Nobody holds `gym_continuousDoubleAuction` on PyPI, so a plain requirement on it would let pip
install whatever someone uploads under that name into an environment without gym-CDA. The `gymcda`
extra points at the repository instead, pinned to a commit."""

import re
import tomllib
from pathlib import Path

PROJECT = tomllib.loads((Path(__file__).resolve().parent.parent / "pyproject.toml").read_text())[
    "project"
]


def test_no_requirement_names_gym_cda_for_pypi():
    named = re.compile(r"gym[-_.]?continuousdoubleauction\s*(?:[<>=!~;\[]|$)", re.I)
    everything = PROJECT["dependencies"] + sum(PROJECT["optional-dependencies"].values(), [])
    assert [r for r in everything if named.match(r)] == []


def test_the_gymcda_extra_is_the_repository_at_a_commit():
    (extra,) = PROJECT["optional-dependencies"]["gymcda"]
    assert re.fullmatch(
        r"gym_continuousDoubleAuction @ git\+https://github\.com/ChuaCheowHuan/"
        r"gym-continuousDoubleAuction@[0-9a-f]{40}",
        extra,
    )
