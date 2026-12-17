# Configuration

A run sets the package's settings in its gym-CDA train config, under `extension_settings`:

```json
"extensions_enabled": ["discorl"],
"extension_settings": {"discorl": {"modules": ["policy_0"], "target_policy": true}}
```

Any key you leave out takes its default, and gym-CDA rejects a key that is not listed below. The
source of truth is `DEFAULTS` in [`cda_discorl/config.py`](../cda_discorl/config.py). Settings
for an extension that is not enabled are ignored, so a config can keep this block while the
package is uninstalled.

gym-CDA's `train.compare` takes the same values with `--set` (its trainer takes a config file):

```bash
--set 'extensions_enabled=["discorl"]' \
--set 'extension_settings={"discorl":{"modules":["policy_0"],"target_policy":true}}'
```

## 1. Every setting

| Key | Default | Range | Meaning |
|---|---|---|---|
| `modules` | `["policy_0"]` | Non-empty list of unique trainable module ids | Modules the components apply to; the others stay plain PPO |
| `target_policy` | `false` | bool | KL from the policy to an EMA copy of itself |
| `target_coeff` | `0.9` | [0, 1) | Share of the copy kept at each step; it moves `1 - target_coeff` toward the online weights |
| `target_kl_cost` | `0.1` | ≥ 0 | Weight of the KL term |
| `adv_ema` | `false` | bool | Normalise advantages by a lifetime EMA of their moments |
| `adv_ema_decay` | `0.99` | [0, 1) | Decay of that EMA |
| `value_norm` | `false` | bool | The critic learns returns normalised by an EMA of the targets' moments |
| `value_norm_decay` | `0.99` | [0, 1) | Decay of that EMA |
| `policy_prediction` | `false` | bool | Auxiliary head predicting the next step's policy (experimental) |
| `policy_prediction_cost` | `1.0` | ≥ 0 | Weight of the prediction loss |
| `disco103` | `false` | bool | The frozen Disco103 rule replaces PPO's loss on the discrete actions (experimental) |
| `disco103_reward_scale` | `100.0` | > 0 | Factor on the rewards the rule sees |

## 2. Rules checked when the config is built

`config.validate` raises a `ValueError` that names the key when:

- `modules` names a module that is not trainable (`policy_0` to `policy_{num_trained_agents-1}`),
  or names one more than once: several pieces loop over the list as given, so a repeat would
  update `value_norm` and Disco103 state twice per batch.
- A switch is not `true` or `false`.
- A numeric setting is not a number (a string, or a `true`/`false`), or is not finite (`inf`,
  `nan`). The check runs before the range checks, so the message names the key rather than
  Python's comparison error.
- `target_policy`, `adv_ema`, `value_norm` or `disco103` is on with `num_learners > 1`, because
  their state lives on one Learner.
- `disco103` is on with `target_policy`, `policy_prediction` or `value_norm`.
- A decay or `target_coeff` is outside [0, 1), or a cost is negative.
- `policy_prediction` or `disco103` is on with `encoder_type: lstm`, because each needs a
  stateless encoder.
- `disco103_reward_scale` is not positive.

On a resume, gym-CDA also refuses any setting that differs from the checkpoint's. Changing
`value_norm`, `policy_prediction` or `disco103` is refused as structural, because each adds
tensors to the module.

## 3. Ready-made settings blocks

**The recommended set.** These components did not hurt the critic in the comparison
([findings.md](findings.md)):

```json
{"discorl": {"modules": ["policy_0"], "target_policy": true, "adv_ema": true}}
```

**Value normalisation alone.** It gave the best critic in testing; its effect on return is not
yet clear:

```json
{"discorl": {"modules": ["policy_0"], "value_norm": true}}
```

**Training for generalisation.** Pair a component with gym-CDA's `market_variety` env key
([gym-CDA docs/18_configuration.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/18_configuration.md) §3.5), which redraws the market's rules at every
episode. Judge this run on held-out markets, not on training return, because fees change returns:

```json
"environment": {
  "market_variety": {"matching_rule": ["fifo", "pro_rata"], "step_clearing": ["sequential", "batch"]}
},
"extensions": {
  "extensions_enabled": ["discorl"],
  "extension_settings": {"discorl": {"modules": ["policy_0"], "target_policy": true}}
}
```

These are two groups of gym-CDA's `train_config.json`; with `--set`, pass
`market_variety={...}` beside the two extension keys.

**An in-run comparison.** With two trained agents, `policy_0` gets the components and `policy_1`
stays plain PPO in the same league:

```json
{"discorl": {"modules": ["policy_0"], "target_policy": true}}
```

To apply the components to both trained modules, list both: `"modules": ["policy_0", "policy_1"]`.
