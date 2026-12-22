# Phase 6: tooling and docs

Phase 6 is the counterpart of gym-CDA's `visualize/`, its probe harness and its numbered documents. It is split
the way Phase 5 was.

| Step | Scope | State |
| --- | --- | --- |
| 6a | `visualize/`: the per-episode charts, the module comparison, the training chart, `run_all` | **done below** |
| 6b | The probe harness: corpus, targets, features, probe, rank, report | not started |
| 6c | Docs that mirror gym-CDA's numbered documents | not started |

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
