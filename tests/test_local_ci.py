"""tools/local_ci.py: the pre-push check runs the CI of what a push changes.

gym-CDA's own suite runs on every push, as `tests.yml` does. It is the only area now: the
packages that had their own areas and workflows (cda_jepa, cda_cbp, cda_disco_rl, cda_rsi) were
removed. On Windows the checks run in WSL, which is Linux like the CI runners.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "local_ci.py"


@pytest.fixture(scope="module")
def local_ci():
    spec = importlib.util.spec_from_file_location("local_ci", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up while it loads
    try:
        spec.loader.exec_module(module)  # importing must not run anything
    finally:
        del sys.modules[spec.name]
    return module


def test_gym_cda_runs_on_every_push(local_ci):
    assert local_ci.areas_for([]) == ["gym-cda"]
    assert local_ci.areas_for(["README.md"]) == ["gym-cda"]


def test_the_hook_input_skips_deleted_refs(local_ci):
    zero = "0" * 40
    text = (
        f"refs/heads/a {'1' * 40} refs/heads/a {'2' * 40}\n"
        f"(delete) {zero} refs/heads/b {'3' * 40}\n"
        f"refs/heads/c {'4' * 40} refs/heads/c {zero}\n"
    )
    assert local_ci.parse_hook_input(text) == [("1" * 40, "2" * 40), ("4" * 40, None)]


def test_a_push_that_only_deletes_tests_nothing(local_ci):
    assert local_ci.parse_hook_input(f"(delete) {'0' * 40} refs/heads/b {'3' * 40}\n") == []


def test_windows_hands_the_run_to_wsl(local_ci):
    argv = local_ci.wsl_command("Ubuntu", "/mnt/c/repo", ["gym-cda"], ["--ci-pins"])
    assert argv[:4] == ["wsl.exe", "-d", "Ubuntu", "--cd"]
    assert argv[4] == "/mnt/c/repo"
    assert argv[5:] == [
        "--",
        "python3.12",
        "tools/local_ci.py",
        "--native",
        "--only",
        "gym-cda",
        "--ci-pins",
    ]


def test_a_branch_deleted_here_is_pruned_from_the_test_clone(local_ci, tmp_path, monkeypatch):
    """The clone keeps a copy of every branch it fetches; one deleted here must not linger."""

    def git(*args, cwd):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
        )

    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "master", cwd=repo)
    (repo / "f").write_text("x")
    git("add", "f", cwd=repo)
    git("commit", "-q", "-m", "one", cwd=repo)
    git("branch", "gone", cwd=repo)
    monkeypatch.setattr(local_ci, "ROOT", repo)
    monkeypatch.setenv("LOCAL_CI_HOME", str(tmp_path / "home"))
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()

    def local_refs(src):
        out = subprocess.run(
            ["git", "for-each-ref", "--format=%(refname)", "refs/local/heads"],
            cwd=src,
            capture_output=True,
            text=True,
        )
        return out.stdout.split()

    src = local_ci.prepare_source(head, [])
    assert "refs/local/heads/gone" in local_refs(src)
    git("branch", "-D", "gone", cwd=repo)
    local_ci.prepare_source(head, [])
    assert local_refs(src) == ["refs/local/heads/master"]


def test_untracked_leftovers_are_cleaned_even_when_they_hold_a_nested_repo(
    local_ci, tmp_path, monkeypatch
):
    """A commit that removes a package leaves its folder in the clone if the folder held a
    submodule checkout: `git clean -fd` skips a directory that contains another repository, so
    `ruff format --check .` then scanned the removed package's code."""

    def git(*args, cwd):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=cwd,
            check=True,
            capture_output=True,
        )

    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "master", cwd=repo)
    (repo / "f").write_text("x")
    git("add", "f", cwd=repo)
    git("commit", "-q", "-m", "one", cwd=repo)
    monkeypatch.setattr(local_ci, "ROOT", repo)
    monkeypatch.setenv("LOCAL_CI_HOME", str(tmp_path / "home"))
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()

    src = local_ci.prepare_source(head, [])
    nested = src / "packages" / "gone" / "third_party" / "fork"
    nested.mkdir(parents=True)
    git("init", "-q", cwd=nested)  # a nested repository, as a submodule checkout is
    (nested / "code.py").write_text("x = 1\n")
    (src / "stray.txt").write_text("left by a run")

    local_ci.prepare_source(head, [])
    assert not (src / "packages" / "gone").exists()
    assert not (src / "stray.txt").exists()


def test_a_worktree_is_fetched_from_its_own_git_dir(local_ci, tmp_path):
    """#437: in WSL, git could not follow a Windows worktree's `gitdir: C:/...` line, so every
    push from a worktree failed. The clone fetches from that git dir, translated to WSL's
    `/mnt/<drive>` mount; a normal checkout is fetched from its root as before."""
    plain = tmp_path / "plain"
    (plain / ".git").mkdir(parents=True)
    assert local_ci.fetch_source(plain, windows=False) == str(plain)

    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text("gitdir: C:/Users/u/repo/.git/worktrees/wt\n")
    assert local_ci.fetch_source(wt, windows=False) == "/mnt/c/Users/u/repo/.git/worktrees/wt"
    # On Windows itself git follows the line, so the Windows path is used as it is.
    assert local_ci.fetch_source(wt, windows=True) == "C:/Users/u/repo/.git/worktrees/wt"

    (wt / ".git").write_text("gitdir: /home/u/repo/.git/worktrees/wt\n")
    assert local_ci.fetch_source(wt, windows=False) == "/home/u/repo/.git/worktrees/wt"
    (wt / ".git").write_text("gitdir: ../repo/.git/worktrees/wt\n")
    assert local_ci.fetch_source(wt, windows=False) == str(wt / "../repo/.git/worktrees/wt")
