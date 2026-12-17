# cda_jepa#27: The lejepa fork tracks __pycache__ files, so an editable install dirties the submodule

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T11:27:54Z
- Closed: 2026-11-09T05:51:08Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/27

## Description

## What is wrong (reproduced)

`third_party/lejepa` (ChuaCheowHuan/lejepa at `c293d29`) commits 61 `__pycache__/*.pyc` files. With the documented `pip install -e ".[test]"`, the first import rewrites them for the local Python, so `git status` shows `third_party/lejepa` as modified (`-dirty`) and untracked `.pyc` files appear. Committing that by accident would move the pin to nothing.

The installed wheel is not affected: `exclude-package-data` drops the `.pyc` files, and `tests/test_packaging.py` compares `.py` files only.

## Fix

In the fork: remove the `__pycache__` directories, add them to its `.gitignore`, and move this repository's pin to that commit. Until then, `git -C third_party/lejepa checkout . && git -C third_party/lejepa clean -f` restores it, or run with `PYTHONDONTWRITEBYTECODE=1`. Related: [cda_jepa#19](ISSUE-19.md) would stop installing lejepa by default.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:51:07Z

Fixed: the LeJEPA fork commit 8f1a7bc removes all 61 tracked `__pycache__` files and adds a `.gitignore`; cda_jepa's submodule pin moved to that commit in f0e43c8595089648aa805c48fcb0386619199e72. Importing `lejepa` now leaves the submodule clean.
