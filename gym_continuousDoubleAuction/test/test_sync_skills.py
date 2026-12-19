"""The agent files both coding apps read stay one set: `AGENTS.md` holds the rules, `CLAUDE.md`
only imports it, and `.claude/skills` is a copy of `.agents/skills` (`tools/sync_skills.py`)."""

import os
import pathlib
import shutil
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


def _age(path, seconds):
    """Set a file's modification time, so a test does not depend on the clock's resolution."""
    os.utime(path, (1_000_000_000 - seconds,) * 2)


def test_an_edited_skill_is_reported_then_copied(tmp_path):
    source = _skill(tmp_path, ".agents", "demo", "new\n")
    copy = _skill(tmp_path, ".claude", "demo", "old\n")
    _age(source / "SKILL.md", 0)
    _age(copy / "SKILL.md", 60)
    (source / "scripts" / "added.py").write_text("y = 2\n")
    (source / "scripts" / "__pycache__").mkdir()
    (source / "scripts" / "__pycache__" / "run.pyc").write_bytes(b"bytecode")

    assert _run("--check", tmp_path).returncode == 1
    assert (copy / "SKILL.md").read_text() == "old\n", "--check must change nothing"
    assert _run(tmp_path).returncode == 0
    assert (copy / "SKILL.md").read_text() == "new\n"
    names = sorted(p.name for p in copy.rglob("*") if p.is_file())
    assert names == ["SKILL.md", "added.py", "run.py"]
    assert _run("--check", tmp_path).returncode == 0


@pytest.mark.parametrize("case", ["a skill", "a file", "a newer edit"])
def test_work_only_in_the_copy_stops_the_sync_before_anything_is_copied(tmp_path, case):
    """Claude Code writes new skills to `.claude/skills` by default: syncing over one, or over
    an edit made there, would lose it."""
    edited = _skill(tmp_path, ".agents", "edited", "new\n")
    waiting = _skill(tmp_path, ".claude", "edited", "old\n")
    _age(edited / "SKILL.md", 0)
    _age(waiting / "SKILL.md", 60)
    source = _skill(tmp_path, ".agents", "kept", "source\n")
    copy = tmp_path / ".claude" / "skills" / "kept"
    if case == "a skill":
        shutil.rmtree(source)
        only_here = _skill(tmp_path, ".claude", "kept", "mine\n") / "SKILL.md"
    elif case == "a file":
        _skill(tmp_path, ".claude", "kept", "source\n")
        only_here = copy / "scripts" / "extra.py"
        only_here.write_text("mine\n")
    else:
        only_here = _skill(tmp_path, ".claude", "kept", "mine\n") / "SKILL.md"
        _age(source / "SKILL.md", 60)
        _age(only_here, 0)

    out = _run(tmp_path)
    assert out.returncode == 1 and "kept" in out.stdout
    assert only_here.read_text() == "mine\n"
    assert (waiting / "SKILL.md").read_text() == "old\n", "nothing may be copied after a stop"
    assert _run("--check", tmp_path).returncode == 1
