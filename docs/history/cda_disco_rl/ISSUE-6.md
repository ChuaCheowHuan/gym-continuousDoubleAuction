# cda_disco_rl#6: Pin gym-CDA to the version that carries the API this package uses

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:43Z
- Closed: 2026-10-22T14:08:53Z
- Labels: enhancement, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/6

## Description

**Severity:** S3 (review finding X3)

`pyproject.toml` depends on `gym_continuousDoubleAuction>=2.0,<3`, but the package needs the `market_variety` era API and, after the extra-heads fix, `extra_trunk_heads`. Raise the lower bound to 2.1 once gym-CDA releases it (ChuaCheowHuan/gym-continuousDoubleAuction#339).
