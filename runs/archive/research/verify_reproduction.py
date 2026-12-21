"""Verify the relocated research workspace, without running a training or simulation job."""

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlsplit

RESEARCH = Path(__file__).resolve().parent
REPO = RESEARCH.parents[2]
DOCUMENTATION = REPO / "docs" / "research"
RUNS = RESEARCH.parent  # runs/archive
# The workspace folder holds the two worktrees and the link `runs` -> ../runs/archive. The frozen
# runners address `../../../runs/...` from a worktree's package folder, which lands here.
WORKSPACE = REPO / ".worktree"
PACKAGE = WORKSPACE / "wt-option-b" / "packages" / "cda_selfplay"
PINNED = {
    "wt-option-b": "73f7cfeb2f067088ddbcea0656f3a860ddcc414f",
    "wt-stage0": "a764c77c6233a8b641bc5bdff528496bd5e1ae71",
}
PANELS = (
    ("Stage 1c", "stage1c", "stage1c.py"),
    ("Stage 1c signal", "stage1c-signal", "signal_run.py"),
    ("Stage 1c supplier", "stage1c-supplier", "supplier_run.py"),
    ("Stage 1c corrected", "stage1c-corrected", "corrected_run.py"),
    ("Stage 1c customer", "stage1c-customer", "customer_run.py"),
    ("Stage 1c economic", "stage1c-economic", "economic_run.py"),
    ("Stage 1c informed", "stage1c-informed", "informed_run.py"),
)


def verify_manifest(manifest, directory):
    count = 0
    for line in manifest.read_text().splitlines():
        expected, relative = line.split("  ", 1)
        path = directory / relative
        with path.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Checksum mismatch: {path}")
        count += 1
    return count


def git_path(value, base):
    # Windows Git registers absolute drive-letter paths. WSL can resolve the same
    # physical directories without rewriting the shared worktree registry.
    if os.name != "nt" and PureWindowsPath(value).drive:
        value = subprocess.check_output(["wslpath", "-u", value], text=True).strip()
    return (base / value).resolve()


def verify_layout():
    if (PACKAGE / "../../..").resolve() != WORKSPACE.resolve():
        raise ValueError(f"Unexpected package depth: {PACKAGE}")
    if not (WORKSPACE / "runs").exists() or (WORKSPACE / "runs").resolve() != RUNS.resolve():
        raise ValueError(
            f"{WORKSPACE / 'runs'} must be a link to {RUNS}: the frozen runners' ../../../runs "
            "paths resolve through it (docs/research/Research workspace.md, 'The workspace folder')."
        )
    for name, expected in PINNED.items():
        checkout = WORKSPACE / name
        gitfile = checkout / ".git"
        prefix, pointer = gitfile.read_text().strip().split(": ", 1)
        metadata = git_path(pointer, checkout)
        if prefix != "gitdir" or metadata != REPO / ".git" / "worktrees" / name:
            raise ValueError(f"Unexpected worktree metadata: {gitfile}")
        backlink = git_path((metadata / "gitdir").read_text().strip(), metadata)
        if backlink != gitfile:
            raise ValueError(f"Stale worktree registration: {metadata / 'gitdir'}")
        actual = subprocess.check_output(
            ["git", f"--git-dir={metadata}", f"--work-tree={checkout}", "rev-parse", "HEAD"],
            text=True,
        ).strip()
        if actual != expected:
            raise ValueError(f"{checkout} has revision {actual}; expected {expected}")
        for relative in (
            "packages/cda_selfplay/scripts/stage2.py",
            "packages/cda_selfplay/docs/stage2_plan.json",
        ):
            if not (checkout / relative).is_file():
                raise FileNotFoundError(checkout / relative)
    print("Both linked worktree revisions and historical launcher inputs verified.")
    launchers = sorted(RUNS.glob("stage2*/run.sh"))
    if len(launchers) != 8:
        raise ValueError(f"Expected eight historical launchers, found {len(launchers)}")
    for launcher in launchers:
        text = launcher.read_text()
        source = re.search(r'^cd "\$ROOT/([^"\n]+)"', text, re.MULTILINE)
        output = re.search(r'^OUT="\$ROOT/([^"\n]+)"', text, re.MULTILINE)
        if not source or not output or launcher.parents[3] != REPO:
            raise ValueError(f"Unexpected historical launcher paths: {launcher}")
        if (WORKSPACE / output[1]).resolve() != launcher.parent / "out":
            raise ValueError(f"Incorrect output path in {launcher}")
        if (
            not (WORKSPACE / output[1]).is_dir()
            or not (WORKSPACE / source[1] / "scripts/stage2.py").is_file()
        ):
            raise FileNotFoundError(launcher)
    print(
        f"{len(launchers)} historical launchers resolve to their existing source and output folders."
    )


