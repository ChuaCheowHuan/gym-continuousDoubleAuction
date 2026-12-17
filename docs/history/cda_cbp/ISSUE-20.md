# cda_cbp#20: CI: add a ruff format, pyflakes and mypy gate

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:20:21Z
- Closed: 2026-11-09T04:29:51Z
- Labels: test-gap, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/20

## Description

Part of [cda_cbp#13](ISSUE-13.md).

## Problem

The workflow runs only `pytest`. `pyproject.toml` configures ruff (line length 100, `third_party` excluded), but nothing checks it, and there is no pyflakes or mypy step. gym-CDA's own suite enforces all three (its `test_lint` and `test_types`).

## Suggested fix

Add a `lint` job (no torch needed for the first two):

- `ruff format --check .`
- `python -m pyflakes cda_cbp tests`
- `mypy cda_cbp/cbp.py` (needs torch and gym-CDA installed, so it can run in the existing job after the install step), starting with zero errors or with a recorded baseline.

Add `ruff`, `pyflakes` and `mypy` to a `dev` extra and mention it in `docs/development.md`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:50Z

Implemented on main in 81eed20 and c8ae425: ruff format --check, pyflakes and mypy gates, plus a dev extra. Both lint and test jobs are green.
