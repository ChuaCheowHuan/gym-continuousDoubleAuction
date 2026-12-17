# cda_disco_rl#21: CI runs no lint or format check, though docs/development.md sets the style

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:58:51Z
- Closed: 2026-11-09T05:42:37Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/21

## Description

## What happens

`docs/development.md` §2 says the style is `ruff format .` (line length 100) and `pyflakes cda_discorl tests`. Nothing checks it: `.github/workflows/cda_discorl.yml` installs the package and runs `pytest` only, and no test runs either tool. gym-CDA enforces the same rules from its suite (`test_lint`, `test_types`).

Checked on main 52925c7 with ruff 0.17.4 and pyflakes: `ruff format --check .` reports 28 files already formatted and pyflakes is clean, so adding the check today fails nothing. Without it, the next unused import or unformatted file lands silently.

`ruff check --select B` over `cda_discorl/` also reports:

- B905 (`zip()` without `strict=`) at `upstream.py:106` (already [cda_disco_rl#14](ISSUE-14.md)), `policy_prediction.py:87` and `value_norm.py:70`. The last two are safe (equal splits, fixed tuples).
- B023 at `disco103/learner.py:233`. This is a false positive: `pick` is called in the same loop iteration that defines it.

## Suggested fix

Add a `lint` step to the workflow before the tests: `pip install ruff pyflakes`, then `ruff format --check .` and `pyflakes cda_discorl tests`. ruff already excludes `third_party`. Optionally add `ruff check --select B905` once [cda_disco_rl#14](ISSUE-14.md) is fixed.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:42:36Z

Fixed on `main`.

The workflow gains a `Lint and format` step before the install: `pip install ruff==0.17.4 pyflakes`, then `ruff format --check .` and `pyflakes cda_discorl tests` (`5765cf3`). Both matrix legs of [run 42568432640](https://github.com/ChuaCheowHuan/cda_disco_rl/actions/runs/42568432640) ran it and passed.

`ruff check --select B905` is not enabled: the remaining `zip()` sites outside `upstream.py` are in tests and fixed tuples, and the issue calls it optional.
