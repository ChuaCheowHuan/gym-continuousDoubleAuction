# 32. The Algorithm Menu: PPO, APPO, IMPALA and SAC

> **Deprecated.** This document describes the RLlib implementation, which moved to `deprecated/` ([MOVED.md](../MOVED.md)). The menu is RLlib's (PPO, APPO, IMPALA, SAC). The JAX implementation trains PPO only. The current gym-CDA is the JAX implementation: see its [documentation map](../../gym_continuousDoubleAuction_jax/docs/map.md).

The league trained with PPO only: `train/build.py` built a `PPOConfig` whatever the config said.
The `algorithm` key makes the learning algorithm a choice, so a comparison of algorithms (cda_rsi
Phase 3) changes one key and nothing else. The default is `"ppo"`, which builds exactly the
config, Learner and modules every run built before. The code is
[`train/algorithms.py`](../gym_continuousDoubleAuction/train/algorithms.py) and
[`train/model/vtrace_learner.py`](../gym_continuousDoubleAuction/train/model/vtrace_learner.py) and
[`train/model/sac_learner.py`](../gym_continuousDoubleAuction/train/model/sac_learner.py),
the tests [`test_algorithms.py`](../gym_continuousDoubleAuction/test/test_algorithms.py),
[`test_sac.py`](../gym_continuousDoubleAuction/test/test_sac.py),
[`integration/test_algorithms_wiring.py`](../gym_continuousDoubleAuction/test/integration/test_algorithms_wiring.py) and
[`integration/test_sac_wiring.py`](../gym_continuousDoubleAuction/test/integration/test_sac_wiring.py).

## 1. The menu

| `algorithm` | RLlib config | Learner | Trainable module | What it is |
|---|---|---|---|---|
| `"ppo"` (default) | `PPOConfig` | `CDAPPOTorchLearner` | `CDAPPOTorchRLModule` | Clipped surrogate, GAE, several epochs over each batch |
| `"appo"` | `APPOConfig` | `CDAAPPOTorchLearner` | `CDAAPPOTorchRLModule` | Asynchronous PPO: V-trace off-policy correction, a target network, and a circular buffer that trains on each batch more than once |
| `"impala"` | `IMPALAConfig` | `CDAIMPALATorchLearner` | `CDAPPOTorchRLModule` | V-trace actor-critic, one pass per batch |
| `"sac"` | `CDASACConfig` | `CDASACTorchLearner` | `CDASACTorchRLModule` | Hybrid-action Soft Actor-Critic: a replay buffer, twin critics, a learned entropy temperature (§6) |

APPO reuses recent data: its circular buffer keeps `circular_buffer_num_batches` batches and
trains on each `circular_buffer_iterations_per_batch` times, while the policy that sampled them
falls behind, and V-trace corrects for the gap. Raising both reuses older data. SAC is the fully
off-policy entry, with a replay buffer of past episodes (§6).

PPO, APPO and IMPALA keep everything gym-CDA adds to PPO; SAC keeps the action mask and the
league, and differs as §6 says:

- **The action mask.** The category logits are masked on every forward pass. Under APPO the
  target network's logits are masked too (`CDAAPPOTorchRLModule.forward_target`): V-trace reads
  the target's log-probabilities, and an unmasked target puts probability on actions the sampler
  could never take.
- **The MoE load-balancing term and the loss seam.** `moe_learner.CDALossMixin` sits ahead of
  each algorithm's torch Learner and adds the term to that algorithm's loss. Its
  `_policy_value_loss` is the algorithm's own loss, so tuned Adam and extensions compose over
  every Learner the same way ([30](30_extensions.md) §4).
- **The league, the NAV audit, checkpoints and every env setting.** Nothing in the callback
  depends on the algorithm.

## 2. Settings

```json
"algorithm": "appo",
"algorithm_settings": {"appo": {"circular_buffer_num_batches": 32, "circular_buffer_iterations_per_batch": 4}}
```

`algorithm_settings[<name>]` is passed to that algorithm's `.training()`. Absent keys and nulls
mean RLlib's default for it. Each block is checked when the `TrainConfig` is built, the
unselected ones too:

- a key the algorithm's `.training()` does not accept is refused (read from RLlib's signatures
  through the config class's MRO, so nothing here lists them);
- a key gym-CDA already sets from another group is refused, so each value has one source:
  `lr`, `gamma`, `entropy_coeff`, the batch size and the Learner for every algorithm, and
  `num_epochs`, `lambda_` and `minibatch_size` for PPO, which take them from the `ppo` group.

The `ppo` group's `num_epochs`, `lambda_` and `minibatch_size` apply to PPO only. APPO and
IMPALA default to one pass per batch (`num_epochs` 1) and set their own in their block.
`lr`, `gamma`, the entropy schedule and `num_episodes_per_iter` apply to every algorithm (SAC
takes no entropy schedule; §6), so a comparison at equal env steps changes `algorithm` alone.
One key is not a `.training()` argument: `rollout_fragment_length`, accepted in any block and
passed to `.env_runners()`. The `lr` was tuned for PPO; a fair
comparison tunes each algorithm's settings with the same budget (cda_rsi Phase 3).