def verify_evidence():
    prior = RESEARCH / "RSI v2 evidence"
    inputs = verify_manifest(prior / "inputs.sha256", WORKSPACE)
    replay = verify_manifest(prior / "arrays.sha256", RUNS / "v2-feasibility")
    print(f"G/H: {inputs} inputs and {replay} saved replay arrays verified.")
    original = RESEARCH / "Stage 1c"
    total = 0
    for folder, run, filename in PANELS:
        d = RESEARCH / folder
        sources = (d / "plan.json", d / "Protocol.md", d / filename)
        if d != original:
            sources = (
                original / "stage1c.py",
                original / "plan.json",
                d / "Protocol.md",
                d / "plan.json",
                d / filename,
            )
        stamp = hashlib.sha256(b"".join(p.read_bytes() for p in sources)).hexdigest()
        raw = RUNS / run / stamp[:12]
        batches = verify_manifest(d / "arrays.sha256", raw)
        total += batches
        print(f"{folder}: digest {stamp[:12]}, {batches} saved batches verified.")
    print(f"Total: {total} Stage 1c batches verified.")


def headings(path):
    anchors = set()
    counts = {}
    fenced = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced:
            continue
        match = re.match(r"^#{1,6}\s+(.*)", line)
        if not match:
            continue
        slug = re.sub(r"[^\w\- ]", "", match[1].strip().lower()).replace(" ", "-")
        index = counts.get(slug, 0)
        counts[slug] = index + 1
        anchors.add(slug if index == 0 else f"{slug}-{index}")
    return anchors


def verify_links():
    count = 0
    for document in sorted((*DOCUMENTATION.rglob("*.md"), *RESEARCH.rglob("*.md"))):
        content = document.read_text(encoding="utf-8-sig")
        for match in re.finditer(r"\]\(([^)\n]+)\)", content):
            link = urlsplit(match[1].strip().strip("<>"))
            if link.scheme or link.netloc:
                continue
            target = (document.parent / unquote(link.path)).resolve() if link.path else document
            if not target.exists():
                raise FileNotFoundError(f"{document}: {match[1]} resolves to {target}")
            if (
                link.fragment
                and target.suffix.lower() == ".md"
                and unquote(link.fragment) not in headings(target)
            ):
                raise ValueError(f"{document}: missing anchor {match[1]}")
            count += 1
    print(f"{count} local Markdown paths and anchors verified.")


def run_tests():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PACKAGE)
    env.setdefault("JAX_PLATFORMS", "cpu")
    env.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    tests = sorted(RESEARCH.glob("Stage 1c*/test*.py"))
    if not tests:
        raise FileNotFoundError("No Stage 1c test files found")
    # Keep the registered source files and their working-directory-based run paths intact.
    subprocess.run(
        [sys.executable, "-m", "pytest", *map(str, tests), "-q"], cwd=PACKAGE, env=env, check=True
    )
    subprocess.run(
        [sys.executable, str(RESEARCH / "Stage 1c/check_reference.py")],
        cwd=PACKAGE,
        env=env,
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tests",
        action="store_true",
        help="Also execute existing Stage 1c regression and historical reset checks (JAX required).",
    )
    args = parser.parse_args()
    verify_layout()
    verify_links()
    verify_evidence()
    if args.tests:
        run_tests()
    print(
        "Research workspace verification complete. No training or new experimental panel was launched."
    )


if __name__ == "__main__":
    main()
