# cda_cbp#4: Pin gym-CDA to the version that carries the API this package uses

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-10-22T12:04:32Z
- Closed: 2026-10-22T14:09:10Z
- Labels: enhancement, S3-moderate
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/4

## Description

**Severity:** S3 (review finding X3)

`pyproject.toml` depends on `gym_continuousDoubleAuction>=2.0,<3`. The package needs `learner_order`, `optim_learner.adam_settings`, `effective_rank(too_few_rows=)` and, after the extra-heads fix, `TrunkOutput.extra_heads`, and none of these is in every 2.0.0. Raise the lower bound to 2.1 once gym-CDA releases it (ChuaCheowHuan/gym-continuousDoubleAuction#339).
