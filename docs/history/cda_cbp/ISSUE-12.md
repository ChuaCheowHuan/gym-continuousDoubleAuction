# cda_cbp#12: Settings are not type-checked; "metrics_only": "false" silently turns replacement off

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:36Z
- Closed: 2026-11-09T04:29:40Z
- Labels: bug, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/12

## Description

## Problem

`config.validate` only builds `CBPConfig`, and `CBPConfig.__post_init__` (`cda_cbp/cbp.py`) checks ranges and enum values but not types.

## Reproduction

Each case below is `validate({**DEFAULTS, **case}, cfg)` with `num_learners=0`:

| Setting | Result |
|---|---|
| `{"metrics_only": "false"}` | accepted. A non-empty string is truthy, so the run is metrics-only and **replaces nothing, with no error** |
| `{"reset_optimizer_state": "no"}` | accepted, and treated as true |
| `{"replacement_rate": "1e-4"}` | bare `TypeError: '<' not supported between instances of 'str' and 'float'` |
| `{"metrics_every_n_updates": 0}` (or negative) | accepted, and silently treated as 1 (`max(1, ...)` in `learner.py`) |
| `{"dead_unit_threshold": -1}` | accepted |
| `{"compensate_mean": true, "scope": "recurrent"}` | accepted, but `RecurrentLayer` ignores `compensate_mean` (the early return in `_reinitialise`). `docs/settings.md` says "feed-forward layers only", and the run is not told |

## Suggested fix

- In `__post_init__`, check types with `isinstance`: `bool` for `metrics_only`, `reset_optimizer_state` and `compensate_mean`; a real number for the rates and thresholds; `int` (not `bool`) for `maturity_threshold` and `metrics_every_n_updates`.
- Require `metrics_every_n_updates >= 1` and `dead_unit_threshold >= 0`.
- Warn or refuse when `compensate_mean` is set with `scope: "recurrent"`. The feed-forward layers still honour it under that scope, so a warning may be the better choice.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:40Z

Fixed on main in ccc39b1: CBPConfig checks types and ranges, requires metrics_every_n_updates >= 1 and dead_unit_threshold >= 0, and warns for compensate_mean with recurrent scope. Tests cover the cases in the issue.
