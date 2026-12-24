---
name: cda-branch-and-pr
description: Branch, commit, push and open a PR in this repository the way it is kept (atomic commits, counts in step, local CI, workflow-scope limit). Use for "commit", "push", "open the PR", at the end of any change, and before handing a branch to someone else.
---

# Branch, commit and open a PR

The rules are AGENTS.md (Roles, Avoiding clashes, rules 2, 4, 5 and 7) and `docs/CONTRIBUTING.md`. This is the order to
apply them in, with the mistakes already made once.

## Steps

1. **Start from `origin/master`.** Check `gh pr list` for open PRs that change the same files, and
   stop if one does. `<app>` below is `claude` or `codex`. `git fetch origin`, then a new branch from `origin/master`
   (`git switch -c <app>/<topic> origin/master`), never on top of a merged PR. When another
   session is using the checkout, work in a worktree instead:
   `git worktree add ../<dir> -b <app>/<topic> origin/master`. Worktrees share the stash, so
   set work aside with a WIP commit, not `git stash`.
2. **Keep temp files out of the tree.** pytest on Windows can leave `pytest-of-<user>` and
   `cda-rsi-mirror-*` folders in the working tree; pass `--basetemp=<dir>` under a path listed
   in `.git/info/exclude`, and check `git status --short` before every commit.
3. **Atomic commits**, one change each, in the order code, tests, docs. The message says what
   was wrong and what changed, ends with the attribution lines the session gives, and names
   no model in the subject. Fixes cite their issue (`Fixes #N` in the PR, `#N` in the commit).
4. **Counts move together.** Any test added or removed changes `docs/10_testing.md` (per-file
   row and both totals), the code size in `docs/14_perspective_ai_engineer.md`, and, for a
   package, its own `docs/development.md` count. Run skill `cda-doc-sync`; `test_docs_*` and
   `test_links` fail when they disagree.
5. **History is append-only.** A new section at the end of `docs/17_changelog.md` (and the
   package's `CHANGELOG.md` when a package changed). Never edit `docs/16`, an old changelog
   section, or a phase report.
6. **Check before pushing.** `python -m pytest tests deprecated/gym_continuousDoubleAuction/test -q`, each
   changed package's `python -m pytest -q` from its folder, `ruff format --check .`,
   `python -m pyflakes <package> tests`, `python tools/check_links.py` (`TOTAL 0`). A failure
   that also fails on `origin/master` is not yours: show that, and say so in the PR.
7. **Push.** With the pre-push hook enabled (`git config core.hooksPath .githooks`) a push runs
   `tools/local_ci.py` for what it changes and takes minutes; run it in the background.
   A change under `.github/workflows/` is refused for a token without the `workflow` scope:
   leave the file alone and put the exact edit in the PR body for the owner to apply.
8. **Open the PR** with `gh pr create`: first line `Builder: Claude Code` or
   `Builder: Codex`, then what changed and why, what still needs a GPU run, each issue it closes
   (`Fixes #N`), the measured before and after (test counts, timings), anything not re-run as
   an unchecked box, and the session's PR attribution line. After a later push, update the
   counts in the description.

## Guardrails

- Never merge: Huan does.
- Do not open a PR from a review unless asked (AGENTS.md rule 8).
- A number the user names may be the wrong issue (S2-14 is #109, not #99): look it up.
- Leave another session's branch and PR alone; never force-push a branch you did not create.
