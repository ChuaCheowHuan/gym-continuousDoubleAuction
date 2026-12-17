# cda_jepa#16: Security hygiene: pretrained rl_module/ is pickle-based; CI workflow has no permissions block

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:48:06Z
- Closed: 2026-11-09T04:21:50Z
- Labels: documentation, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/16

## Description

## Findings (by reading)

- `load_state` uses `torch.load(..., weights_only=True)`, which is good. However, the `rl_module/` directory that a run loads through `RLModuleSpec.load_state_path` is an RLlib checkpoint that can unpickle objects, so `pretrained_path` must be trusted input. `docs/pretraining.md` should say not to load pretrained directories from untrusted sources.
- `.github/workflows/cda_jepa.yml` has no `permissions:` block, so the job gets the repository's default token scope. Adding `permissions: contents: read` limits it. The actions are pinned by tag (`@v4`, `@v5`) rather than by commit SHA.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:49Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. The workflow is read-only, actions are SHA-pinned with Dependabot updates, and the trusted-checkpoint warning is documented ([cda_jepa#20](ISSUE-20.md), [cda_jepa#21](ISSUE-21.md)).
