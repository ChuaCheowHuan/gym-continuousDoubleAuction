# Phase 6: tooling and docs

Phase 6 is the counterpart of gym-CDA's `visualize/`, its probe harness and its numbered documents. It is split
the way Phase 5 was.

| Step | Scope | State |
| --- | --- | --- |
| 6a | `visualize/`: the per-episode charts, the module comparison, the training chart, `run_all` | **done below** |
| 6b | The probe harness: corpus, targets, features, probe, rank, report | **done below** |
| 6c | Docs that mirror gym-CDA's numbered documents | **done below** |

## 6a: `visualize/`

The JAX run writes the episode record in gym-CDA's schema (Phase 5e, asserted equal), so the charts that read it
need no second implementation. `gym_continuousDoubleAuction_jax/visualize/`:

- `episode_data`, `visualize_nav`, `visualize_orderbook`, `visualize_rewards`, `visualize_execution`,
  `inspect_latest_episode` and `inspect_latest_episode_json` are gym-CDA's modules re-exported (`_shared.reexport`):
  the same objects, so a JAX episode and a gym-CDA episode are drawn by one definition of each chart.
- `visualize_modules` is a copy with one import changed: gym-CDA's reaches its policy handler, which imports RLlib.
- `visualize_training` is new: the JAX run's `progress.jsonl` holds what the driver computes, not RLlib's result
  dict. Four panels on one iteration axis: NAV conservation (violation iterations marked), league return (mean and
  one standard deviation, promotions marked), trades per episode by module, and `vf_explained_var` by trainable
  module. A partial last line (a run killed mid-write) is skipped with a warning.
- `paths` resolves the configured output directories against this package, like gym-CDA's; the configured defaults
  are `../runs/...`, so both packages write to the repository's `runs/` tree. `run_all` runs every chart.

The package imports no Ray and no torch (asserted in a fresh interpreter). Not in 6a: the reward-term and behaviour
panels of gym-CDA's training chart (the JAX record does not carry those metrics: entry 53). Differences are entry 54
of the [register](parity_divergences.md).

### How 6a is checked

`test/test_visualize.py`: the re-exports are the same objects; a fresh interpreter imports every module with neither
Ray nor torch loaded; the path rules; the module families; the training chart on a synthetic record (an event
marked, a NaN dropped, a killed-mid-write line skipped, a missing or empty file refused); and an end to end run: a
short JAX training run and an evaluated league written through the JAX recorder, loaded through the shared reader
(NAV summing to the starting cash in the file), and every chart drawn by `run_all`.

## 6b: the probe harness

`gym_continuousDoubleAuction_jax/train/probe/` is gym-CDA's reward-free encoder probe ([docs/23](../../docs/23_probe_harness.md)
describes the method; it is the same): freeze an encoder, fit a ridge readout from its latents to a public
microstructure quantity a few steps ahead, score it held out, on identical rows for every feature set.

- `targets`, `probe`, `rank`, `report` are gym-CDA's code with the import lines changed (its imports reach RLlib
  through the encoder package). The test runs both on the same arrays and asserts equal targets, scores, ranks
  and rendered report, so they cannot drift unnoticed.
- `train/model/obs_layout.py` is the layout of the flat observation as a (time, level, field) grid, built from the
  exchange's `StateConfig` or from a bare width (a Parquet file records no space); the `grid` mode only.
- `corpus` has `from_rollouts` (random agents on the JAX exchange, one agent's row per step, a seed per episode)
  and `from_parquet` (the episode record). `features` has `raw`, the `mlp` untrained and `load_module`, which
  restores a trainable module or a champion from a checkpoint by id. `__main__` is the command line.
- A latent is the actor trunk's last hidden layer (the shared encoder with `vf_share_layers`).

Not in 6b: the transformer, LSTM, MoE and JEPA encoders and `--pretrained` (only the `mlp` is ported; the config's
default list is filtered to it with a log line); the `levels` book mode. Differences are entry 55 of the
[register](parity_divergences.md).

**A fix found on the way.** The JAX `reset` left the recent-trade block out of the first observation, so a run with
`trade_history` > 0 failed at its first step (a 239-wide bounds vector against a 233-wide row). The block is now
there, all zeros, as in gym-CDA's reset (its own commit and a regression test that failed first).

### How 6b is checked

`test/test_probe.py`: the layout equals gym-CDA's for several histories and trade blocks; targets (every target at
two horizons), `fit_and_score` (regression and binary), the rank table and the report equal gym-CDA's on the same
arrays; a rollout corpus is one row per step, reproducible by seed, opens on a reset book, shares the public prefix
across agents, honours a trade block; `from_parquet` on a JAX record equals gym-CDA's reader (observations,
episodes, layout); the latents equal an independent forward pass (shared and separate trunks, batching a memory knob
only); a checkpoint's trainable modules and champions are restored by id and equal its arrays; the command line;
and no Ray or torch is imported.

Planted bugs, one at a time (measured): 14 of 15 failed the tests; the survivor is equivalent (the rollout loop's early `break` when the episode ends: afterwards no agent is reported, so no row is added either way). Two survived at first (a seed shared by every episode, and a champion read from slot 0) and each got a case.

## 6c: the docs

gym-CDA's numbered documents describe behavior, which the JAX package shares, so they are not copied. `docs/map.md` says,
for each numbered document, where it applies unchanged and where the JAX package's own text is, and maps gym-CDA's files to
the JAX package's. The ones that differ in content are written:

- `00_getting_started.md`: install, the environment, training, evaluation, charts, the probe, speed and tests, with the commands.
- `10_testing.md`: the four kinds of check, the inventory of the 776 tests by file, and the CI job.
- `11_logging_and_observability.md`: a run's directory, the `progress.jsonl` record, the NAV audit, checkpoints and the episode record.
- `18_configuration.md`: which config files and keys the JAX package reads, and the four groups only it reads.

The root `docs/map.md` points to the JAX map. Not written: the rest of the numbered set (matching engine, accounting, observation,
action, reward, league, perspectives, glossary), whose text applies; a difference is a register entry, not prose.

### How 6c is checked

The commands in `00_getting_started.md` were run (the `--help` text of `CDA_rand` and the training CLI matches the flags listed),
the test inventory is the output of `pytest --collect-only` per file (776 in total), and every relative link in the JAX docs was
resolved by hand: `tools/check_links.py` covers `docs/` and the root files, not this folder. The root `docs/map.md` change is checked by it.

