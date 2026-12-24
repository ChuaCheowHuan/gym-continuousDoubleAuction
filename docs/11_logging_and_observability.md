# 11. Logging and Observability

What a gym-CDA training run leaves behind, where each record goes, and how to read it. gym-CDA is the
JAX implementation. A JAX run is one process: there are no env runners, learner processes or Ray
logging to configure, so most of the plumbing the RLlib implementation needed does not exist
(register entry 53 in [parity_divergences.md](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md)).
The RLlib version of this page, with its metrics logger, run log and distributed audit, is
[deprecated/docs/11_logging_and_observability.md](../deprecated/docs/11_logging_and_observability.md).

Related: [08_self_play_league.md](08_self_play_league.md) (the league whose state is logged),
[04_accounting.md](04_accounting.md) (the ledger the NAV audit checks),
[26_runbook.md](26_runbook.md) (what to watch while a run goes).

---

## 1. What a run records

Six channels, each with one home:

```mermaid
flowchart LR
    S["step_core<br/>(jitted, per step)"] --> I["Info<br/>per step, per agent"]
    I --> A["the run loop<br/>(host, per iteration)"]
    A --> P["progress.jsonl<br/>one line per iteration"]
    A --> L["Python logging<br/>console"]
    A --> C["checkpoints/iter_n/"]
    A -->|"nav_residual != 0,<br/>a full buffer"| X["stop or warn"]
    E["train.evaluate.roll_episode<br/>+ EpisodeRecorder"] --> R["Parquet episode record"]
    I --> E
    P --> V["visualize/"]
    R --> V
```

A run's directory:

```
<log_base_dir>/<run_id>/
  progress.jsonl            one JSON line per iteration
  checkpoints/iter_00004/   a save: state.npz, state.json, league_state.json, jax_checkpoint.json
```

`log_base_dir` defaults to `runs/results` and `run_id` to a generated `YYYYMMDD-HHMMSS-` plus six
hex digits ([18](18_configuration.md) §5.2).

### 1.1 The per-step `Info`

