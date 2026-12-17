# cda_disco_rl#13: validate raises a bare TypeError for wrongly typed numbers, and its "not built" check is dead code

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:20Z
- Closed: 2026-11-09T04:20:57Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/13

## Description

## What happens

1. The range checks in `cda_discorl/config.py` (`_in_unit_interval`, `_positive`, `_non_negative`, lines 84 to 96) compare values without checking their type first. A string gives Python's error, not the package's own message. Reproduced:

   ```python
   config.validate({**config.DEFAULTS, "target_coeff": "0.9"}, cfg)
   # TypeError: '<=' not supported between instances of 'float' and 'str'
   ```

   Every other mistake gets `extension_settings['discorl']: ...`. A bool also passes as a number (`disco103_reward_scale: true` is accepted as 1), and `inf` passes the non-negative checks.

2. `BUILT = frozenset(COMPONENTS)` (line 66), so the `unbuilt` check in `validate` can never trigger. Only the monkeypatched test exercises it.

## Suggested fix

Check `isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)` before the range checks, raising through `_fail`. Keep `BUILT` as an extension point if it is wanted, but say so in a comment, or remove the check.