## 3. What is refused

- **An encoder with its own Learner** (`jepa`) trains under PPO only: its Learner subclasses
  `CDAPPOTorchLearner`. An encoder that names its own module class is refused under APPO, which
  needs the target networks.
- **An extension** runs under the algorithms its `Extension.algorithms` lists, `("ppo",)` unless
  it says otherwise ([30](30_extensions.md) §1). An extension written before the menu assumed
  PPO's loss and batch columns (cda-discorl replaces PPO's loss), so enabling one under APPO is
  refused when the config is built rather than failing, or training wrongly, inside the Learner.
- **A resume under another algorithm.** `algorithm` is unrestorable: `Algorithm.from_checkpoint`
  rebuilds the checkpoint's own algorithm, so a resume that named another one would keep the old
  one with nothing saying so. The restore check reads the algorithm from the checkpoint's config
  class; every checkpoint written before the menu reads as `ppo`.

## 4. Mixing algorithms in one market

One run trains with one algorithm. A module trained under APPO or IMPALA has the same
observation and action spaces as a PPO one and loads with `probe.features.load_module` like any
other, so frozen snapshots from runs with different algorithms can play in one market as
inference-only opponents. cda_rsi's `rsi_curriculum` extension does that for its population
(cda_rsi `docs/phase3.md`).

## 5. Starting from saved weights: `init_weights_from`

`init_weights_from` maps a trainable module id to a saved RLModule directory (a checkpoint's
`learner_group/learner/rl_module/<id>`), and a fresh run's module starts from it instead of a
random initialisation. Population-based training needs this: when a lineage takes a better
lineage's weights under new settings, a resume cannot do it, because the checkpoint's own config
wins (§3).

- The whole state is loaded, so the source must be the same module class: the same algorithm,
  encoder and settings. One that does not fit raises when the run is built.
- The weights go into the Learner, then to every EnvRunner without a weights sequence number,
  the route the league uses for a champion, so sampling starts with them.
- Under APPO the target networks are set to the loaded online networks.
- The optimiser starts fresh. Ignored when a checkpoint is restored.
- Checked when the config is built: an id that is not a trainable module, or a path that is not
  a directory, raises.

## 6. Hybrid-action SAC: `algorithm: "sac"`

RLlib's SAC takes one `Box` or one `Discrete` action space. gym-CDA's action is a `Dict` of four
`Discrete` heads (`category`, `price`, `price_offset`, `order_slot`) and a `Box` (`size`), so
`sac_learner.py` puts a parameterised-action SAC (Delalleau et al. 2019) on RLlib's SAC
algorithm, which keeps its replay buffer, target networks, learned temperature and training
loop:

- **Policy.** An MLP whose head gives the logits of every `Discrete` head and a mean and log-std
  for `size`. The sampler draws categoricals and a tanh-squashed Gaussian on [-1, 1], which
  RLlib's action normalisation maps onto `size`'s bounds as it does PPO's Gaussian. The category
  logits are masked on every pass, including the next-state sample the target value uses.
- **Critics.** Twin Q-networks over the observation and the whole action (one-hots and the
  normalised `size`), with target copies.
- **The actor's gradient.** `size` is reparameterised; each `Discrete` head is a straight-through
  Gumbel-softmax one-hot, so the critic's gradient reaches its logits.
- **Entropy.** The `Discrete` heads' exact entropies plus `size`'s sampled log-density, under one
  learned temperature. The `"auto"` target is half the heads' largest discrete entropy minus one
  nat for `size`; `target_entropy` in the block overrides it.

With those terms RLlib's continuous SAC loss applies unchanged (`CDASACTorchLearner`).

**Settings.** The shipped block uses a uniform `MultiAgentEpisodeReplayBuffer` of 100,000
timesteps (RLlib's default buffer is single-agent; a `replay_buffer_config` replaces RLlib's
whole dict, so a prioritized one needs its `alpha` and `beta` set too; a run whose block names no
`MultiAgent` buffer, as an override that replaces the block without one does, is refused) and
`rollout_fragment_length` 64, the steps each env samples between updates (RLlib's `"auto"` is
one). `actor_lr` and `critic_lr` default to the run's `lr`; `alpha_lr`, `tau`, `initial_alpha`,
`n_step`, `training_intensity` and `num_steps_sampled_before_learning_starts` are RLlib's
unless the block sets them. Each update samples `train_batch_size_per_learner` timesteps from
the buffer. One iteration samples `train_batch_size` env steps
(`min_sample_timesteps_per_iteration`), so an iteration, a checkpoint interval and an env-step
budget mean the same as under PPO.

**What SAC does not take.** The `mlp` encoder only: the module builds its own MLPs from
`fcnet_hiddens` and `fcnet_activation`, and a run with another `encoder_type` is refused. No
entropy schedule, no MoE term and no `_policy_value_loss` seam, so no extension declares SAC
yet. RLlib builds a champion on restore from the config's default module, so `CDASACConfig`
names the hybrid module as that default, with the `ppo` group's network settings.
