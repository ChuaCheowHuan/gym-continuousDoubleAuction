"""Check relative links and heading anchors in README.md, docs/*.md (CONTRIBUTING.md included),
AGENTS.md, CLAUDE.md and .agents/skills/*/SKILL.md (.claude/skills is a copy of those).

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
# `gym_continuousDoubleAuction/` or `deprecated/`: the RLlib package moved to `deprecated/`, and
# was deleted from there (issue #553, and the tag `rllib-final`). Nor is a link into `docs/history/`,
# removed on 2026-12-26 (changelog 242; its MOVED.md is at commit c12f7a0). Nor is an anchor into a document that was rewritten for JAX: the section it named was in the RLlib
# version, which is at that tag.
HISTORY = ("docs/16_verification_log.md", "docs/17_changelog.md")
REMOVED_DOCS = ("docs/22_jepa_integration.md", "docs/25_continual_backprop.md", "docs/packages.md")
# The RLlib-only documents moved to deprecated/docs/ (MOVED.md, step 2).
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


#: The documents rewritten for the JAX implementation (MOVED.md, steps 3a to 3c):
#: their RLlib versions, with the sections history files link to, are at the tag `rllib-final`.
REWRITTEN_DOCS = tuple(
    f"docs/{name}.md"
    for name in (
        "00_getting_started", "01_overview", "02_architecture", "03_matching_engine",
        "04_accounting", "05_observation_space", "06_action_space", "07_reward_function",
        "08_self_play_league", "10_testing", "11_logging_and_observability",
        "12_perspective_rl_researcher", "13_perspective_financial_trader",
        "14_perspective_ai_engineer", "18_configuration", "23_probe_harness", "26_runbook",
        "28_glossary", "31_exogenous_market", "map",
    )
)  # fmt: skip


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
                            gone.startswith(
                                (
                                    "packages/",
                                    "gym_continuousDoubleAuction/",
                                    "deprecated/",
                                    "docs/history/",
                                )
                            )
                            or gone in REMOVED_DOCS + MOVED_DOCS
                        ):
                            continue
                        broken.append(f"{rel}:{i} missing {target}")
                    elif frag and dest.endswith(".md") and frag not in anchors(dest):
                        doc = Path(os.path.relpath(dest, ROOT)).as_posix()
                        if rel in HISTORY and doc in REWRITTEN_DOCS:
                            continue
                        broken.append(f"{rel}:{i} anchor {target}")
    print("\n".join(broken))
    print(f"TOTAL {len(broken)} broken link(s)", file=sys.stderr)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
