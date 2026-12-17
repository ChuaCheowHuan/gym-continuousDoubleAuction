"""Phase 2 (plan §7 P2): the L1 curriculum.

Two proposers change what the agents train against, between training generations:

- `meta`: a PSRO-style opponent population. Every generation's trainable modules join it; a
  payoff matrix between its members is solved for a Nash mixture, and the opponent seats of the
  next generation are drawn from that mixture (`extension`).
- `regimes`: a market-regime generator (POET / MAESTRO style). It mutates the exogenous market's
  settings and keeps the markets that are neither solved nor impossible for the current agent,
  measured as regret against a scripted informed trader (`learnability`).

`cda_rsi.phase2` runs them around gym-CDA's trainer and compares them with the fixed league.
"""
