"""Tests for docs pointers.

Moved from `test_s4_docs_and_tooling.py` by issue #361; the class docstrings keep the
original issue numbers.
"""

import re
from pathlib import Path

from gym_continuousDoubleAuction_jax.envs.layout_version import check_layout_stamp, layout_stamp


def _section_title(doc, number):
    for line in Path(doc).read_text(encoding="utf-8").splitlines():
        match = re.match(rf"^## {number}\. (.+)$", line)
        if match:
            return match.group(1)
    return None


class TestTheLayoutMismatchPointer:
    """#273: the refusal pointed at docs/05 section 1 ("Shape at a glance"); the text about
    checkpoints and layout stamps is section 10."""

    @staticmethod
    def _message():
        stamp = layout_stamp()
        stamp["observation_version"] = 1
        try:
            check_layout_stamp({"layout": stamp}, "ckpt")
        except ValueError as error:
            return str(error)
        raise AssertionError("a v1 stamp was accepted")

    def test_that_section_is_the_compatibility_one(self):
        number = re.search(r"docs/05 section (\d+)", self._message()).group(1)
        assert _section_title("docs/05_observation_space.md", number) == "Compatibility"
