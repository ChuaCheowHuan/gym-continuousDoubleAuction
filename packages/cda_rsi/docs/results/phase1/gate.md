# Phase 1 gate (16 seeds, 512 steps)

| Check | Result |
|---|---|
| Fundamental from the book, R² on held-out seeds | 0.849 (mid alone 0.834) |
| Same, no informed traders (control) | -0.274 (mid alone -0.273) |
| Mid vs fundamental correlation, per episode | 0.839 (control -0.073) |
| Fundamental from the book, both seats random | 0.705 |
| Mispricing from the agent's observation, R² | -0.557 (control -0.280) |
| Informed seat return | +0.037% ± 0.015 |
| Random seat return | -1.261% ± 0.288 |
| Passive seat return | +0.000% ± 0.000 |
| Informed − random, paired | +1.298%, t = 4.4, informed ahead on 15/16 seeds |
| NAV conservation | 0 violations in 24,576 steps |
| Replay of the BTC sample | 64 rows, 0 violations |

Background P&L at settlement, per episode (passive seat 0, random seat 1):

- market_makers: +7,705 ± 403
- informed_traders: +6,713 ± 2,119
- noise_traders: -4,333 ± 378
