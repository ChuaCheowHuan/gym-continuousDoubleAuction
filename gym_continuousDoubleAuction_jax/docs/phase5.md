# Phase 5: training, a faithful port of the league (2026-12-21)

Phase 5 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is gym-CDA's `train/`, about 15,000 lines built on RLlib and torch. The decision is a faithful port of the league (PPO, the action distribution and mask, league self-play with its champion promotion, checkpoints, the episode record) with RLlib-only machinery left out. The package has `jax` and `optax` but no neural-network library (`flax`), so the networks are plain parameter trees.

It is split, like Phase 3, into parts that each end with differential tests against the gym-CDA code or its RLlib/torch counterpart:

| Part | What | gym-CDA files | State |
| --- | --- | --- | --- |
| 5a | The policy: the default `mlp` network, the action distribution, the action mask | `model/model_handler.py`, `model/action_dist.py`, `model/action_mask.py` | **done below** |
| 5b | PPO: GAE, the clipped loss, the value loss and clip, the entropy schedule, Adam | `algorithms.py`, `model/moe_learner.py` (the loss), `config.py` | **done below** |
| 5c | Collecting experience and the update: rollouts of the batched env into per-agent trajectories, minibatches and epochs | `build.py`, `runtime.py`, `train.py` | **done below** |
| 5d | The league: the roster, which module plays each seat, champion promotion with its guards and cooldown | `callbk/league.py`, `callbk/league_based_self_play_callback.py`, `callbk/league_stats.py` | **done below** (the callback's glue is 5f) |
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

## 5c: collecting experience and the update loop

- `train/rollout.py`. A `Seating` says which module plays each seat of each environment: an index into a stack of parameter sets (trainable and frozen, one network shape) or `RANDOM`. `collect` runs a batch of environments for `n_steps` under `step_batch` (episodes that end restart at once), running every module of the stack on every observation and keeping each seat's own output, and a `reseat(key, n_envs)` hook draws the next episode's opponents (the league's, 5d). The random seat is `RandomRLModule`: every head uniform, a refused category redrawn uniformly among the allowed. The result is a `Trajectory` of `[time, env, seat, ...]`: observations, actions, log-probability and logits under the behaviour policy, value, reward, who played, whether the agent was still in the episode, and the bootstrap value and flags that cut the advantage recursion: at an episode's end the value of the terminal observation, at the end of the chunk the value of the observation it stopped at.
- `train/update.py`. `prepare` turns one seat's transitions into a PPO batch (value targets and advantages by `gae`, the advantages standardised over the reported rows, the rest flattened with a mask). `update_module` runs `num_epochs` over it in `minibatch_size` steps as RLlib's `MiniBatchCyclicIterator` cuts them (a cyclic stream: the first pass in order, a fresh shuffle at each wrap, ending when every sample is covered `num_epochs` times; padding is never drawn), as one `lax.scan`, then adapts the KL coefficient to the last minibatch's KL and sets the entropy coefficient for the next update from the steps sampled so far (RLlib applies the value of the previous update, so it is carried).
- `train/trainer.py`. `init` and `iteration`: collect `ceil(train_batch_size / num_envs)` steps from `num_envs` environments (`tunable_constants.json` -> `jax_train`), then update every trainable module in its seat. `minibatch_size: null` resolves to RLlib's 128 (`jax_ppo.minibatch_size`).

Not in 5c: the league's opponent draw and promotion (5d), checkpoints (5e), the run driver (5f). Differences are entry 50 of the [register](parity_divergences.md).

### How 5c is checked

`test/test_rollout.py`, on a batch of six 6-step environments for 14 steps (so episodes end inside the rollout), three parameter sets and a random seat: the stored logits, values and log-probabilities are what the policies give on the stored observations; **replaying the stored actions through the environment with the same keys** gives the stored rewards, flags, `reported` and `done`, and a step that ends an episode carries the value of the terminal observation, the last row that of the final observation; the flags cut where an episode ends; the value targets of collected episodes equal RLlib's `compute_value_targets` episode by episode; a seat's batch is that seat's transitions with the padding masked and the advantages standardised over the valid rows; the random baseline's categories follow the `RandomRLModule` rule (1/9 + (4/9)/5 each of five allowed, none of the refused) and every other head is uniform; the reseat hook changes opponents only where an episode ended. The minibatch stream has RLlib's length for four batch and minibatch sizes (including one smaller than a minibatch), starts in order, covers every sample in each window of one epoch, and never draws padding. The update loop takes the right number of optimizer steps, ignores what the padding holds, adapts the KL coefficient both ways, follows the entropy schedule, and lowers the value loss of a fixed batch; an iteration is deterministic in its key, counts its steps and plays the frozen modules.

Planted bugs, one at a time (measured): 24 of 24 failed the tests (four survived the first tests: the last row's bootstrap, the KL hook, masked standardisation and the seat's batch, and each got a case).

On a GPU the whole iteration jits: the smoke run is 32-step episodes, 8 environments, two trained modules and a random seat.

## 5d: the league

`train/callbk/league.py`, `league_stats.py`, `train/policy/policy_handler.py` and `train/returns.py` mirror gym-CDA's files of the same names.

- **`League`** is gym-CDA's class, decision for decision: the champion check (`assess`: NaN and `None` returns are idle modules and leave the threshold alone, the threshold is `mean + std_dev_multiplier x std` over the pooled returns or, under `excluding_baselines`, over the non-baseline ones with a fallback to pooled while that set is too small to be cleared; the does-it-trade guard refuses a candidate that clears the bar by having stopped trading, and does not block on missing trade counts; the cooldown between champions), `create_snapshot` (the id is spent even when the snapshot fails, the pool and the store are rolled back), eviction after a successful snapshot (make before break), `remove_oldest`, `state` (the JSON sidecar) and `restore` (the sidecar wins over the object, the modules actually present win over both, the id counter never goes back), and the opponent draw's weights (`pool_weights`: champions `champion_weight`, baselines `original_opponent_weight`, uniform when every weight is 0). Its settings are `train_config.json` -> `league_self_play`.
- **`ChampionStore`** replaces the RLlib modules gym-CDA's league adds to and removes from an `Algorithm`: `max_champions` fixed slots of frozen parameters (a free slot holds zeros and is never drawn). The rollout plays the trainable modules, then the slots, so the stack never changes shape.
- **The draw** (`pool_arrays`, `make_reseat`): the pool as fixed-size arrays (module index, probability) that go into the jitted iteration as arguments, so a promotion or an eviction changes values and not shapes, and nothing recompiles; each non-trainable seat of a restarting environment draws independently from it, the trainable seats stay.

Not in 5d: the RLlib callback that reads an iteration's result and calls the league (`on_train_result`, `on_episode_*`: the activity tally, the NAV audit and the recorder hook), which is the run driver's, 5f; unpickling a league saved before gym-CDA's issue #253 (`from_flat`). Differences are entry 51 of the [register](parity_divergences.md).

### How 5d is checked

`test/test_league.py` drives gym-CDA's real `League` (through a fake `Algorithm` that records the modules it is asked to add and remove, and can be made to fail) and the JAX league (through a `ChampionStore`) with the same random sequences of iterations, in three settings (both promotion references, a weight of 0, cooldowns of 0 to 3, eviction at 1, 2 and 3 champions, trade-count guards), 160 iterations each over two seeds: returns with NaN and `None`, trade counts missing or NaN, a spread of zero, snapshots that fail. After every iteration the assessment, the champion history, the pool, the counters, the sidecar and the modules held must be equal. `restore` is compared on 60 random sidecars and present-module lists against leagues that disagree with them; the league statistics and the return rule on random inputs; the weights against 12,000 draws of gym-CDA's mapping function; and the draw in the rollout against the weights. A promoted champion then plays through the trainer: it is the module as it was when snapshotted however the source trains on, the free slot is never drawn.

Planted bugs, one at a time (measured): 23 of 24 failed the tests; the survivor evicts before the snapshot, which does nothing here because eviction only runs above the limit (an equivalent mutant). Three survived the first tests (an exact tie with the threshold, a failing snapshot into a full league, a freed slot's contents) and each got a case.
