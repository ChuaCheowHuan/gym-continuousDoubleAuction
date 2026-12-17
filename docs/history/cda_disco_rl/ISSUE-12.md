# cda_disco_rl#12: validate accepts a repeated module id, which updates value_norm and Disco103 state twice per batch

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:15Z
- Closed: 2026-11-09T04:20:56Z
- Labels: bug, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/12

## Description

## What happens

`config.validate` (`cda_discorl/config.py`, around line 102) checks that `modules` is a non-empty list of trainable ids, but not that the ids are unique. Reproduced:

```python
s = {**config.DEFAULTS, "modules": ["policy_0", "policy_0"], "value_norm": True}
config.validate(s, cfg)   # passes
```

Several pieces then loop over the list as given:

- `ValueNormMoments` (`value_norm.py`) calls `update_value_norm` twice per batch, so the EMA decays twice and the moments double-count the batch.
- `Disco103Targets` (`disco103/learner.py`) runs the rule twice per batch, so the meta-RNN state and the advantage and TD EMAs advance twice.

`TargetPolicyLearner` and `EmaAdvantages` key dicts by module id, so they deduplicate silently.

## Suggested fix

In `validate`, reject duplicates with a clear message (for example `modules lists policy_0 more than once`), and add a test beside `test_modules_must_be_trainable`.
