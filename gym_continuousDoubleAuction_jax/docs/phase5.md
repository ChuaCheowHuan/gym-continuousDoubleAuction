# Phase 5: training, a faithful port of the league (2026-12-21)

Phase 5 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is gym-CDA's `train/`, about 15,000 lines built on RLlib and torch. The decision is a faithful port of the league (PPO, the action distribution and mask, league self-play with its champion promotion, checkpoints, the episode record) with RLlib-only machinery left out. The package has `jax` and `optax` but no neural-network library (`flax`), so the networks are plain parameter trees.

It is split, like Phase 3, into parts that each end with differential tests against the gym-CDA code or its RLlib/torch counterpart:

| Part | What | gym-CDA files | State |
| --- | --- | --- | --- |
| 5a | The policy: the default `mlp` network, the action distribution, the action mask | `model/model_handler.py`, `model/action_dist.py`, `model/action_mask.py` | **done below** |
| 5b | PPO: GAE, the clipped loss, the value loss and clip, the entropy schedule, Adam | `algorithms.py`, `model/moe_learner.py` (the loss), `config.py` | **done below** |
| 5c | Collecting experience and the update: rollouts of the batched env into per-agent trajectories, minibatches and epochs | `build.py`, `runtime.py`, `train.py` | not started |
| 5d | The league: the roster, which module plays each seat, champion promotion with its guards and cooldown | `callbk/league.py`, `callbk/league_based_self_play_callback.py`, `callbk/league_stats.py` | not started |
| 5e | Checkpoints with the layout stamp, and the episode-record writer | `checkpoint.py`, `episode_record.py` | not started |
| 5f | The run driver, evaluation, the activity and NAV-audit metrics | `cli.py`, `evaluate.py`, `callbk/activity.py`, `callbk/nav_audit.py`, `progress.py` | not started |
| not ported | The other encoders (`lstm`, `transformer`, `moe`, `jepa`...), the other algorithms (`appo`, `impala`, `sac`), extensions, pretraining, `compare`, `export`, `performance`, `run_lock` | the rest of `train/` | RLlib-only or optional: only on request (plan section 8) |

## 5a: the policy

`train/model/` has three files mirroring gym-CDA's:

