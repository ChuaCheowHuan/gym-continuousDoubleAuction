"""Copy the project skills from .agents/skills (the one real copy) to .claude/skills.

Codex reads `.agents/skills`, Claude Code reads `.claude/skills`; the format is the same. Edit a
skill in `.agents/skills`, run this, and commit both folders. A copy rather than a symlink,
because git checks a symlink out as a plain text file on Windows.

Usage: python tools/sync_skills.py [--check] [repo_root]
--check changes nothing and exits 1 if the copies differ (`test_sync_skills.py` runs it in CI).
A skill that exists only in `.claude/skills` is reported, never deleted.
"""

import argparse
import shutil
import sys
from pathlib import Path

SOURCE = Path(".agents") / "skills"
COPY = Path(".claude") / "skills"


def tree(skill):
    """{relative path: bytes} of a skill folder, without Python's bytecode."""
    return {
        p.relative_to(skill).as_posix(): p.read_bytes()
        for p in sorted(skill.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def skills(folder):
    return {p.name: p for p in sorted(folder.iterdir()) if p.is_dir()} if folder.is_dir() else {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 on a difference")
    args = ap.parse_args(argv)

    source, copy = skills(args.root / SOURCE), skills(args.root / COPY)
    if not source:
        print(f"no skills in {args.root / SOURCE}", file=sys.stderr)
        return 1
    stale = [n for n, p in source.items() if n not in copy or tree(p) != tree(copy[n])]
    unknown = [n for n, p in copy.items() if n not in source and tree(p)]

    for name in stale:
        if args.check:
            print(f"{name}: {COPY.as_posix()} differs; run python tools/sync_skills.py")
            continue
        target = args.root / COPY / name
        if target.exists():
            shutil.rmtree(target)
        for relative, data in tree(source[name]).items():
            path = target / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        print(f"{name}: copied")
    for name in unknown:
        print(f"{name}: only in {COPY.as_posix()}; move it to {SOURCE.as_posix()} or delete it")
    return 1 if unknown or (args.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
