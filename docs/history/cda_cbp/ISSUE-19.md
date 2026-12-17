# cda_cbp#19: CI: pin GYM_CDA_REF and the cda-jepa test dependency; track master on a schedule

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:20:17Z
- Closed: 2026-11-09T04:29:48Z
- Labels: S3-moderate, test-gap, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/19

## Description

Part of [cda_cbp#13](ISSUE-13.md).

## Problem

`.github/workflows/cda_cbp.yml` sets `GYM_CDA_REF: ${{ inputs.gym_cda_ref || 'master' }}`, and `pyproject.toml`'s `test` extra is `cda-jepa @ git+https://github.com/ChuaCheowHuan/cda_jepa` with no ref. A push or PR run tests whatever those two `master`/`main` branches hold at that moment, so a green run is not reproducible and an upstream change can turn `main` red with no commit here.

## Suggested fix

- Default `GYM_CDA_REF` to a commit SHA (or a tag once gym-CDA tags releases), and pin cda-jepa in the `test` extra to a SHA (`@<sha>`).
- Add a `schedule:` trigger (weekly) whose run overrides both to `master`/`main`, so drift is still caught, without blocking PRs.
- Note the pinned SHAs in `docs/development.md` (where it names `GYM_CDA_REF`) and how to move them.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:47Z

Implemented on main in 81eed20: GYM_CDA_REF and cda-jepa are pinned by commit, and a weekly scheduled run tracks master/main. The pinned run is green (42561904365).
