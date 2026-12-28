# 18. Configuration

Every setting is in a JSON file in [`config/`](../config/). Python code reads values from there and never holds a default of its own.

## 1. The four files

```mermaid
flowchart LR
    TC["train_config.json<br/>a training run"] --> R["Training"]
    ED["env_defaults.json<br/>a market made by hand"] --> M["Market"]
    R --> M
    TK["tunable_constants.json<br/>shapes, bounds, trainer internals"] --> M
    TK --> R
    CL["cli_defaults.json<br/>flags of the small tools"] --> T["CDA_rand, probe"]
```

| File | Change it to |
| --- | --- |
| [`train_config.json`](../config/train_config.json) | change what a training run does; most edits are here (§3, §5) |
| [`env_defaults.json`](../config/env_defaults.json) | change a market created without a full config, and the layout keys (§1.3) |
| [`tunable_constants.json`](../config/tunable_constants.json) | change array sizes, bounds, and trainer settings that rarely move (§4) |
| [`cli_defaults.json`](../config/cli_defaults.json) | change the default flags of `CDA_rand` and the probe |

JSON has no comments, so keys that start with `_` are notes. The loader drops them.

### 1.1 Reading a value

```python
from gym_continuousDoubleAuction_jax import config_loader

rows = config_loader.constant("observation_layout", "k_rows")
cash = config_loader.env_default("init_cash")
ppo = config_loader.group("train_config.json", "ppo")
```

- **A missing key is an error** that names the file, the group and the keys that do exist.
- Files are read once. `config_loader.reload()` reads them again.
- The folder is `$CDA_CONFIG_DIR` if set, else `config/` in the checkout, else the copy inside an installed package.
- Starting cash or a fee that the exact money format cannot hold is refused at the start.

### 1.2 Values that are worked out

The observation's width, the size of a training batch (episodes per iteration x expected episode length) and the largest limit order are calculated, not stored, so they cannot disagree with their inputs.

### 1.3 Which value wins

```mermaid
flowchart LR
    A["train_config.json"] --> B["Command-line flags"]
    B --> C["Market preset"]
    C --> D["env_overrides<br/>(Python only)"]
    D --> E["The market"]
```

Later wins. A flag that is not given changes nothing. A market made by hand takes its own config first and `env_defaults.json` for the rest. A value that is misspelled or out of range is refused at the start, by name.

**Layout keys cannot change per run.** `n_hist`, `book_mode`, `action_mask`, `position_scale`, `min_size`, `mkt_max_size`, `limit_size_multiple`, `tape_display_length` and `is_render` are always read from `env_defaults.json`. A `train_config.json` that disagrees is refused, so edit both files.

## 2. Running with other settings

```bash
python -m gym_continuousDoubleAuction_jax.train.cli --iters 4
python -m gym_continuousDoubleAuction_jax.train.cli --num-envs 16 --max-step 256 --iters 1
python -m gym_continuousDoubleAuction_jax.train.cli --market-preset realistic --run-id my-run
```

```python
from gym_continuousDoubleAuction_jax.train.train import RunConfig, train

train(RunConfig(num_iters=4, ppo_overrides={"lr": 1e-4}))
```

From Python, `env_overrides`, `ppo_overrides` and `league_overrides` replace single keys for one run.

### 2.1 Two names to know

The number of agents is `num_agents` in `train_config.json` and `num_of_agents` for the market. `num_trained_agents` says how many of them learn; the market never sees it.

### 2.2 Why there are two sets of market settings

A market made by hand, in a test or a notebook, should be small and quick. A training market is large.

| Key | By hand | Training |
| --- | --- | --- |
| agents | 5 | 8, of which 2 learn |
| `max_step` | 64 | 4,096 |
| `max_step_min`, `max_step_max` | 32, 64 | 2,048, 4,096 |
| `terminal_valuation` | `mark` | `liquidation` |

Everything else is the same. A new market key goes in both files.

## 3. The market

The `environment` group. These keys are read once, before the step is compiled.

| Key | Default | Meaning |
| --- | --- | --- |
| `init_cash` | 1,000,000 | starting cash of each agent |
| `tick_size` | 1 | smallest price step (§6) |
| `initial_price_min`, `initial_price_max` | 10, 100 | range of the random opening price |
| `mark_price_source` | `mid` | accounts are valued at the midpoint, or at the `last` trade ([04](04_accounting.md) §5) |
| `n_hist` | 4 | frames of the book in an observation |
| `position_scale` | 1500 | divides the position in the observation |
| `tape_display_length` | 10 | trades shown when rendering |
| `is_render` | false | log the book, tape and accounts every step |

