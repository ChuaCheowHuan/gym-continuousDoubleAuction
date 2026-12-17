# cda_disco_rl#26: Decide whether gym-CDA makes moe_learner._collect part of the extension contract

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:37Z
- Closed: 2026-12-06T07:38:13Z
- Labels: S4-minor, refactor, req_human
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/26

## Description

Part of [cda_disco_rl#15](ISSUE-15.md). A decision about gym-CDA's public API, so it needs the maintainer.

`policy_prediction.py` and `disco103/learner.py` import `_collect` from gym-CDA's `train/model/moe_learner.py` to throw away the MoE routing stats an extra forward pass leaves behind. It is private, so gym-CDA can rename it in a minor release and the `>=2.1,<3` pin would not catch that.

Options: gym-CDA exports it (for example `discard_moe_stats(encoder)`) and lists it in its `docs/30_extensions.md`; or this package stops calling it, if gym-CDA makes extra forward passes leave no stats. Once decided, the change here is a one-line import swap plus the note in `docs/development.md` §4.
