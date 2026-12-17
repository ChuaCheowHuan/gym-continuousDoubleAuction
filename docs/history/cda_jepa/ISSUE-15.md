# cda_jepa#15: Stale docstrings and references to gym-CDA docs that are not in this repo

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:48:02Z
- Closed: 2026-11-08T11:54:16Z
- Labels: documentation, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/15

## Description

## Findings (by reading)

- The `_ActionEmbed` docstring says "the three discrete components ... and the two `Box` ones". The code has four discrete components (`category`, `order_slot`, `price`, `price_offset`) and one Box (`size`).
- `cda_jepa/encoder.py` cites `docs/22 2.2`, `docs/29 S2-9`, `jepa_learner._jepa_sub_encoder` and `train.py`. These are gym-CDA paths or old names that do not exist in this repo. The learner docstring cites `moe_learner` without saying it is gym-CDA's.
- The S2-9 comment in `_jepa_loss` (about 25 lines) is a history log. It would read better as a short "why the online side, not the target" note that links to gym-CDA's `docs/29_fixed_issues.md`.
