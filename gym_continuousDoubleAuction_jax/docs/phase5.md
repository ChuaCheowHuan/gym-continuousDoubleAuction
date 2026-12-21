# Phase 5: training, a faithful port of the league (2026-12-21)

Phase 5 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is gym-CDA's `train/`, about 15,000 lines built on RLlib and torch. The decision is a faithful port of the league (PPO, the action distribution and mask, league self-play with its champion promotion, checkpoints, the episode record) with RLlib-only machinery left out. The package has `jax` and `optax` but no neural-network library (`flax`), so the networks are plain parameter trees.

It is split, like Phase 3, into parts that each end with differential tests against the gym-CDA code or its RLlib/torch counterpart:

| Part | What | gym-CDA files | State |
| --- | --- | --- | --- |
| 5a | The policy: the default `mlp` network, the action distribution, the action mask | `model/model_handler.py`, `model/action_dist.py`, `model/action_mask.py` | **done below** |
| 5b | PPO: GAE, the clipped loss, the value loss and clip, the entropy schedule, Adam | `algorithms.py`, `model/moe_learner.py` (the loss), `config.py` | not started |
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
