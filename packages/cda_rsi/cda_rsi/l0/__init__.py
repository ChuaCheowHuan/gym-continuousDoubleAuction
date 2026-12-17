"""Priority 2: make L0 (one PPO league) learn to trade in the exogenous market (docs/l0.md).

The 2.05M-step curve showed three causes of the collapse to passing (docs/sanity_gate.md):
orders of about 500 contracts against 20 a level, entropy gone within 16 of 1,000 iterations,
and no order-flow signal. This package holds the training arms that address them, as gym-CDA
config overrides (`arms`), plus what the arms need beyond config:

- `warmstart`: behaviour cloning of a Priority 1 rule into the PPO module, loaded through
  gym-CDA's `init_weights_from`;
- `mispricing`: the `rsi_mispricing` gym-CDA extension (Priority 5): an auxiliary head that
  predicts expected settlement minus mid, a label only the simulator has;
- `speed`: the config-only throughput preset (Priority 3) and an env profiler.

Nothing here changes the evaluator. Scoring a trained arm uses `sanity_gate curve` as before.
"""
