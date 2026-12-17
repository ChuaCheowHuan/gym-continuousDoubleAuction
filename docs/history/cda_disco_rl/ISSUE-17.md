# cda_disco_rl#17: Target networks keep units that Continual Backprop has reset in the online network

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:45Z
- Closed: 2026-12-06T07:38:14Z
- Labels: enhancement, S4-minor, agent, req_human
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/17

## Description

## What happens

`target_policy` and `disco103` each keep an EMA copy of the module on the Learner (`TargetPolicyLearner._targets`, `Disco103Learner._d103_targets`). When cda_cbp is enabled alongside them, it wraps outermost and resets low-utility units in the online network in `apply_gradients`. It does not know about the target copies, which keep the old units' weights and only blend toward the new ones at `1 - target_coeff` (0.1) per optimiser step.

For `target_policy`, the `target_kl_cost * KL(pi_target || pi)` term therefore pulls a freshly reset unit back toward the function the reset discarded for roughly the next 10 to 20 steps. Under Disco103, the rule's targets are computed from that stale copy.

This is a design interaction, not a crash. Its size depends on how often CBP replaces units.

## Suggested fix

Either copy the reset units' weights into the target copies when CBP resets them (a hook between the two extensions), or document that the two combine with this transient effect. A test of the combination would show the size of the effect.
