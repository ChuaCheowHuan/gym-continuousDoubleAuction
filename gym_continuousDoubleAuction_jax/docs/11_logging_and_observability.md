# Logging and observability

What a JAX run leaves behind, and how to read it. gym-CDA's [11_logging_and_observability.md](../../docs/11_logging_and_observability.md)
describes a Ray run with env runners, learners and a run log per process; a JAX run is one process, so most of that plumbing does
not exist (entry 53). The files are the same kinds.

## A run's directory

```
<log_base_dir>/<run_id>/
  progress.jsonl            one JSON line per iteration
  checkpoints/iter_00004/   a save: state.npz, state.json, league_state.json, jax_checkpoint.json
```

Logging goes through Python's `logging`, so a run's narrative is on the console at the level the caller sets (`train.cli` uses INFO):
the iteration line, each champion promotion and its reasons, checkpoints written and pruned, restores and the repairs the league
made, and a NAV warning.

## `progress.jsonl`

Written with the file opened and closed per iteration, so a killed run keeps every iteration it finished; a failure to write is a
warning, never a stop. Each line (`train.train._record`):

| Key | Meaning |
| --- | --- |
| `training_iteration`, `env_steps` | the run's own iteration number (a restore brings it back) and steps sampled so far |
| `modules` | per trainable module, the last minibatch's loss terms and statistics |
| `module_stats` | per module that finished an episode: mean `return`, `trades`, `rejected`, `unmatched` per episode, and `episodes` |
| `vf_explained_var` | per trainable module; near zero is a critic that explains nothing |
| `league`, `league_mean`, `league_std`, `champions` | the champion check's state, the league's mean return and spread, how many champions exist; the state's `refused_head_to_head` and `gate` say whether the head-to-head gate refused a candidate and with what numbers (issue #509) |
| `league_payoff`, `league_elo` | every `jax_league.payoff_every` iterations with two champions or more: each champion's mean NAV change against each other, and an Elo rating per champion |
| `nav_conservation_error` | episodes this iteration that ended with money created or destroyed (0 is conserved) |
| `book_overflow`, `batch_dropped`, `tape_dropped` | what the exchange dropped this iteration for lack of room: limit remainders that found their book side full, orders the batch queue could not hold, trades past the tape's capacity (0 while the JAX market equals gym-CDA's) |

NaN and infinities are written as `null`. `visualize.visualize_training` plots it ([phase6.md](phase6.md)).

## The NAV conservation audit

The exchange computes, with every step, `nav_residual`: the traders' NAVs plus the fees they paid, less the cash they started with, in
integer units. The run counts the episode-ending steps where it is not 0. With `strict_nav_check` true (the default) the run stops with
`NavConservationError`, an `AssertionError`, after the iteration and before its checkpoint; otherwise it logs a warning and goes on.
There is no tolerance: the arithmetic is integer.

## The capacity guard

The book's sides (`jax_exchange.book_capacity`), the batch queue and the tape are fixed-size where gym-CDA's are unbounded
(register entries 44 and 47). Each step's `Info` counts what they dropped (`book_overflow_step`, `batch_dropped_step`,
`tape_dropped_step`); the run sums them per iteration into `progress.jsonl`, and on a non-zero count it stops with `CapacityError`
under `strict_nav_check`, or logs a warning naming `book_capacity` (`train/callbk/capacity.py`, issue #521). An agent's limit
remainder that finds its side full is a rejection it sees (`num_rejected_step`), counted as placed only if part of it traded,
with nothing escrowed.

## Checkpoints

`iter_<n>` directories, the newest `chkpt_keep` retained by modification time. A save is staged in `iter_<n>.tmp` and renamed, so an
interrupted one is never listed and a failed one keeps the good copy. `league_state.json` holds the league's bookkeeping, which champion
is in which slot, the layout stamp and the structural settings; a restore under another observation or action layout, another
agent count or another network shape is refused with the difference named ([phase5.md](phase5.md), 5e). Environment states are not saved: a
restored run starts new episodes.

## The episode record

One Parquet row per (episode, step, agent), in the schema of gym-CDA's recorder (asserted equal), so `pyarrow`, pandas, DuckDB and gym-CDA's
charts read it unchanged. A training rollout does not write it (the trajectory does not keep the info); `train.evaluate.roll_episode`
with an `EpisodeRecorder` does. Sampling, size caps and what a row holds are as in gym-CDA's document, section on the record.
