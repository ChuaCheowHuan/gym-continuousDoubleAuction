"""The agent files both coding apps read stay one set: `AGENTS.md` holds the rules, `CLAUDE.md`
only imports it, and `.claude/skills` is a copy of `.agents/skills` (`tools/sync_skills.py`)."""

import pathlib
import subprocess
import sys

import pytest

import gym_continuousDoubleAuction

REPO_ROOT = pathlib.Path(gym_continuousDoubleAuction.__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "tools" / "sync_skills.py"

pytestmark = pytest.mark.skipif(
    not SCRIPT.is_file(), reason="tools/sync_skills.py is not part of an installed package"
)


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True
    )


def _skill(root, app, name, text):
    folder = root / app / "skills" / name
    (folder / "scripts").mkdir(parents=True)
    (folder / "SKILL.md").write_text(text)
    (folder / "scripts" / "run.py").write_text("x = 1\n")
    return folder


def test_claude_md_only_imports_agents_md():
    assert (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").split() == ["@AGENTS.md"]


def test_the_repositorys_copies_are_in_step():
    out = _run("--check")
    assert out.returncode == 0, out.stdout + out.stderr


def test_an_edited_skill_is_reported_then_copied_whole(tmp_path):
    source = _skill(tmp_path, ".agents", "demo", "new\n")
    copy = _skill(tmp_path, ".claude", "demo", "old\n")
    (copy / "scripts" / "removed.py").write_text("gone from the source\n")
    (source / "scripts" / "__pycache__").mkdir()
    (source / "scripts" / "__pycache__" / "run.pyc").write_bytes(b"bytecode")

    assert _run("--check", tmp_path).returncode == 1
    assert (copy / "SKILL.md").read_text() == "old\n", "--check must change nothing"
    assert _run(tmp_path).returncode == 0
    assert (copy / "SKILL.md").read_text() == "new\n"
    assert sorted(p.name for p in copy.rglob("*") if p.is_file()) == ["SKILL.md", "run.py"]
    assert _run("--check", tmp_path).returncode == 0


def test_a_skill_only_claude_has_is_reported_and_kept(tmp_path):
    _skill(tmp_path, ".agents", "demo", "a\n")
    stray = _skill(tmp_path, ".claude", "stray", "b\n")
    out = _run(tmp_path)
    assert out.returncode == 1 and "stray" in out.stdout
    assert (stray / "SKILL.md").is_file()