### 3.0 What agents see and may do

| Key | Default | Meaning |
| --- | --- | --- |
| `book_mode` | `grid` | sizes at fixed distances from the market price, or `levels`: the best 10 prices ([05](05_observation_space.md) §1.4) |
| `action_mask` | true | the policy never picks an impossible order type ([06](06_action_space.md) §7) |
| `trade_history` | 0 | add the newest N trades to the observation, at most 64 |

All three change what a network must fit, so a checkpoint from another setting is refused.

### 3.0.2 Matching

| Key | Default | Meaning |
| --- | --- | --- |
| `matching_rule` | `fifo` | oldest order first at a price, or `pro_rata`: shared by size |
| `step_clearing` | `sequential` | orders arrive one by one in random order, or `batch`: all at once at one price ([03](03_matching_engine.md) §5) |
| `allow_multiple_orders_per_level` | false | a second order at the same price replaces the first; true keeps both |

### 3.0.3 Liquidation

| Key | Default | Meaning |
| --- | --- | --- |
| `liquidation` | `market_adl` | close a trader in trouble at once; `gradual_adl`: over several steps; `off`: never |
| `liquidation_horizon` | 10 | most steps that `gradual_adl` may take |
| `maintenance_margin` | 0.3 | a trader is closed out when its NAV falls to this share of its position's value; between 0 and 1 |
| `initial_margin` | 1.0 | share of a position paid for in cash; below 1.0 the rest is borrowed |
| `position_limit` | 0 | most contracts a trader may hold, long or short; 0 is no limit |
| `max_resting_orders` | 0 | most orders a trader may have resting on one side of the book; 0 is no limit. A long training run needs one (7 for 8 agents), or its book fills and it stops |

An order is refused if it, with everything the trader already has resting on that side, could take the position past `position_limit`. With `initial_margin` 1.0 only short positions can get into trouble. [04](04_accounting.md) §8 has a worked example.

### 3.0.4 Fees

| Key | Default | Meaning |
| --- | --- | --- |
| `taker_fee_bps` | 0 | paid by the arriving order, in hundredths of a percent; 0 to 1000 |
| `maker_fee_bps` | 0 | paid by the resting order; negative is a rebate; the two must not add up to less than 0 |

### 3.0.5 The value of a position at the end

| Key | Default | Meaning |
| --- | --- | --- |
| `terminal_valuation` | see §2.2 | `mark`: at the market price; `liquidation`: at what the final book would pay; `settlement`: at the hidden value (needs `exogenous`) |
| `terminal_haircut` | 0.5 | with `liquidation`, how much worse the price is for contracts the book cannot take |
| `step_valuation` | `mark` | the same choice for every earlier step, `mark` or `liquidation` |
| `liquidation_sharing` | `pro_rata` | holders on one side share the book, or `independent`: each is valued as if alone |

This changes only the reward. No account moves. Training uses `liquidation` because agents otherwise learn to finish with huge positions that nobody would buy ([07](07_reward_function.md) §2.2).

### 3.1 Order sizes

| Key | Default | Meaning |
| --- | --- | --- |
| `min_size` | 1 | smallest order |
| `mkt_max_size` | 100 | scale of a market order; with `size_high` at 1.0 the largest is 51 |
| `limit_size_multiple` | 10 | limit orders may be this many times larger |

### 3.2 Reward weights

| Key | Default | Applied to |
| --- | --- | --- |
| `order_penalty` | 0.00001 | each order placed |
| `trade_penalty` | 0.00002 | each trade |
| `passive_bonus` | 0.00002 | each trade made by a resting order |
| `drawdown_penalty` | 0.2 | the change in distance below the best NAV so far |
| `loss_multiplier` | 1.0 | losses; **keep it at 1.0**, or trading loses on average and agents learn to do nothing |
| `dead_action_penalty` | 0 | each modify or cancel that found no order |

All are fractions of starting cash. [07](07_reward_function.md) explains the formula and how to tune it.

### 3.4 Episode length

| Key | Meaning |
| --- | --- |
| `episode_length_mode` | `fixed`: every episode has `max_step` steps; `random`: drawn between `max_step_min` and `max_step_max` |

With a known end, agents learn tricks for the last steps. With a random one they cannot see the end coming: the observation counts down to the latest possible end. The price is a noisier value estimate.

### 3.5 A different market every episode

