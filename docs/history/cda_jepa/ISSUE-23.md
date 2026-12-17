# cda_jepa#23: Decide whether to keep supporting gym-CDA 2.2 or raise the floor to 2.3

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:56:05Z
- Closed: 2026-12-06T07:38:19Z
- Labels: S3-moderate, req_human
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/23

## Description

Part of [cda_jepa#10](ISSUE-10.md). A support-policy decision.

`pyproject.toml` allows `gym_continuousDoubleAuction>=2.2,<3`, but CI tests only `master`, so the 2.2 path (`GYM_CDA_HAS_JEPA`, the `_jepa_ext` fixture, "gym-CDA's own `jepa` wins") never runs. gym-CDA has tags `v2.2.0` and `v2.3.0`.

1. **Keep 2.2**: an agent adds a CI matrix entry with `GYM_CDA_REF=v2.2.0`.
2. **Raise the floor to 2.3**: an agent changes the pin and removes the 2.2-only code paths (`GYM_CDA_HAS_JEPA`, `_jepa_ext`, `register_encoder`'s fixture use, the "Against gym-CDA 2.2" section of `docs/development.md`).

**Decision needed:** 1 or 2.
