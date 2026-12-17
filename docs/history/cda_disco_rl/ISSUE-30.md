# cda_disco_rl#30: Cache value_norm's (mean, std) instead of recomputing them in JAX on every call

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:50Z
- Closed: 2026-11-09T05:35:11Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/30

## Description

Part of [cda_disco_rl#18](ISSUE-18.md), item 2.

`ValueNormModule.compute_values` calls `value_norm_stats()`, which builds a new `EmaMoments` and runs two JAX `normalize` calls each time. That happens on every GAE pass, every minibatch's loss and every `EmaAdvantages` pass, but the moments change only once per batch. Cache `(mean, std)` on the module, refresh it in `update_value_norm` and `set_state`, and keep `test_value_norm.py` passing, including the exact-restore checkpoint test.
