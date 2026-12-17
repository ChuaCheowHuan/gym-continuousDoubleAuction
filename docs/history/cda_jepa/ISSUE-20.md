# cda_jepa#20: Document that pretrained_encoder_path must be trusted, and give CI a read-only token

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:55:42Z
- Closed: 2026-11-09T04:21:45Z
- Labels: documentation, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/20

## Description

Part of [cda_jepa#16](ISSUE-16.md).

- `docs/pretraining.md`: say that `rl_module/` is an RLlib checkpoint that can unpickle objects, so only load pretrained directories you made or trust.
- `.github/workflows/cda_jepa.yml`: add `permissions: contents: read`.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:45Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. The trusted-checkpoint warning is in docs/pretraining.md and the CI workflow now has permissions: contents: read.
