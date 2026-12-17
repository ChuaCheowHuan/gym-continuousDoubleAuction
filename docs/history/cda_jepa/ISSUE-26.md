# cda_jepa#26: The eval-determinism test cannot fail: forward_train runs in train mode and dropout is 0

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-08T11:27:49Z
- Closed: 2026-11-08T11:54:17Z
- Labels: test-gap, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_jepa/issues/26

## Description

## What is wrong (reproduced)

`test_eval_forward_is_deterministic` calls `module.eval()` and then `forward_train` twice. RLlib puts the module back in train mode for `forward_train` (`module.training` is `True` afterwards), and the default `dropout` is 0, so nothing stochastic is on and the test passes whatever the rollout path does.

With `dropout: 0.1`, the same test fails for this encoder **and for gym-CDA's `transformer`**: `forward_train` is not deterministic, while `forward_inference` and `forward_exploration` are. So the test checks the wrong method with the one setting under which it cannot fail.

## Fix

Test the rollout methods (`forward_inference`, `forward_exploration`) with dropout on. gym-CDA's encoder contract test in `test_encoder_architectures.py` probably has the same shape and is worth checking there.