Every step returns an `Info` of arrays, one entry per agent
([`info_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/info_helper.py)): the reward and
its six terms (`reward_terms`), the account (`nav`, `cash`, `cash_on_hold`, `position_val`,
`net_position`, `vwap`, `realised_pnl`, `unrealised_pnl`, `drawdown`, `max_nav`), the step's
activity (`num_trades_step`, `num_passive_fills_step`, `order_step_placed`, `num_rejected_step`,
`num_unmatched_step`, `fill_qty_step`, `fill_value_step`, `is_pass_action`), the liquidation
counters, `num_obs_clipped_step` (observation elements clipped to their bounds), the market
(`last_price`, `best_bid`, `best_ask`, `spread`) and what the exchange dropped for lack of room
(`book_overflow_step`, `batch_dropped_step`, `tape_dropped_step`). The run loop reduces it per
iteration; the episode record keeps it per step.

### 1.2 `progress.jsonl`

One line per iteration, written with the file opened and closed each time, so a killed run keeps
every iteration it finished; a failure to write is a warning, never a stop. Each line
(`train.train._record`):

| Key | Meaning |
| --- | --- |
| `training_iteration`, `env_steps` | the run's own iteration number (a restore brings it back) and steps sampled so far |
| `modules` | per trainable module, the last minibatch's loss terms and statistics |
| `module_stats` | per module that finished an episode: mean `return`, `trades`, `rejected`, `unmatched` per episode, and `episodes` |
| `vf_explained_var` | per trainable module; near zero is a critic that explains nothing |
| `league`, `league_mean`, `league_std`, `champions` | the champion check's state, the league's mean return and spread, how many champions exist; the state's `refused_head_to_head` and `gate` say whether the head-to-head gate refused a candidate and with what numbers (issue #509) |
| `league_payoff`, `league_elo` | every `jax_league.payoff_every` iterations with two champions or more: each champion's mean NAV change against each other, and an Elo rating per champion |
| `nav_conservation_error` | episodes this iteration that ended with money created or destroyed (0 is conserved) |
| `book_overflow`, `batch_dropped`, `tape_dropped` | what the exchange dropped this iteration for lack of room (§1.5) |

NaN and infinities are written as `null`. `visualize.visualize_training` plots it (§1.7).

### 1.3 Logging

Every module logs through Python's `logging` under the `gym_continuousDoubleAuction_jax` name, and the
caller sets the level: `train.cli` configures INFO on the console. At INFO a run says, per
iteration, the iteration line; and when they happen, each champion promotion and its reasons,
checkpoints written and pruned, a restore and the repairs the league made, and a NAV or capacity
warning. There is no run log file and no per-process handler: redirect the console to keep one
(`... 2>&1 | tee run.log`).

### 1.4 The NAV conservation audit

The exchange computes, with every step, `nav_residual`: the traders' NAVs plus the fees they paid,
less the cash they started with, in integer units ([04](04_accounting.md)). The run counts the
episode-ending steps where it is not 0 (`train/callbk/nav_audit.py`). With `strict_nav_check` true
(the default) the run stops with `NavConservationError`, an `AssertionError`, after the iteration and
before its checkpoint, so no corrupt state is saved; otherwise it logs a warning and goes on. There
is no tolerance: the arithmetic is integer.

### 1.5 The capacity guard

The book's sides (`jax_exchange.book_capacity`), the batch queue and the tape are fixed-size, where
the reference package's are unbounded (register entries 44 and 47). Each step's `Info` counts what
they dropped; the run sums them per iteration into `progress.jsonl`, and on a non-zero count it
stops with `CapacityError` under `strict_nav_check`, or logs a warning naming `book_capacity`
(`train/callbk/capacity.py`, issue #521). An agent's limit remainder that finds its side full is a
rejection it sees (`num_rejected_step`), counted as placed only if part of it traded, with nothing
escrowed.

### 1.6 Checkpoints

`iter_<n>` directories under the run's `checkpoints/`, the newest `chkpt_keep` retained by
modification time. A save is staged in `iter_<n>.tmp` and renamed, so an interrupted one is never
listed and a failed one keeps the good copy. `state.npz` holds the arrays (the trainable modules,
the champions, the step count, the key) and loads without pickle; `league_state.json` holds the
league's bookkeeping, which champion is in which slot, the layout stamp and the structural
settings. A restore under another observation or action layout, another agent count or another
network shape is refused with the difference named. Environment states are not saved: a restored
run starts new episodes ([08](08_self_play_league.md)).

### 1.7 The episode record and the charts

One Parquet row per (episode, step, agent), in the reference package's schema (a test asserts the
two equal), so `pyarrow`, pandas, DuckDB and the charts read it unchanged
([`train/episode_record.py`](../gym_continuousDoubleAuction_jax/train/episode_record.py)). Its columns
are the `Info` fields of §1.1, `NAV`, one `reward_term_<term>` column per reward term, and the
action. A training rollout does not write it: the trajectory keeps no `Info`, which is what lets the
rollout stay on the device. `train.evaluate.roll_episode` with an `EpisodeRecorder` does. The
recorder samples one episode in `episode_sample_every`, caps what it keeps at `episode_max_bytes`,
writes `episode_rows_per_file` rows a file without splitting an episode, and buffers at most
`episode_max_live_episodes` unfinished episodes.

`gym_continuousDoubleAuction_jax/visualize/` draws every chart from a JAX run's own files:
`visualize_training` from `progress.jsonl`, and `visualize_nav`, `visualize_rewards`,
`visualize_execution`, `visualize_orderbook` and `visualize_modules` from the episode record;
`run_all` draws them all.

---

## 2. What is not recorded

The reference package reduced more inside its training loop than gym-CDA does. Each of these is
computable from the episode record, but no JAX run reports it while it trains:

| Reference metric | Where it is in a JAX run |
| --- | --- |
| per-module risk measures (`module_sharpe`, `module_sortino`, `module_max_drawdown`, `module_hit_rate`, `module_position_turnover`) | not computed; the record's `nav` per step has what they need |
| reward-term shares (`reward_term_mean_<term>`, `reward_term_var_share_<term>`) | the record's `reward_term_<term>` columns |
| `obs_clip_fraction`, `unmatched_action_fraction` | `num_obs_clipped_step` and `num_unmatched_step` in the record; `module_stats.unmatched` per episode in `progress.jsonl` |
| per-episode NAV table in the log | `module_stats.return` per iteration |

A run that needs one of them during training adds it to the run loop's reduction of `Info`; it
costs host time per iteration, not device time per step.
