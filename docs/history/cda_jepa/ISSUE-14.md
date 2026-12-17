# cda_jepa#14: Performance: Python-loop EMA and a per-forward CPU-to-device mask copy

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:58Z
- Closed: 2026-11-09T04:22:07Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/14

## Description

## Observations (by reading `cda_jepa/encoder.py`)

- `_update_target` loops over the trunk's parameters in Python on every training minibatch. `torch._foreach_lerp_(target_params, online_params, 1 - decay)` (or `_foreach_mul_` plus `_foreach_add_`) does it in one fused call.
- `sample_mask` draws on a CPU `torch.Generator`, and the result is `.to(tokens.device)` on every forward, which on GPU is a small host-to-device copy plus building `keep`/`context_idx` each step. Caching the index tensors on the device, or drawing on a device generator, avoids it.
- For cost planning: a training step runs the trunk three times (policy, masked context, EMA target), and a fourth target pass is added when `world_model` is on. This is documented and intended.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:22:06Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. The EMA step is one fused _foreach_lerp_, and non-CPU mask draws happen on-device.
