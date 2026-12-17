# cda_cbp#13: CI: pin gym-CDA and cda-jepa, add lint/format/type checks

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:42Z
- Closed: 2026-11-09T04:29:43Z
- Labels: S3-moderate, test-gap, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/13

## Description

## Problem

- `.github/workflows/cda_cbp.yml` defaults `GYM_CDA_REF` to `master`, and the `test` extra in `pyproject.toml` pulls `cda-jepa @ git+https://github.com/ChuaCheowHuan/cda_jepa` with no ref. A green run is therefore not reproducible, and a change in either upstream can break `main` with no commit here. The unpinned git dependency is also a supply-chain risk.
- The workflow only runs `pytest`. `ruff format --check`, pyflakes and mypy are not in CI, although `pyproject.toml` configures ruff and gym-CDA's own suite enforces all three.

## Split (triage, 2026-11-08)

This issue tracks two independent pieces of work, now sub-issues:

1. Pin the upstream refs, with a scheduled job that tracks `master` (agent).
2. Add a lint, format and type gate (agent).

The third item this issue used to list (regression tests for non-training forwards and padded sequences) belongs to the fixes of [cda_cbp#10](ISSUE-10.md) and [cda_cbp#11](ISSUE-11.md), which each require a failing-first regression test, so it was removed here as a duplicate.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:42Z

Closed as covered by [cda_cbp#19](ISSUE-19.md) and [cda_cbp#20](ISSUE-20.md), both implemented on main and green in CI run 42561904365.