`market_variety` lists values to draw from at each reset. The allowed keys are `matching_rule`, `maker_fee_bps` and `taker_fee_bps`; `step_clearing` is refused, because it changes the compiled step.

```json
"market_variety": {"matching_rule": ["fifo", "pro_rata"], "taker_fee_bps": [0, 2]}
```

Agents are not told what was drawn; the reset `info` says it. The default `{}` draws nothing. Fees change returns, so compare such runs on markets they did not train on.

### 3.6 Outside traders

The `exogenous` group adds a hidden value and traders that do not learn. It is off by default, and [31](31_exogenous_market.md) describes every key.

## 4. Structural constants

These are in `tunable_constants.json`.

### 4.1 Observation layout

| Key of `observation_layout` | Value | Meaning |
| --- | --- | --- |
| `k_rows` | 10 | price levels per side, and the number of price choices in an action |
| `book_rows` | 6 | rows of the book block in `levels` mode |
| `extra_dim` | 6 | market numbers in each frame |
| `private_dim` | 41 | size of the agent's private block |
| `trade_history_max_length` | 64 | largest allowed `trade_history` |

A new shape does not fit an old checkpoint.

#### 4.1.1 Observation bounds

`observation_bounds` holds a lowest and highest value for every feature, in the groups `book`, `extra`, `trade_history` and `private`. Values are cut to these limits, and the cuts are counted in `num_obs_clipped_step`. Check that count before you trust a run with tighter bounds.

| Group | Features |
| --- | --- |
| `book` | `bid_price`, `bid_size`, `ask_price`, `ask_size`, `bid_occupied`, `ask_occupied` |
| `extra` | `log_mid`, `log1p_spread_ticks`, `mid_return`, `signed_volume`, `log1p_trade_count`, `trade_direction` |
| `trade_history` | `print_size`, `print_price`, `print_age` |
| `private` | `position` to `time_left` ([05](05_observation_space.md) §1), then `own_size` and `own_count` for the agent's own orders, `unmatched_last_step`, `action_mask` |

### 4.2 Action space

| Key of `action_space` | Value | Meaning |
| --- | --- | --- |
| `category_n` | 9 | order types; must match the code |
| `price_offset_n` | 3 | one tick worse, the same, or one better; must be odd |
| `max_own_orders` | 4 | own orders that a modify or cancel can point at |
| `size_low`, `size_high` | 0.0, 1.0 | range of the size number; at most 2.0 |

### 4.3 Everything else

| Group | Keys | Purpose |
| --- | --- | --- |
| `jax_exchange` | `book_capacity` 64 | order slots per side of the book. At least 4 per agent plus outside quotes. A larger one is slower; one that fills up stops the run |
| `jax_money` | `decimals` 8 | money is counted in units of 10^-8 |
| `jax_train` | `num_envs` 64, `stagger_start` true | markets run together, and whether they start at different points of an episode |
| `jax_ppo` | `clip_param` 0.3, `vf_clip_param` 10, `vf_loss_coeff` 1, `use_kl_loss` true, `kl_coeff` 0.2, `kl_target` 0.01, `adv_std_floor` 0.0001, `minibatch_size` 128, `adam_eps` 1e-08, `grad_clip` 0.5 | the rest of PPO; a gradient larger than `grad_clip` (its global norm) is scaled down to it, and null means no clipping |
| `jax_policy` | `size_distribution` `beta`, `size_mapping` `log`, `size_eps` 1e-06 | how the network chooses a size ([06](06_action_space.md) §3); the alternatives are `gaussian` and `linear` |
| `jax_league` | `gate_episodes` 4, `gate_margin` 0, `payoff_every` 4, `payoff_episodes` 2, `elo_k` 32, `elo_start` 1500 | the head-to-head test and the ratings ([08](08_self_play_league.md)) |
| `jax_market_presets` | `default` `closed`, and one group per preset | sets of market keys for `--market-preset` |
| `module_id_prefixes` | `policy_prefix`, `champion_prefix` | names of networks; old checkpoints depend on them |
| `price_anchor_fallbacks` | `state_helper_midpoint` 100 | a price of last resort, never reached in normal use |
| `visualize_paths` | `episode_parquet_dir`, `episode_parquet_fallback`, `training_log_dir`, `training_log_fallback`, `chart_dir`, `dump_dir`, `default_agent_id` | where charts read and write, and which agent they show |

**Presets.** `closed` changes nothing. `realistic` opens at 1,000 to 2,000, so that one tick is 0.05% to 0.1% of the price, turns on outside traders, settles positions at the hidden value, and gives everyone 20 times the cash.

