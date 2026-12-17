# cda_cbp#10: LSTM runs: CBP statistics count zero-padded timesteps as real activations

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:04Z
- Closed: 2026-11-09T04:29:35Z
- Labels: bug, S2-major, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/10

## Description

## Problem

For a stateful encoder, RLlib zero-pads each sequence to `max_seq_len`, and the PPO loss masks the padded rows out with `loss_mask`. The CBP forward hook does not apply that mask. `activation_stats` (`cda_cbp/cbp.py`, around lines 828-840) flattens `(B, T, n)` to rows and averages over every row, padding included. The hook that calls it is in `cda_cbp/learner.py`, around lines 256-266.

The padded rows then go into `utility`, `mean_act` (and so `f_hat`), `dead_unit_frac`, `saturated_unit_frac` and `batch_effective_rank`. What an LSTM unit outputs on a zero input with carried state says nothing about how useful it is on real data. The bias also varies with episode length relative to `max_seq_len`.

## Reproduction

Settings: `encoder_type="lstm"`, `extension_settings.cbp = {"metrics_only": true, "scope": "recurrent"}`, `TEST_CFG` from `tests/conftest.py`, one `algo.train()`. I patched in logging of `stats["rows"]` at each `_cbp_run` and of `loss_mask.sum()` in `compute_loss_for_module`:

```
('mask', 'policy_0', 60, 60)
(0, 'policy_0', 'encoder.actor_encoder.lstm', 60)
('mask', 'policy_0', 44, 60)
(1, 'policy_0', 'encoder.actor_encoder.lstm', 60)
('mask', 'policy_0', 44, 60)
(2, 'policy_0', 'encoder.actor_encoder.lstm', 60)
```

In minibatches 2 and 3, 16 of the 60 rows CBP averages are padding (27%).

Reviewed at `main` @ 6eff4da, gym-CDA `master` @ 7f35535, torch 2.13.0.

## Suggested fix

Get `batch["loss_mask"]` on the Learner, for example by stashing it in `compute_loss_for_module` or before `forward_train`. Have the hook reduce only over the rows where the mask is true (`h[mask.reshape(-1)]`). Add a regression test that checks the stats `rows` equal `loss_mask.sum()` for an LSTM run.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:35Z

Fixed on main in ccc39b1: the hook applies RLlib loss_mask to activation_stats and the rank sample, so zero-padded timesteps no longer enter the statistics. New mask tests cover it; CI run 42561904365 is green.
