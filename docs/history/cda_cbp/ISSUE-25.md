# cda_cbp#25: Read __version__ from the installed package metadata instead of hardcoding it

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T08:21:04Z
- Closed: 2026-11-09T04:29:53Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/25

## Description

Part of [cda_cbp#18](ISSUE-18.md).

`cda_cbp/__init__.py` has `__version__ = "0.2.0"`, which repeats `pyproject.toml`'s `version`. gym-CDA writes `EXTENSION.version` beside every checkpoint that enables `cbp`, so a release that bumps one and not the other records a wrong version.

Fix: `__version__ = importlib.metadata.version("cda-cbp")`, plus a test that `cda_cbp.__version__` equals the `version` in `pyproject.toml` (read with `tomllib`), so an editable install that was not reinstalled after a bump fails the test rather than writing a stale version.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:52Z

Fixed on main in 3fc573d: __version__ comes from importlib.metadata, with a test that it matches pyproject.toml.
