# Settings

Every key the `cbp` extension accepts, with its default. gym-CDA fills in defaults and rejects a
key not listed here when the `TrainConfig` is built. The source of truth is
[`cda_cbp/config.py`](../cda_cbp/config.py) (`DEFAULTS`); `tests/test_docs.py` checks this table against it.

```json
"extensions_enabled": ["cbp"],
"extension_settings": {"cbp": {"replacement_rate": 1e-4, "scope": "feedforward"}}
```

Listing `"cbp"` turns Continual Backprop on; there is no separate `enabled` key. Each key but
`optimizer` and `count_rule` was `cbp_<key>` in gym-CDA's `train_config.json` before CBP moved here,
with the same default. Those two are newer, and their defaults are not what the built-in version
did: `"optimizer": "torch_adam", "count_rule": "nature"` repeats it.

| Key | Default | Meaning |
|---|---|---|
| `metrics_only` | `false` | Measure the correlates of plasticity loss without replacing anything |
| `replacement_rate` | `0.0001` | Units replaced per unit per step (an optimiser step, or an iteration under `fire_on: "iteration"`), through an accumulator; `count_rule` says which units are counted |
| `maturity_threshold` | `100` | Steps a unit must age before it can be replaced (optimiser steps, or iterations under `fire_on: "iteration"`) |
| `utility_decay` | `0.99` | Decay of the running utility and mean-activation averages, in [0, 1) |
| `utility` | `"overall"` | `contribution`, `mean_corrected` or `overall` |
| `scope` | `"feedforward"` | `feedforward`, or `recurrent` to add an LSTM core's top layer |
| `fire_on` | `"adam_step"` | `adam_step` (after every optimiser step) or `iteration` |
| `reset_optimizer_state` | `true` | Clear Adam's per-weight state for a replaced unit: both moments, and the timestep under `adam_gnt` |
| `optimizer` | `"adam_gnt"` | `adam_gnt` (the authors' `AdamGnT` from `lop`, subclassed as `CBPAdamGnT` so its beta scalars are cached per param group; a timestep per weight, arXiv Algorithm 2) or `torch_adam` |
| `count_rule` | `"arxiv"` | `arxiv` (the counter grows by `n_l · ρ`; replace every whole unit it holds), `lop` (grows by `\|eligible\| · ρ`, as the authors' GnT) or `nature` (grows by `\|eligible\| · ρ`; at most one per layer per step, the counter capped at one pending unit) |
| `compensate_mean` | `false` | Move a replaced unit's mean contribution into the next layer's bias |
| `dead_unit_threshold` | `0.01` | Mean \|activation\| below which a unit counts as dead (metric only) |
| `metrics_every_n_updates` | `10` | How often, in updates, the effective-rank metric is computed |

## Rules

- **Types and ranges are checked.** A value of the wrong type is refused, not coerced: a non-empty
  string is truthy, so `"metrics_only": "false"` used to run a metrics-only experiment, and
  `"replacement_rate": "1e-4"` raised a bare `TypeError`. The booleans must be `bool`, the rates and
  thresholds real numbers, and `maturity_threshold` / `metrics_every_n_updates` integers.
  `metrics_every_n_updates` must be at least 1 and `dead_unit_threshold` non-negative.
- **Several learners.** `num_learners > 1` is supported when replacing: each layer's per-unit
  statistics are all-reduced across the learner group, weighted by rows, before the utility is
  updated, so every learner ranks and replaces the same units (gym-CDA R-12, issue #182).
- **A checkpoint keeps its own behaviour.** `optimizer` and `count_rule` are newer than the other keys. A
  checkpoint written before them records neither, and a missing key means what every run did then:
  `torch_adam` and `nature`. A new run gets the defaults in the table.
- **`optimizer` applies only when units are replaced.** With `metrics_only` the optimiser is gym-CDA's
  torch Adam, so measuring cannot change the trajectory.
- **Fixed for a run.** gym-CDA fingerprints every resolved setting as `ext.cbp.<key>`, so changing one on
  a resume raises, as does enabling the extension on a resume. Changing a setting means a fresh run.

## Why the defaults are what they are

These were the notes in gym-CDA's `train_config.json` while CBP was built in, with the settings
named as they are now. What CBP is and how it composes with gym-CDA's Learner is
[continual_backprop.md](continual_backprop.md) §1 and §2.5.

### Cadence

`replacement_rate` and `maturity_threshold` are both counted in OPTIMISER STEPS - not environment steps, and not training iterations - under the default `fire_on: "adam_step"`. Under `fire_on: "iteration"` a unit ages once per iteration, so both count iterations, 4x fewer at the defaults below. This repo takes 4 Adam steps per iteration at its defaults (num_epochs 4 over one full batch, minibatch_size null) against the 320 of the papers' Continual PPO (10 epochs x 32 minibatches), so the papers' own PPO values cannot be transplanted: their maturity threshold of 1e4 would be 2,500 iterations here, against a default run of 16, and no unit would ever become mature. `maturity_threshold` is therefore the arXiv CBP default of 100 rather than the Nature PPO value. Watch `cbp_replacements` and `cbp_mature_unit_frac`: a continual backprop that never fires looks exactly like one that is working, and at low replacement rates over a short run not firing is the expected outcome.

### Metrics only

`metrics_only` computes the utility and logs the three correlates of loss of plasticity - dead units, weight magnitude, effective rank - without replacing anything, so it cannot change a run's trajectory. That is the measurement [continual_backprop.md](continual_backprop.md) recommends taking before switching the mechanism on, and it has now been taken: at ~20,000 optimiser steps on the scaled-down default config, at one seed, no loss of plasticity is detectable (continual_backprop.md §3.3, gym-CDA docs/16 §16.16). Dead and saturated units sat at exactly zero throughout, and the network's rank on a FIXED corpus moved by +2.5% to -1.9% while `cbp_batch_effective_rank` fell 24.6% - the fall being the policy narrowing its own inputs, not the network losing capacity. That null does not carry to the 1e6-1e8 steps this project needs, which is the run still to do; read gym-CDA's `train/probe/rank.py` across checkpoints rather than the batch metric when doing it.

### Scope

`scope` selects which units are replaceable. 'feedforward' means the hidden units of a two-Linear feed-forward block, plus the trunk's final hidden layer whose outgoing weights live in the pi/vf head rather than the encoder. Attention projections and embeddings are excluded: a unit there has no single well-defined outgoing weight matrix, and zeroing the outgoing weights is the whole reason a replacement does not disturb the function. 'recurrent' adds the hidden units of the top layer of an LSTM core (the lstm encoder has nothing replaceable under 'feedforward', so enabling CBP there trained exactly like CBP off): a unit's incoming weights are its four gates' rows of weight_ih and weight_hh, and its outgoing ones are its column of weight_hh and of the head Linears (gym-CDA docs/29 S3-32, continual_backprop.md §3.4). Layers no optimiser trains are also skipped, which is what keeps it off the jepa encoder's EMA target trunk.

### Utility

`utility` selects the measure ranked against. 'contribution' is Nature equation 1, |h| * sum|w_out|. 'mean_corrected' subtracts the running mean activation, because gradient descent transfers the mean part of a removed unit's contribution to the consumer's bias anyway. 'overall' additionally divides by sum|w_in|, the adaptation utility: under Adam a unit with small incoming weights can change its function faster, so it is worth more than its contribution alone suggests. arXiv Appendix C ablates all three and finds 'overall' best, including on the reinforcement-learning task, which is why it is the default here.

### When it fires

`fire_on` selects when generate-and-test runs. 'adam_step' is after every optimiser step, which is what arXiv Algorithm 3 (Continual PPO) specifies. 'iteration' runs it once per training iteration instead, which cannot move the network underneath a log-prob recorded before it and so leaves PPO's exp(logp_new - logp_old) ratio undisturbed between minibatches. The papers use the per-step placement over 100M steps, so it is the default, but the conservative one is kept available.

### Compensating the mean

`compensate_mean` adds a replaced unit's mean contribution (its bias-corrected running mean activation times its outgoing weights) to the next layer's bias before the outgoing weights are zeroed, so the output does not jump (gym-CDA docs/29 R-13). Without it a saturated tanh unit, which 'overall' utility ranks lowest because its activation barely varies, is replaced first and takes its constant contribution with it: on a constructed case one replacement moved the outputs by 8-10 standard deviations. Off by default: the papers zero the outgoing weights and leave the bias alone, and gym-CDA docs/16 §16.13 measured the real run that way, so switching it on is a different experiment. Run train.compare with it on and off before changing the default. Feed-forward layers only; a recurrent layer has no single consumer bias, so setting it with `scope: "recurrent"` warns and still applies it to the feed-forward layers.
