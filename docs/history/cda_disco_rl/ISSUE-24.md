# cda_disco_rl#24: Stop reading Ray's private _original_struct in Disco103's size loss

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:28Z
- Closed: 2026-11-09T05:35:12Z
- Labels: S4-minor, refactor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/24

## Description

Part of [cda_disco_rl#15](ISSUE-15.md).

`_d103_size_and_critic_loss` (`cda_discorl/disco103/learner.py`) iterates `curr._original_struct` and `prev._original_struct` on `TorchMultiDistribution` to get the `size` component's distribution. That attribute is private to Ray.

Fix: build each non-discrete component's distribution from its own slice of `ACTION_DIST_INPUTS` (the offsets `discrete_slices` already computes, with a Box taking `2 * prod(shape)` inputs). Keep the existing real-run test (`test_the_continuous_component_keeps_ppo`) passing, and add a unit test that the rebuilt `size` log-prob equals the multi-distribution's.
