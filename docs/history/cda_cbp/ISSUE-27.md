# cda_cbp#27: MoE experts: batch_effective_rank is measured on the last top-k slot only, while the other stats merge every call

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T10:59:05Z
- Closed: 2026-11-09T04:29:56Z
- Labels: bug, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/27

## Description

## Problem

`CBPLearnerMixin._cbp_hook` (`cda_cbp/learner.py`) merges the per-unit statistics of every call a layer makes in one step (`merge_stats`, gym-CDA R-14, #184), but the effective-rank sample is overwritten on each call:

```python
self._cbp_activations[key] = sample[:_RANK_SAMPLE_ROWS].clone()
```

So a layer that runs more than once per step (each `moe_transformer` expert runs once per top-k slot; the JEPA trunk runs on the masked and the full input) has `cbp_batch_effective_rank` computed on its last call only. That is the same partial, order-dependent view R-14 fixed for the utility.

## Reproduction

`moe_transformer`, one `forward_train` on 32 sampled observations, hooks registered as the Learner does, `metrics_every_n_updates: 1`:

```
encoder.actor_encoder.blocks.0.ff.experts.1.0 calls 2 stats rows 527 rank sample rows 428
encoder.actor_encoder.blocks.0.ff.experts.2.0 calls 2 stats rows 1810 rank sample rows 648
encoder.actor_encoder.blocks.0.ff.experts.3.0 calls 2 stats rows 1219 rank sample rows 611
```

Expert 2's utility is over 1,810 rows; its rank is over the 648 rows of the second slot.

Reviewed at `main` @ 6eff4da, gym-CDA 2.3.0, torch 2.13.0.

## Suggested fix

Append to the sample within a step (`torch.cat`, then keep at most `_RANK_SAMPLE_ROWS` rows, for example a strided subset so both calls are represented). Add a test beside `TestAUnitIsJudgedOnEveryCallOfTheStep` (`tests/test_cbp.py`) that two calls give a sample with rows from both.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:55Z

Fixed on main in ccc39b1: rank samples merge every call in a step (capped at 1024 rows) instead of keeping only the last call. New two-call tests cover it.
