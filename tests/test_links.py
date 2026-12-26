"""The documentation's links and anchors, as a test (issue #268).

CLAUDE.md rule 7 says `tools/check_links.py` must report 0 broken links, and nothing
ran it: a broken link or a renamed heading was caught by whoever remembered. It runs
here, in the job that already runs the suite - the same arrangement as
`test_lint.py`.
"""

import pathlib
import subprocess
import sys

import pytest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
CHECKER = REPO_ROOT / "tools" / "check_links.py"

pytestmark = pytest.mark.skipif(
    not CHECKER.is_file(), reason="tools/check_links.py is not part of an installed package"
)


def _run(root):
    return subprocess.run([sys.executable, str(CHECKER), str(root)], capture_output=True, text=True)


def test_the_repository_has_no_broken_links():
    out = _run(REPO_ROOT)
    assert out.returncode == 0, f"broken links:\n{out.stdout}"
    assert "TOTAL 0" in out.stderr


class TestTheCheckerItself:
    """Both directions, on a throwaway tree, so a checker that reported nothing for
    every input could not pass the test above."""

    @staticmethod
    def _tree(tmp_path, readme, **extra):
        (tmp_path / "docs").mkdir()
        (tmp_path / "README.md").write_text(readme)
        (tmp_path / "docs" / "a.md").write_text("# Alpha\n\n## Beta section\n")
        for name, text in extra.items():
            (tmp_path / name.replace("__", "/")).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name.replace("__", "/")).write_text(text)
        return tmp_path

    def test_a_good_link_and_anchor_pass(self, tmp_path):
        root = self._tree(tmp_path, "[a](docs/a.md) [b](docs/a.md#beta-section)\n")
        assert _run(root).returncode == 0

    def test_a_missing_file_is_reported(self, tmp_path):
        out = _run(self._tree(tmp_path, "[x](docs/nope.md)\n"))
        assert out.returncode == 1 and "missing docs/nope.md" in out.stdout

    def test_a_missing_anchor_is_reported(self, tmp_path):
        out = _run(self._tree(tmp_path, "[x](docs/a.md#gone)\n"))
        assert out.returncode == 1 and "anchor docs/a.md#gone" in out.stdout

    def test_claude_md_is_checked(self, tmp_path):
        root = self._tree(tmp_path, "ok\n", **{"CLAUDE.md": "[x](docs/nope.md)\n"})
        out = _run(root)
        assert out.returncode == 1 and "CLAUDE.md" in out.stdout

    def test_agents_md_is_checked(self, tmp_path):
        root = self._tree(tmp_path, "ok\n", **{"AGENTS.md": "[x](docs/nope.md)\n"})
        out = _run(root)
        assert out.returncode == 1 and "AGENTS.md" in out.stdout

    def test_contributing_md_is_checked(self, tmp_path):
        root = self._tree(tmp_path, "ok\n", **{"docs__CONTRIBUTING.md": "[x](nope.md)\n"})
        assert "docs/CONTRIBUTING.md" in _run(root).stdout

    def test_a_skill_file_is_checked(self, tmp_path):
        root = self._tree(
            tmp_path, "ok\n", **{".agents__skills__demo__SKILL.md": "[x](../../../docs/nope.md)\n"}
        )
        out = _run(root)
        assert out.returncode == 1 and "SKILL.md" in out.stdout

    def test_a_tree_without_the_optional_files_is_fine(self, tmp_path):
        assert _run(self._tree(tmp_path, "ok\n")).returncode == 0


class TestAHistoryLinkIntoWhatTheDeletionRemoved:
    """The RLlib package and its documents were deleted from `deprecated/` (issue #553); their last
    versions are at the tag `rllib-final`. History files are not edited (AGENTS.md rule 2), so from
    them a link into `deprecated/`, or an anchor into a document that was rewritten for JAX, is not
    a finding; anywhere else it still is."""

    @staticmethod
    def _tree(tmp_path, source, text):
        (tmp_path / "docs").mkdir()
        (tmp_path / "README.md").write_text("ok\n")
        (tmp_path / "docs" / "11_logging_and_observability.md").write_text("# New\n")
        (tmp_path / "docs" / "b_other.md").write_text("# Other\n")
        (tmp_path / "docs" / source).write_text(text)
        return tmp_path

    def test_from_a_history_file_an_old_anchor_of_a_rewritten_doc_passes(self, tmp_path):
        root = self._tree(
            tmp_path, "17_changelog.md", "[x](11_logging_and_observability.md#5-old)\n"
        )
        assert _run(root).returncode == 0

    def test_from_a_history_file_a_link_into_deprecated_passes(self, tmp_path):
        root = self._tree(tmp_path, "17_changelog.md", "[x](../deprecated/docs/19_docker.md)\n")
        assert _run(root).returncode == 0

    def test_from_a_history_file_a_link_into_docs_history_passes(self, tmp_path):
        """docs/history/ was removed on 2026-12-26; the changelog's links into it stay as written."""
        text = "[x](history/visualization-snapshots/2026-12-17/nav_visualization.png)\n"
        assert _run(self._tree(tmp_path, "17_changelog.md", text)).returncode == 0

    def test_from_a_current_doc_a_link_into_docs_history_is_reported(self, tmp_path):
        out = _run(self._tree(tmp_path, "c.md", "[x](history/rllib/MOVED.md)\n"))
        assert out.returncode == 1 and "missing history/rllib/MOVED.md" in out.stdout

    def test_from_a_current_doc_both_are_reported(self, tmp_path):
        text = "[x](11_logging_and_observability.md#5-old) [y](../deprecated/docs/19_docker.md)\n"
        out = _run(self._tree(tmp_path, "c.md", text))
        assert out.returncode == 1
        assert "anchor 11_logging_and_observability.md#5-old" in out.stdout
        assert "missing ../deprecated/docs/19_docker.md" in out.stdout

    def test_from_a_history_file_an_anchor_into_a_doc_never_rewritten_is_reported(self, tmp_path):
        root = self._tree(tmp_path, "17_changelog.md", "[x](b_other.md#never-was)\n")
        assert _run(root).returncode == 1