- `model_handler.py`: the default `mlp` module RLlib builds from `DefaultModelConfig`: an actor encoder and a critic encoder (separate MLPs of `fcnet_hiddens` with `fcnet_activation`, or one shared trunk under `vf_share_layers`), a linear policy head to the flat action logits (29: `category` 9, `order_slot` 5, `price` 10, `price_offset` 3, and the size head's mean and log standard deviation), a linear value head. `model_config` reads `train_config.json` -> `ppo`; `init` starts every layer as torch's `nn.Linear` does; `forward`, `logits`, `value`, `act` (a sample, or the mode, with its log-probability and the value); `from_torch` copies a gym-CDA module's weights in. Parameters are a pytree of `{"w": [in, out], "b": [out]}`.
- `action_mask.py`: adds `-1e9` to the category logits whose entry in the observation's mask is 0. The mask is the last `category_n` entries of the observation and the category logits the first `category_n` of the output, which is what gym-CDA derives from the layout.
- `action_dist.py`: the Dict distribution RLlib builds: four categoricals and a diagonal Gaussian over the size, the log-probability and the entropy summed over heads, the size left unclipped (the env clips it). `sample`, `mode`, `logp`, `entropy` on any batch shape.

Not in 5a: the other encoders (not ported), the losses and the optimizer (5b). Differences are entry 48 of the [register](parity_divergences.md).

### How 5a is checked

`test/test_policy.py` builds gym-CDA's real module for the env's spaces (with `vf_share_layers` both ways), copies its weights, and on 104 real observations from random play (with real masks that refuse categories) compares the masked logits and the value to 1e-4 and the log-probability and entropy of actions RLlib's own distribution sampled; the same with random weights and random observations; the mask and logit slices equal gym-CDA's derivation; sampling never draws a masked category and follows the softmax (20,000 draws), the size head's mean and standard deviation, and every code of every head; `act`'s mode and sample; a new network has torch's shapes and starts uniform in +/- 1/sqrt(fan_in); the config is read and a bad activation refused.

Planted bugs, one at a time (measured): 18 of 18 failed the tests (two survived the first tests, the size head's standard deviation and mode, which a freshly initialised head cannot tell apart, and each got a case).

## 5b: PPO

`train/gae.py` and `train/ppo.py`, plus `kl` in `train/model/action_dist.py`:

- **GAE** (`gae.value_targets`): the backward recursion over the time axis, as RLlib's `compute_value_targets`: a terminated step does not bootstrap, a truncated one bootstraps from `next_values` (the value of the state after it: the next row inside a chunk, the value of the observation the chunk stopped at at its end) and neither carries the recursion across. `gae.standardize` is the connector's `(a - mean) / max(1e-4, std)`, optionally over a mask.
- **The loss** (`ppo.loss`): the mean of minus the clipped surrogate, plus `vf_loss_coeff` times the squared value error clipped at `vf_clip_param`, minus `entropy_coeff` times the entropy; plus `kl_coeff` times the mean KL from the behaviour policy (its stored logits) to the current. A `mask` takes the mean over valid samples. It returns the metrics RLlib logs (policy loss, value loss clipped and not, entropy, KL, explained variance).
- **Schedules**: `entropy_coeff_at` (linear in environment steps from `entropy_coeff` to `entropy_coeff_final` over `entropy_decay_iters` iterations of `train_batch_size`, then held; RLlib applies the value as of the previous update, which the driver in 5c reproduces) and `adapt_kl_coeff` (x1.5 above twice `kl_target`, x0.5 below half).
- **The optimizer** (`ppo.optimizer`): `optax` Adam arranged as `torch.optim.Adam` runs: weight decay added to the gradient, the betas of the `optimizer` group, `eps` outside the root; optionally clipped by global norm. `train_step` is one minibatch step.
- **Settings**: `ppo.from_config` reads `train_config.json` -> `ppo` and `optimizer` as gym-CDA's `TrainConfig` does; the settings gym-CDA leaves at RLlib's `PPOConfig` defaults (`clip_param` 0.3, `vf_clip_param` 10, `vf_loss_coeff` 1, the adaptive KL penalty from 0.2 toward 0.01, the advantage floor, Adam's `eps`, no gradient clipping) are `tunable_constants.json` -> `jax_ppo`, and a test holds them equal to RLlib's defaults.

Not in 5b: the minibatch and epoch loop and the rollouts (5c), the other algorithms (not ported). Differences are entry 49 of the [register](parity_divergences.md).

### How 5b is checked

`test/test_ppo.py` builds a real `CDAPPOTorchLearner` for the env's spaces and calls its `compute_loss_for_module` as the oracle, on 104 real observations with real masks, behaviour logits that differ from the current ones (so the ratio and the KL are not trivial), and value targets past the clip: the loss and every gradient equal torch's (the gradient of the whole network, mapped into the JAX layout); six training steps (RLlib's loss, `torch.optim.Adam` with betas (0.9, 0.99) and weight decay 0.01, against `train_step`) leave the parameters equal; a mask equals the subset; the KL term equals `kl_coeff x mean_kl`. GAE equals RLlib's `compute_value_targets` on 40 random episodes that terminate or are cut off, does not carry across chunks (a concatenation equals the chunks one by one), and handles a batch axis; standardisation equals the connector's, with a floor and a mask. The entropy schedule equals RLlib's `Scheduler` and the gym-CDA `TrainConfig.entropy_setting`, and the KL coefficient equals the learner's `_update_module_kl_coeff`, for a range of KLs.

Planted bugs, one at a time (measured): 24 of 24 failed the tests (two survived the first tests, GAE carrying across a cut and the advantage floor, and each got a case).
