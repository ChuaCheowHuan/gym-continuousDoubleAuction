"""tools/local_ci.py: the pre-push check runs the CI of what a push changes.

gym-CDA's own suite runs on every push, as `tests.yml` does. A package runs when its folder,
its workflow or `.gitmodules` changes, as its workflow's `paths` filter does; cda_cbp also runs
when cda_jepa changes (its tests install it), and cda_rsi, which has no workflow, runs when its
folder, a package it uses (cda_jepa, cda_cbp, cda_disco_rl) or `.gitmodules` changes. On Windows the checks run in WSL, which is Linux like the CI runners.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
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


@pytest.mark.parametrize(
    "path, area",
    [
        ("packages/cda_jepa/cda_jepa/encoder.py", "cda_jepa"),
        ("packages/cda_cbp/cda_cbp/cbp.py", "cda_cbp"),
        ("packages/cda_disco_rl/cda_discorl/__init__.py", "cda_disco_rl"),
        ("packages/cda_rsi/cda_rsi/runner.py", "cda_rsi"),
        (".github/workflows/cda_jepa.yml", "cda_jepa"),
        (".github/workflows/cda_cbp.yml", "cda_cbp"),
        (".github/workflows/cda_discorl.yml", "cda_disco_rl"),
    ],
)
def test_a_package_runs_when_its_files_or_workflow_change(local_ci, path, area):
    # a cda_jepa change also runs cda_cbp (test_cda_cbp_runs_when_cda_jepa_changes)
    assert local_ci.areas_for([path])[:2] == ["gym-cda", area]


@pytest.mark.parametrize(
    "path",
    [
        "gym_continuousDoubleAuction/envs/continuousDoubleAuction_env.py",
        "config/train_config.json",
        "setup.py",
        "pyproject.toml",
        "MANIFEST.in",
    ],
)
def test_a_gym_cda_change_runs_every_package(local_ci, path):
    """Each package is tested against the gym-CDA beside it, as its workflow is."""
    assert local_ci.areas_for([path]) == [
        "gym-cda",
        "cda_jepa",
        "cda_cbp",
        "cda_disco_rl",
        "cda_rsi",
    ]


def test_a_submodule_change_runs_every_package_with_submodules(local_ci):
    assert local_ci.areas_for([".gitmodules"]) == [
        "gym-cda",
        "cda_jepa",
        "cda_cbp",
        "cda_disco_rl",
        "cda_rsi",
    ]


def test_cda_cbp_runs_when_cda_jepa_changes(local_ci):
    """cda_cbp's tests install packages/cda_jepa from the same checkout."""
    assert local_ci.areas_for(["packages/cda_jepa/README.md"])[:3] == [
        "gym-cda",
        "cda_jepa",
        "cda_cbp",
    ]


@pytest.mark.parametrize(
    "path, package",
    [
        ("packages/cda_jepa/cda_jepa/encoder.py", "cda_jepa"),
        ("packages/cda_cbp/cda_cbp/cbp.py", "cda_cbp"),
        ("packages/cda_disco_rl/cda_discorl/__init__.py", "cda_disco_rl"),
    ],
)
def test_cda_rsi_runs_when_a_package_it_uses_changes(local_ci, path, package):
    """cda_rsi offers jepa, ppo_cbp and ppo_discorl, so its tests install all three."""
    areas = local_ci.areas_for([path])
    assert package in areas and areas[-1] == "cda_rsi"


def test_a_prefix_is_not_a_folder(local_ci):
    assert local_ci.areas_for(["packages/cda_rsi_notes.md"]) == ["gym-cda"]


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
    argv = local_ci.wsl_command("Ubuntu", "/mnt/c/repo", ["cda_rsi"], ["--ci-pins"])
    assert argv[:4] == ["wsl.exe", "-d", "Ubuntu", "--cd"]
    assert argv[4] == "/mnt/c/repo"
    assert argv[5:] == [
        "--",
        "python3.12",
        "tools/local_ci.py",
        "--native",
        "--only",
        "cda_rsi",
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
