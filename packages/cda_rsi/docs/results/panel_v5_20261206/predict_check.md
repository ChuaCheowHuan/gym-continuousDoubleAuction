# Can public data predict the hidden price? 2026-12-06 (scratch, unfrozen)

Ridge on the 13 public features of `cda_rsi.baseline` (tape flows, book imbalance, spread, mid move, time left), target = expected settlement minus mid in ticks. Passive recorder, 64 episodes per market (seeds 7,000,000+, split 32/16/16 by episode), validation opponents. Then the `predictor` seat (market orders when |prediction| > threshold) scored in the same market, 4 validation opponents x 8 episodes. Script `predict_check.py`, raw `predict_check.json`, models `model_*.json`.

| market | held-out R² | mispricing sd (ticks) | share of steps with \|prediction\| > 2 ticks | sign right when \|prediction\| > 2 | predictor score, threshold 1 / 2 / 3 ticks | oracle (dial sweep) |
|---|---|---|---|---|---|---|
| today (lag 0, vol 1) | 0.43 | 1.4 | 5% | 99% | +0.004% / +0.002% / -0.000% (p 0.16 / 0.07 / 0.71) | +0.006..0.013% |
| lag 4, vol 4 | 0.28 | 4.8 | 35% | 85% | +0.088% / +0.109% / **+0.119%** (p 0.038 / 0.013 / 0.006) | +0.22% |
| lag 16, vol 4 | 0.09 | 7.2 | 37% | 68% | **+0.129%** / +0.109% / +0.063% (p 0.013 / 0.021 / 0.108) | +0.51% |

Contracts 5 and 10 scored identically (same numbers), so only one size is shown.

Caveats: the threshold was picked from three on the same cells (mild selection); 8 episodes per cell; not frozen; one seed set.

Reading: in today's market the predictor is accurate but the mispricing rarely exceeds the cost of crossing the spread, so it earns nothing. In the lag 4 / 4x volatility market the mispricing is about 3.5x larger, a third of steps clear 2 ticks, and a plain linear rule on public data earns about half the oracle's ceiling (+0.12% vs +0.22%), roughly 30x today's whole oracle ceiling.
