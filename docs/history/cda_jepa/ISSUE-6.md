# cda_jepa#6: Multi-learner (DDP) training raises: CDAJEPALearner reads `.encoder` off the DDP wrapper

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:23Z
- Closed: 2026-11-09T04:21:59Z
- Labels: bug, S2-major, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/6

## Description

## What is wrong

`CDAJEPALearner._encoder_setting` (`cda_jepa/learner.py`, around line 280) reads

```python
_jepa_sub_encoder(getattr(self.module[module_id], "encoder", None))
```

With `num_learners > 1`, RLlib wraps each module in `TorchDDPRLModule`. `nn.Module.__getattr__` on the wrapper only finds `.module`, so this returns `None` and the method raises:

> Module 'p' produced a JEPA loss term but its encoder config carries no `aux_loss_coeff`. The term would be silently unweighted.

The forward pass still works, because DDP forwards to the unwrapped module and the stats reach `fwd_out`. Only the coefficient lookup in the loss fails. The README says "Learners: any number".

## Reproduced (unit level)

I wrapped a built JEPA module in `TorchDDPRLModule` (gloo, world size 1, Ray 2.56.1): `getattr(wrapped, "encoder", None)` is `None`, and `_encoder_setting` raises the error above. I did not run a full two-learner Algorithm.

gym-CDA's `CDAPPOTorchLearner._aux_loss_coeff` uses the same `getattr(self.module[module_id], "encoder", None)` pattern, so MoE is probably affected the same way.

## Suggested fix

Call `self.module[module_id].unwrapped()` before reading `.encoder`. Add a test that wraps a module in `TorchDDPRLModule` and computes the loss.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:21:59Z

Fixed in 4a14c46b3981ceefc9ba8210b945f2d4b2bb67ee. CDAJEPALearner unwraps RLlib's DDP wrapper before reading the encoder config.
