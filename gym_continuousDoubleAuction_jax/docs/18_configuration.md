# Configuration

The package keeps no value of its own: it reads the repository's `config/*.json` through gym-CDA's loader
(`gym_continuousDoubleAuction_jax/config_loader.py` re-exports it), so a default cannot drift between the two implementations
([AGENTS.md](../../AGENTS.md) rule 1). [gym-CDA's 18_configuration.md](../../docs/18_configuration.md) is the reference for every key; this
page says what is read differently.

## What the JAX package reads

| File | Used for |
| --- | --- |
| `config/env_defaults.json` | the exchange (`exchg_helper.from_config`), exactly as gym-CDA's env. The layout keys (`n_hist`, `book_mode`, `min_size`, `mkt_max_size`, `position_scale`, `tape_display_length`, `limit_size_multiple`, `action_mask`, `is_render`) are read here only: a per-run override is refused (entry 53) |
| `config/train_config.json` | `RunConfig`: the `environment`, `ppo`, `optimizer`, `league_self_play` and `run` groups. Keys of the `rollouts`, `learner`, `algorithm`, `extensions` and `encoder` groups are RLlib's and are not read |
| `config/cli_defaults.json` | `CDA_rand` (`cda_env_rand`) and the probe (`cda_probe`) |
| `config/tunable_constants.json` | the shared groups, and four read only here (below) |

## Keys only the JAX package reads

All four groups are in `config/tunable_constants.json` and described in gym-CDA's 18_configuration.md:

- `jax_money.decimals` (8): the money scale. A tick-contract is held in 10^-8 units as `int64`; a starting cash or fee rate the scale
  cannot hold is refused at construction.
- `jax_exchange.book_capacity` (64): resting orders per side. At least `4 x agents + background quotes` (checked); the cost of a step grows
  with it. A limit remainder that finds its side full is dropped and counted in the book's `overflow` (entry 47).
- `jax_ppo`: `clip_param`, `vf_clip_param`, `vf_loss_coeff`, `use_kl_loss`, `kl_coeff`, `kl_target`, `adv_std_floor`, `minibatch_size`,
  `adam_eps`, `grad_clip`. Equal to RLlib's `PPOConfig` defaults, which gym-CDA leaves unset.
- `jax_train.num_envs` (64): environments per iteration; each runs `ceil(train_batch_size / num_envs)` steps. `train_batch_size` is
  `num_episodes_per_iter` episodes of the expected length, as gym-CDA's: `max_step`, or under a random horizon the mean of
  `[max_step_min, max_step_max]` (issue #522).

Adding a key follows the same rule as in gym-CDA: it goes in the file, is read through the loader, and is mentioned in
`docs/18_configuration.md` (a test fails otherwise).
