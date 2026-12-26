# 11. Logging and records

What a training run leaves behind and how to read it. For what to watch while it runs, see the [runbook](26_runbook.md).

## 1. What a run records

```mermaid
flowchart LR
    S["Each step"] --> I["Info: arrays,<br/>one entry per agent"]
    I --> A["Run loop,<br/>once per iteration"]
    A --> P["progress.jsonl"]
    A --> L["Console log"]
    A --> C["Checkpoints"]
    A -->|"money lost,<br/>or something dropped"| X["Stop"]
    I --> E["Evaluation episode"]
    E --> R["Episode record<br/>(Parquet)"]
    P --> V["Charts"]
    R --> V
```

```text
<log_base_dir>/<run_id>/
  progress.jsonl            one line per iteration
  checkpoints/iter_00004/   state.npz, state.json, league_state.json, jax_checkpoint.json
```

`log_base_dir` is `runs/results`. `run_id` is made from the date, the time and six random characters unless you give one ([18](18_configuration.md) §5.2).

### 1.1 The info record

Every step returns an `Info` ([`info_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/info_helper.py)) with one entry per agent.

| Group | Fields |
| --- | --- |
| Reward | the reward and its six terms (`reward_terms`), `drawdown` |
| Account | `nav`, `max_nav`, `cash`, `cash_on_hold`, `position_val`, `net_position`, `vwap`, `realised_pnl`, `unrealised_pnl` |
| Activity | `order_step_placed`, `num_trades_step`, `num_passive_fills_step`, `num_rejected_step`, `num_unmatched_step`, `fill_qty_step`, `fill_value_step`, `is_pass_action` |
| Liquidation | the counters of [04](04_accounting.md) §8.3 |
| Market | `last_price`, `best_bid`, `best_ask`, `spread` |
| Warnings | `num_obs_clipped_step`, `book_overflow_step`, `batch_dropped_step`, `tape_dropped_step` |

### 1.2 `progress.jsonl`

One line per iteration. The file is opened and closed each time, so a killed run keeps every finished iteration.

| Key | Meaning |
| --- | --- |
| `training_iteration`, `env_steps` | iteration number and steps so far; both continue after a restore |
| `modules` | losses and statistics of each network in training |
| `module_stats` | for each module that finished an episode: mean `return`, `trades`, `rejected`, `unmatched`, and the number of `episodes` |
| `vf_explained_var` | how well the value network predicts returns; near 0 means it explains nothing |
| `league`, `league_mean`, `league_std`, `champions` | the promotion decision and why, the returns of the league, the number of champions |
| `league_payoff`, `league_elo` | the champions' matches against each other ([08](08_self_play_league.md) §4) |
| `nav_conservation_error` | episodes that ended with money created or lost; must be 0 |
| `book_overflow`, `batch_dropped`, `tape_dropped` | what was dropped for lack of room; should be 0 |

Infinite and undefined numbers are written as `null`.

### 1.3 The console log

Python's `logging`, under the name `gym_continuousDoubleAuction_jax`. The command shows one line per iteration, and promotions, checkpoints, restores and warnings when they happen. There is no log file; keep one with `... 2>&1 | tee run.log`.

### 1.4 The money check

At the end of each episode the NAVs plus fees must equal the starting cash, exactly ([04](04_accounting.md) §1). With `strict_nav_check` (default) the run stops with `NavConservationError` before the next checkpoint, so a wrong state is never saved. Without it the run warns and goes on.

### 1.5 The room check

The book, the batch queue and the tape have fixed sizes. What they drop is counted. A count above 0 stops the run with `CapacityError` under `strict_nav_check`, and otherwise logs a warning that names the setting to raise. An agent whose order does not fit sees it as a refusal.

### 1.6 Checkpoints

The newest `chkpt_keep` are kept. Each is written to a temporary folder and renamed when complete. A restore is refused, with the difference named, if the observation or action layout, the number of agents or the network's shape has changed. A restored run starts new episodes ([08](08_self_play_league.md) §5).

### 1.7 The episode record and the charts

The record is a Parquet file with one row per step and agent: the info fields above, one `reward_term_<name>` column per reward term, and the action.

**Training does not write it**, because the rollout stays on the device. `train.evaluate.roll_episode` with an `EpisodeRecorder` does. The recorder keeps one episode in `episode_sample_every`, at most `episode_max_bytes` in total, `episode_rows_per_file` rows per file, and at most `episode_max_live_episodes` unfinished episodes in memory.

Two identities are useful when reading it: `nav - init_nav = realised + unrealised - fees`, and `fill_qty_step x later price - fill_value_step` is what a step's trades were worth later.

| Chart | Reads |
| --- | --- |
| `visualize_training` | `progress.jsonl` |
| `visualize_nav`, `visualize_rewards`, `visualize_execution`, `visualize_orderbook`, `visualize_modules` | the episode record |
| `run_all` | draws them all |

## 2. What training does not report

These can be worked out from an episode record, but no run reports them while it trains:

- risk measures per module, such as the Sharpe ratio, the largest drawdown and the hit rate;
- the share of each reward term;
- the share of clipped observation values.

To report one during training, add it to the run loop's summary of the info record.
