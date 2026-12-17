# cda_disco_rl#28: Decide how target copies should follow Continual Backprop resets

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:44Z
- Closed: 2026-12-06T07:38:14Z
- Labels: enhancement, S4-minor, req_human
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/28

## Description

Part of [cda_disco_rl#17](ISSUE-17.md). A design decision across two extensions, so it needs a person. Inform it with the measurement sub-issue.

Options:

1. Add a reset hook between the extensions, so CBP copies a replaced unit's new weights into `target_policy`'s and `disco103`'s target copies. That needs a contract change in gym-CDA or cda_cbp.
2. Accept the transient pull-back toward the old function, and document the combination in `docs/components.md`.
3. Refuse the combination in `validate`.
