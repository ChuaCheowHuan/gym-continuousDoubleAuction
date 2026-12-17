# A5 + 20-lot cap on the sealed test split (evaluator 91dbb076)

One-time use of the test split, approved by Huan on 2026-12-06 after A5 + cap 20 passed seed-plan look 2 on validation. Protocol fixed in `prereg.json` before any test episode ran; script `p8_a5_test.py`; every scoring call is in `test_access.jsonl` (32 entries: passive, random, 30 rows). No retraining or tuning. Test split: 9 cells (opponents mm_wide, momentum_slow, meanrev_slow x regimes pro_rata, pro_rata_batch_fees, exo_jumpy_lagged), 8 episodes each.

**Decision: fail.** Per-seed score (mean of the two iteration-489 modules) is negative for all 5 seeds; mean -0.0725%, sd 0.0231%, one-sided t p 0.999 (needs < 0.025), Wilcoxon p 1.00, bootstrap p 1.00. Gate passes 0 of 30 rows (3 seeds needed). Passive scores exactly 0, random -0.1732%.

| seed | iteration | module | gate | score | vs passive p | vs random p |
|---|---|---|---|---|---|---|
| seed0 | 392 | policy_0 | fail | -0.0342% | 0.80 | 0.008 |
| seed0 | 392 | policy_1 | fail | -0.0671% | 0.84 | 0.063 |
| seed0 | 441 | policy_0 | fail | -0.0473% | 0.86 | 0.013 |
| seed0 | 441 | policy_1 | fail | -0.0685% | 0.86 | 0.05 |
| seed0 | 489 | policy_0 | fail | -0.0422% | 0.86 | 0.0089 |
| seed0 | 489 | policy_1 | fail | -0.0696% | 0.85 | 0.062 |
| seed1 | 392 | policy_0 | fail | -0.1073% | 0.89 | 0.21 |
| seed1 | 392 | policy_1 | fail | -0.0523% | 0.84 | 0.022 |
| seed1 | 441 | policy_0 | fail | -0.1057% | 0.89 | 0.2 |
| seed1 | 441 | policy_1 | fail | -0.0371% | 0.78 | 0.013 |
| seed1 | 489 | policy_0 | fail | -0.0750% | 0.84 | 0.099 |
| seed1 | 489 | policy_1 | fail | -0.0216% | 0.79 | 0.0023 |
| seed2 | 392 | policy_0 | fail | -0.1155% | 0.87 | 0.26 |
| seed2 | 392 | policy_1 | fail | -0.0951% | 0.88 | 0.15 |
| seed2 | 441 | policy_0 | fail | -0.1125% | 0.89 | 0.23 |
| seed2 | 441 | policy_1 | fail | -0.0791% | 0.85 | 0.11 |
| seed2 | 489 | policy_0 | fail | -0.1007% | 0.88 | 0.17 |
| seed2 | 489 | policy_1 | fail | -0.0866% | 0.92 | 0.077 |
| seed3 | 392 | policy_0 | fail | -0.0759% | 0.86 | 0.086 |
| seed3 | 392 | policy_1 | fail | -0.0135% | 0.68 | 0.0026 |
| seed3 | 441 | policy_0 | fail | -0.0650% | 0.85 | 0.046 |
| seed3 | 441 | policy_1 | fail | -0.0622% | 0.92 | 0.014 |
| seed3 | 489 | policy_0 | fail | -0.0759% | 0.87 | 0.068 |
| seed3 | 489 | policy_1 | fail | -0.0533% | 0.88 | 0.017 |
| seed4 | 392 | policy_0 | fail | -0.1291% | 0.94 | 0.26 |
| seed4 | 392 | policy_1 | fail | -0.1020% | 0.90 | 0.15 |
| seed4 | 441 | policy_0 | fail | -0.0897% | 0.92 | 0.086 |
| seed4 | 441 | policy_1 | fail | -0.0929% | 0.86 | 0.15 |
| seed4 | 489 | policy_0 | fail | -0.1072% | 0.92 | 0.17 |
| seed4 | 489 | policy_1 | fail | -0.0931% | 0.88 | 0.13 |

Per-cell mean over the 10 iteration-489 modules:

| regime | opponent | mean NAV return |
|---|---|---|
| exo_jumpy_lagged | meanrev_slow | +0.0069% |
| exo_jumpy_lagged | mm_wide | +0.0155% |
| exo_jumpy_lagged | momentum_slow | +0.0012% |
| pro_rata | meanrev_slow | -0.0001% |
| pro_rata | mm_wide | -0.0288% |
| pro_rata | momentum_slow | -0.1308% |
| pro_rata_batch_fees | meanrev_slow | +0.0169% |
| pro_rata_batch_fees | mm_wide | -0.0251% |
| pro_rata_batch_fees | momentum_slow | -0.5082% |
