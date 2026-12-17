# cda_cbp#30: CI workflow: restrict GITHUB_TOKEN permissions and pin actions by SHA

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:23Z
- Closed: 2026-11-09T04:30:03Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/30

## Description

## Problem

`.github/workflows/cda_cbp.yml` has no `permissions:` block, so its jobs get the repository's default `GITHUB_TOKEN` scope (write, for repositories created before GitHub changed the default, or if the setting was changed). The job needs only to read the repository. It also uses `actions/checkout@v4` and `actions/setup-python@v5` by mutable tag, and runs `pip install` of two unpinned git dependencies in the same job ([cda_cbp#13](ISSUE-13.md), [cda_cbp#19](ISSUE-19.md)).

Nothing here is exploitable today: the workflow triggers on `push`, `pull_request` (not `pull_request_target`) and `workflow_dispatch`, and uses no secrets. This is hardening.

## Suggested fix

- Add `permissions: contents: read` at the top level.
- Pin the two actions to commit SHAs with a `# v4` / `# v5` comment, and let Dependabot (`.github/dependabot.yml`, `package-ecosystem: github-actions`) keep them current.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:30:03Z

Implemented on main in 81eed20: contents: read, SHA-pinned actions, and Dependabot. Lint and test jobs are green.
