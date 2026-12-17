# cda_cbp#11: GAE value pass leaks into the critic's first-step CBP statistics

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:30Z
- Closed: 2026-11-09T04:29:38Z
- Labels: bug, S3-moderate, agent
- Original: https://github.com/ChuaCheowHuan/cda_cbp/issues/11

## Description

## Problem

RLlib's `GeneralAdvantageEstimation` learner connector calls `module.compute_values(batch)` on the full train batch, on the Learner's own module, before the first minibatch. CBP's forward hooks fire on that pass too. `merge_stats` (`cda_cbp/cbp.py`) then combines it with minibatch 1, weighted by rows.

As a result, every iteration's first utility update for the critic encoder (and for a shared trunk under `vf_share_layers`) mostly measures a different, larger batch, forwarded with pre-update weights. The actor layers are not affected.

At the project default (`minibatch_size: null`), this double-weights the same rows, which is close to harmless. It matters whenever minibatches are used.

## Reproduction

Settings: `mlp`, `TEST_CFG` (minibatch 64), `metrics_only: true`, one `algo.train()`. Logging `stats["rows"]` at each `_cbp_run`:

```
(0, 'policy_0', 'encoder.critic_encoder.net.mlp.0', 194)   # 130 from GAE + 64 from the minibatch
(0, 'policy_0', 'encoder.actor_encoder.net.mlp.0', 64)
(1, 'policy_0', 'encoder.critic_encoder.net.mlp.0', 64)
```

With `lstm`, `scope: "recurrent"`, the critic sees 220 rows (160 padded GAE rows + 60). See [cda_cbp#10](ISSUE-10.md) for the padding issue.

## Suggested fix

Count only the forwards made by the training update. For example, set a flag around `_uncompiled_update` / `compute_losses`, or skip in the hook when `not torch.is_grad_enabled()`, since the GAE pass runs under no-grad. Add a test that asserts `rows` equals the minibatch size at step 0.

## Discussion

### Comment by ChuaCheowHuan, 2026-11-09T04:29:37Z

Fixed on main in ccc39b1: collection is bracketed by _uncompiled_update, so the GAE connector's compute_values forward is ignored. Covered by the collection-window test; CI run 42561904365 is green.
