# cda_disco_rl#18: Performance: unjitted Disco103 meta-net, per-call JAX work in value_norm, extra forward pass in policy_prediction

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:52Z
- Closed: 2026-11-09T05:35:10Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/18

## Description

## What happens

1. **Disco103 meta-network runs eagerly.** `Bridge._unroll` (`cda_discorl/disco103/bridge.py`, line 95) is not jitted, because a tracer fails the meta-net's `isinstance(logits, chex.Array)` check. `docs/findings.md` reports Disco103 runs taking about 4x as long as PPO. Eager JAX dispatch over the whole LSTM unroll is likely a large part of that.
2. **`value_norm` redoes JAX work on every `compute_values` call.** `ValueNormModule.compute_values` (`cda_discorl/value_norm.py`, line 105) calls `value_norm_stats()`, which builds a new `EmaMoments` and `MovingAverage` and runs two JAX `normalize` calls each time. That runs on every GAE pass, every minibatch's loss, and every `EmaAdvantages` pass. The moments change only once per batch.
3. **`policy_prediction` adds a forward pass per minibatch.** `PolicyPredictionLearner._policy_value_loss` runs `module._forward` on `NEXT_OBS` for every minibatch of every epoch. Disco103 instead computes next-step logits once per batch in the connector.

## Suggested fix

1. Try jitting with chex's type assertions disabled, or jit only the value-utility part, and measure the gain.
2. Cache `(mean, std)` on the module and refresh it only in `update_value_norm` and `set_state`.
3. Optionally compute the next-step logits once per batch in a connector, as Disco103 does. They would then be a pre-update target, matching how DiscoRL computes it.
