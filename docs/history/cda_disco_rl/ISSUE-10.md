# cda_disco_rl#10: Disco103 drops PPO's KL penalty on the continuous size component

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:02Z
- Closed: 2026-11-09T04:20:57Z
- Labels: bug, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/10

## Description

## What happens

With `disco103` on, `_d103_size_and_critic_loss` (`cda_discorl/disco103/learner.py`, around line 275) rebuilds PPO's loss for the continuous `size` component by hand: clipped surrogate, entropy and the critic. It leaves out PPO's KL penalty.

gym-CDA does not set `use_kl_loss`, so Ray's default applies. Checked on Ray 2.56.1:

```python
>>> c = PPOConfig(); c.use_kl_loss, c.kl_coeff
(True, 0.2)
```

So plain PPO trains `size` with `+ kl_coeff * KL(prev || curr)` and an adaptive coefficient. The Disco103 arm trains `size` without it. Ray's `after_gradient_based_update` skips the coefficient update when the KL metric is missing, so nothing fails. The term is just gone.

## Why it matters

The findings compare Disco103 against plain PPO. The `size` head is meant to "keep PPO's clipped surrogate and entropy bonus", so it is not trained the way plain PPO trains it, and that confounds the comparison.

## Suggested fix

When `config.use_kl_loss` is set, add `curr_kl_coeffs_per_module[module_id] * mean(KL(prev_size || curr_size))` for the non-discrete components. Also log `LEARNER_RESULTS_KL_KEY` so Ray's adaptive coefficient keeps working. Alternatively, document that the Disco103 arm runs without the KL term.
