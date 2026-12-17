# cda_jepa#19: Install lejepa and scipy only as an optional extra until SIGReg lands

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:55:39Z
- Closed: 2026-11-09T05:51:05Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/19

## Description

Part of [cda_jepa#11](ISSUE-11.md). Nothing imports `lejepa`, yet it is installed by default and pulls in `scipy`. Move it (and `scipy`) to an optional extra such as `cda-jepa[lejepa]`, keep the byte-for-byte check in `tests/test_packaging.py` for when it is installed, and update `README.md` and `docs/provenance.md`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T05:51:05Z

Fixed in f0e43c8595089648aa805c48fcb0386619199e72: the default wheel no longer carries LeJEPA. `cda-jepa[lejepa]` installs the pinned fork at 8f1a7bc plus `scipy`, and `test_packaging.py` covers both the installed and absent cases.
