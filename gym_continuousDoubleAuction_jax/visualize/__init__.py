"""Plotting and inspection for a finished run: the counterpart of gym-CDA's `visualize/`.

The per-episode charts read the per-step Parquet record, which the JAX run writes in the same schema
as the reference's (`train/episode_record.py`, Phase 5e). Those modules (`episode_data`,
`visualize_nav`, `visualize_orderbook`, `visualize_rewards`, `visualize_execution` and the two
`inspect_latest_episode*` scripts) are copies of the deprecated RLlib package's, with their imports
pointed at this package: they used to be re-exported from it, which made that package a run-time
dependency of this one. `visualize_orderbook` takes the observation layout from this package's
`state_helper`. `test/test_visualize.py` draws a JAX episode through them and checks that the
reference's loader reads it the same way. The three that read something else were always this
package's: `visualize_modules` (module ids named by this package's `policy_handler`, with no Ray or
torch import), `visualize_training` (the JAX run's `progress.jsonl`, whose record differs from
RLlib's result dict) and `run_all`. Register entry 54.

Importing a chart pulls in matplotlib and pandas (the `[plot]` extra), so this file imports nothing.
"""
