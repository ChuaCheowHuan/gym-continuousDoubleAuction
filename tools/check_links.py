"""Check relative links and heading anchors in README.md, docs/*.md (CONTRIBUTING.md included),
deprecated/*.md and deprecated/docs/*.md, AGENTS.md, CLAUDE.md and .agents/skills/*/SKILL.md
(.claude/skills is a copy of those).

Usage: python tools/check_links.py [repo_root]   (default: the repository root)
Prints one `file:line problem target` per broken link; exits 1 if any.
"""

import os
import re
import sys
from pathlib import Path

ROOT = (
    os.path.abspath(sys.argv[1])
    if len(sys.argv) > 1
    else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
LINK = re.compile(r"\]\(([^)\s]+)\)")
# History files record what was true when written (AGENTS.md rule 2), so they are not edited when a
# package or a document is removed: a link from them into packages/, or to one of the documents
# removed with those packages, that no longer exists is not a finding. Nor is a link into
# `gym_continuousDoubleAuction/`: the RLlib package moved to `deprecated/` (deprecated/MOVED.md).
# Nor is an anchor into a section that a rewrite for JAX left only in the RLlib copy of its document.
HISTORY = ("docs/16_verification_log.md", "docs/17_changelog.md")
REMOVED_DOCS = ("docs/22_jepa_integration.md", "docs/25_continual_backprop.md", "docs/packages.md")
# The RLlib-only documents moved to deprecated/docs/ (deprecated/MOVED.md, step 2).
MOVED_DOCS = tuple(
    f"docs/{name}.md"
    for name in (
        "09_distributed_training",
        "19_docker",
        "20_colab",
        "30_extensions",
        "32_algorithms",
    )
)


def reference_copy(dest):
    """The RLlib version of a document in docs/ that was rewritten for the JAX implementation:
    deprecated/docs/ under the same name (deprecated/MOVED.md). A history file's anchor into a
    section that is only there now is not a finding."""
    path = Path(os.path.relpath(dest, ROOT)).as_posix()
    if not path.startswith("docs/"):
        return dest
    return os.path.join(ROOT, "deprecated", path)


def slug(heading):
    s = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return s.replace(" ", "-")


def anchors(path):
    out, seen, fence = set(), {}, False
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.lstrip().startswith("```"):
                fence = not fence
                continue
            m = None if fence else re.match(r"^#{1,6}\s+(.*)", line)
            if m:
                base = slug(m.group(1))
                n = seen.get(base, 0)
                seen[base] = n + 1
                out.add(base if n == 0 else f"{base}-{n}")
    return out


def main():
    docs = os.path.join(ROOT, "docs")
    files = [os.path.join(ROOT, "README.md")] + [
        os.path.join(docs, f) for f in sorted(os.listdir(docs)) if f.endswith(".md")
    ]
    # The deprecated RLlib implementation's own documents (deprecated/MOVED.md).
    for sub in ("deprecated", os.path.join("deprecated", "docs")):
        folder = os.path.join(ROOT, sub)
        if os.path.isdir(folder):
            files += [
                os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.endswith(".md")
            ]
    # The project's instruction files and the skills link into docs/ too (issue #268);
    # each is optional, so a tree without them (a test fixture) is not an error.
    for name in ("AGENTS.md", "CLAUDE.md"):
        if os.path.isfile(os.path.join(ROOT, name)):
            files.append(os.path.join(ROOT, name))
    skills = os.path.join(ROOT, ".agents", "skills")
    if os.path.isdir(skills):
        files += [
            os.path.join(skills, d, "SKILL.md")
            for d in sorted(os.listdir(skills))
            if os.path.isfile(os.path.join(skills, d, "SKILL.md"))
        ]
    broken = []
    for f in files:
        fence = False
        with open(f, encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                if line.lstrip().startswith("```"):
                    fence = not fence
                    continue
                if fence:
                    continue
                for target in LINK.findall(line):
                    if re.match(r"^[a-z]+:", target):
                        continue
                    path, _, frag = target.partition("#")
                    dest = (
                        f if not path else os.path.normpath(os.path.join(os.path.dirname(f), path))
                    )
                    rel = Path(os.path.relpath(f, ROOT)).as_posix()  # the same output on every OS
                    if not os.path.exists(dest):
                        gone = Path(os.path.relpath(dest, ROOT)).as_posix()
                        if rel in HISTORY and (
                            gone.startswith(("packages/", "gym_continuousDoubleAuction/"))
                            or gone in REMOVED_DOCS + MOVED_DOCS
                        ):
                            continue
                        broken.append(f"{rel}:{i} missing {target}")
                    elif frag and dest.endswith(".md") and frag not in anchors(dest):
                        copy = reference_copy(dest)
                        if rel in HISTORY and os.path.exists(copy) and frag in anchors(copy):
                            continue
                        broken.append(f"{rel}:{i} anchor {target}")
    print("\n".join(broken))
    print(f"TOTAL {len(broken)} broken link(s)", file=sys.stderr)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
