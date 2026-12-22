"""Plotting and inspection for a finished run: the counterpart of gym-CDA's `visualize/`.

The per-episode charts read the per-step Parquet record, which the JAX run writes in the same schema
as gym-CDA's (`train/episode_record.py`, Phase 5e). Those modules therefore are gym-CDA's own,
re-exported (`_shared.py`): one definition of each chart, so the two implementations cannot drift, and
a JAX episode and a gym-CDA episode are drawn by the same code. The three that read something else are
this package's: `visualize_modules` (module ids named by this package's `policy_handler`, with no Ray
or torch import), `visualize_training` (the JAX run's `progress.jsonl`, whose record differs from RLlib's
result dict) and `run_all`. Register entry 54.

Importing a chart pulls in matplotlib and pandas (the `[plot]` extra), so this file imports nothing.
"""
