# cda_disco_rl#14: ema_update_ pairs target and online parameters with a non-strict zip

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:25Z
- Closed: 2026-11-09T05:35:14Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/14

## Description

## What happens

`ema_update_` (`cda_discorl/upstream.py`, line 106) does:

```python
for t, p in zip(target.parameters(), online.parameters()):
    t.mul_(coeff).add_(p.detach(), alpha=1.0 - coeff)
```

If the two modules ever stop matching, for example after a head is added to the online module, the `zip` truncates silently or pairs the wrong tensors. Today they match because the target is a `deepcopy` made in `build()`, so this is a robustness issue, not a live bug.

Buffers are not blended either. All buffers in gym-CDA's encoders today are static (`time_idx`, `level_idx`) and the `value_norm` buffers are not read from the target, so this is also fine at present.

## Suggested fix

Iterate `zip(target.named_parameters(), online.named_parameters(), strict=True)` and assert the names match. The cost is negligible and any mismatch fails loudly. ruff's B905 flags the same line.
