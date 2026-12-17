# cda_cbp#29: Remove the dead "CBP twice" check: no supported gym-CDA has cbp_enabled

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:18Z
- Closed: 2026-11-09T04:30:01Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/29

## Description

## Problem

`config.validate` (`cda_cbp/config.py`) refuses a run that also sets gym-CDA's `cbp_enabled` or `cbp_metrics_only`, "while gym-CDA still has them". gym-CDA removed built-in CBP in 9cee634 (2026-10-21), before 2.1.0 (2026-10-22), and `pyproject.toml` requires `>=2.1`. So no supported gym-CDA has those fields and the branch can never run:

```
'cbp_enabled' in TrainConfig.__dataclass_fields__     -> False
TrainConfig(extensions_enabled=['cbp'], cbp_enabled=True)
  -> TypeError: TrainConfig.__init__() got an unexpected keyword argument 'cbp_enabled'
```

Its test, `test_enabling_both_this_and_the_builtin_is_refused`, always skipped ("this gym-CDA has no built-in CBP"); it was removed in the test tidy-up PR.

## Suggested fix

Delete the `cbp_enabled`/`cbp_metrics_only` check and that paragraph of the docstring. Keep `_as_config`'s legacy-group reader: that path is for old checkpoints and is still live.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:30:00Z

Removed on main in ccc39b1: validate no longer checks cbp_enabled/cbp_metrics_only, which no supported gym-CDA has.
