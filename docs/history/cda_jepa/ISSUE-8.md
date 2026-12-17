# cda_jepa#8: test_packaging fails on the documented editable dev install

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:33Z
- Closed: 2026-11-08T11:54:16Z
- Labels: bug, S3-moderate, test-gap, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/8

## Description

## What is wrong

`docs/development.md` says to install with `pip install -e ".[test]"`. With that install, `src` is a namespace package whose `__path__` has two entries: the submodule directory and the editable finder hook (`__editable__.cda_jepa-0.1.0.finder.__path_hook__`). `_installed_files` in `tests/test_packaging.py` (line 31) does `(path,) = importlib.import_module(package).__path__` and fails:

```
FAILED tests/test_packaging.py::test_every_installed_fork_file_equals_the_submodule[src]
ValueError: too many values to unpack (expected 1)
```

Reproduced with Python 3.12, an editable install, and submodules checked out. CI passes only because it does a non-editable `pip install ".[test]"`.

## Suggested fix

Iterate over `__path__` and keep only entries that are real directories, or resolve the file location with `importlib.util.find_spec("src.masks.utils").origin`.
