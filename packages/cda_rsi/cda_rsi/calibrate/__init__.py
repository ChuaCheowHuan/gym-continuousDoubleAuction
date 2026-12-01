"""Phase 1b (plan §7.1.2): fit the exogenous market's background traders to recorded books.

- `series`: a book sampled once per step, from a recording, a replay CSV or the simulator.
- `stats`: the stylized facts compared (spread, depth, order flow, trades, returns, clustering,
  order-flow imbalance).
- `distance`: the target (per-day statistics) and the standardised distance to it; gate (a).
- `fit`: the CMA-ES search over `curriculum/regimes.KEYS`, the held-out check, the data rule.
- `cli`: `python -m cda_rsi.calibrate stats | fit | check | train-args | gate-b | report`.
"""
