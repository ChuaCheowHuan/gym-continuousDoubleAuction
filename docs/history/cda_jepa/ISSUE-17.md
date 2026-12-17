# cda_jepa#17: Correct the comments and docs that call the variance hinge "inactive on a healthy encoder"

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:55:26Z
- Closed: 2026-11-08T11:54:17Z
- Labels: documentation, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/17

## Description

Part of [cda_jepa#7](ISSUE-7.md). Whatever the decision on the target, the current text is wrong today and should say what the code does.

- `cda_jepa/encoder.py`: the `VARIANCE_TARGET` comment and the comment above `variance_penalty`.
- `docs/settings.md` (collapse note) and `docs/metrics.md` (`jepa_latent_std` "near 1").

State that, for layer-normed rows, the mean per-dimension std is at most about 1, so the hinge stays slightly active and pushes the batch mean of predictions toward zero.