## 5. Training

| Group of `train_config.json` | Read about it in |
| --- | --- |
| `environment` | §3 |
| `ppo` | §5.1 |
| `optimizer` | §5.1 |
| `league_self_play` | §5.3 |
| `run` | §5.2 |

### 5.1 PPO and the network

| Key | Default | Meaning |
| --- | --- | --- |
| `num_episodes_per_iter` | 4 | episodes' worth of steps per iteration, shared among all markets |
| `num_epochs` | 4 | passes over each batch |
| `minibatch_size` | null | null takes the one in `jax_ppo` |
| `lr` | 0.00005 | learning rate |
| `gamma` | 0.999 | how far ahead rewards count: about 1,000 steps |
| `lambda_` | 0.95 | advantage smoothing |
| `entropy_coeff`, `entropy_coeff_final`, `entropy_decay_iters` | 0.01, 0.001, 16 | reward for varied actions, falling in a straight line over 16 iterations |
| `fcnet_hiddens`, `fcnet_activation` | [256, 256], `tanh` | the network |
| `vf_share_layers` | false | policy and value have separate networks |
| `adam_betas`, `adam_weight_decay` | [0.9, 0.999], 0 | the `optimizer` group |

### 5.2 The run

| Key | Flag | Meaning |
| --- | --- | --- |
| `num_iters` | `--iters` | train **through** this iteration |
| `num_iters_is_delta` | `--delta` | read it as "this many more" |
| `chkpt_freq`, `chkpt_keep` | `--chkpt-freq`, `--chkpt-keep` | save every 2 iterations, keep the newest 3; a frequency of 0 saves only at the end |
| `is_restore`, `restore_path` | `--restore`, `--restore-path` | continue from a checkpoint; without a path, the newest one that can be read |
| `log_base_dir` | `--log-base-dir` | where runs go, `runs/results` |
| `run_id` | `--run-id` | the run's folder name; null makes one from the date |
| `seed` | `--seed` | random seed; null is 0 |

Other flags: `--agents`, `--trained-agents`, `--max-step`, `--num-envs`, `--episodes-per-iter` and `--market-preset`.

A restored run uses the **current** config, the optimizer settings included. It is refused if the layout, the number of agents or the network's shape has changed.

### 5.3 The league and the records

| Key | Default | Meaning |
| --- | --- | --- |
| `std_dev_multiplier` | 1.5 | a champion must beat the average by this many standard deviations; with 8 modules, 2.65 or more can never be reached |
| `promotion_reference` | `pooled` | the average includes the random baselines, or `excluding_baselines` |
| `min_champion_trades` | 1 | trades per episode that a candidate needs |
| `max_champions` | 8 | size of the pool |
| `min_iterations_between_champions` | 2 | spacing |
| `original_opponent_weight`, `champion_weight` | 1, 3 | chance of being drawn as an opponent |
| `strict_nav_check` | true | stop when money does not add up or something was dropped; false only warns |
| `episode_data_dir` | `runs/episode_data` | where episode records go |
| `episode_sample_every` | 10 | record one episode in this many |
| `episode_max_bytes` | 2 GiB | delete the oldest files above this; 0 keeps all |
| `episode_rows_per_file`, `episode_max_live_episodes` | 65,536, 8 | file size, and episodes held in memory |

[08](08_self_play_league.md) explains the league, [11](11_logging_and_observability.md) §1.7 the records.

### 5.4 Comparing runs fairly

- Change one thing at a time.
- Use several seeds, and report all of them.
- Give each run its own `--run-id`.
- A larger network may need another learning rate. Comparing two networks at one rate partly measures the rate.
- Fees, matching and valuation change the game, so returns from different markets are not comparable.

## 6. Tick size

Prices are whole numbers of ticks inside the program, so no price can fall between two ticks. `tick_size` only converts them for the observation and the logs. In batch clearing the single price can be a half tick.

## 7. Adding a setting

```mermaid
flowchart LR
    A["Add the key<br/>to the JSON"] --> B["Read it with<br/>config_loader"]
    B --> C["Refuse values<br/>that cannot work"]
    C --> D["Document it"]
```

1. A market key goes in both `env_defaults.json` and `train_config.json`.
2. Give it no default in Python.
3. For a flag, add a field to `RunConfig` that starts as `None`.
4. A test fails if no document mentions the key.

The skill [`cda-add-config-key`](../.agents/skills/cda-add-config-key/SKILL.md) lists every place.
