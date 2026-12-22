"""Reward-free scoring of what an observation encoder has learned to represent: the counterpart of
gym-CDA's `train/probe/` (docs/23_probe_harness.md describes the method; it is the same here).

Freeze an encoder, fit a ridge readout from its latents to a public quantity a few steps in the future
(the midpoint return, the spread change, the depth imbalance) and score it held out. No policy, no
reward, no value function. Three feature sets are scored on identical rows: `raw` (the floor), the
architecture untrained, and the same with trained weights from a checkpoint.

  corpus    the observation stream, from random-agent rollouts of the JAX exchange or from the episode record
  targets   the public microstructure quantities and the episode-boundary masking
  features  raw observations and frozen latents (the `mlp` only)
  probe     the ridge readout, its splits and its metrics
  rank      effective rank of a feature set
  report    the (feature set x target) matrix and its rendering

targets, probe, rank and report are gym-CDA's code with their import lines changed (gym-CDA's pull in
RLlib through the encoder package); `test_probe.py` runs both on the same arrays and asserts equal
results, so they cannot drift unnoticed. Run it: `python -m gym_continuousDoubleAuction_jax.train.probe`.
"""
