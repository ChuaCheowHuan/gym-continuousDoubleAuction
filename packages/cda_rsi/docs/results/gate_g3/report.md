# Gate search gate_g3

Plan sha256 `7eb08ad1b4d4`, evaluator digest `57a4355c`, model sha256 `038b90367c4a`. 200 evaluations on the tuning episodes (fitness = edge - penalty x no-harm shortfall, less the idle penalty).

## Search, best point per generation

| gen | fitness | edge | no-harm | trades/ep | point |
|---|---|---|---|---|---|
| 0 | +0.0186% | +0.0588% | -0.0090% | 74.9 | `{"threshold": 2.3243, "contracts": 7, "max_position": 137, "gate_window": 44, "min_prints": 1.5054, "warmup": 21, "persist": 2, "flatten_last": 9}` |
| 1 | +0.0545% | +0.0545% | -0.0032% | 44.8 | `{"threshold": 2.5561, "contracts": 9, "max_position": 200, "gate_window": 57, "min_prints": 1.7822, "warmup": 19, "persist": 3, "flatten_last": 8}` |
| 2 | +0.0549% | +0.0700% | -0.0065% | 41.9 | `{"threshold": 2.9528, "contracts": 8, "max_position": 169, "gate_window": 49, "min_prints": 1.8455, "warmup": 25, "persist": 2, "flatten_last": 4}` |
| 3 | +0.0357% | +0.0357% | -0.0026% | 36.8 | `{"threshold": 3.0352, "contracts": 9, "max_position": 151, "gate_window": 60, "min_prints": 1.1049, "warmup": 19, "persist": 4, "flatten_last": 8}` |
| 4 | +0.0401% | +0.0401% | -0.0022% | 22.1 | `{"threshold": 3.0964, "contracts": 6, "max_position": 113, "gate_window": 64, "min_prints": 1.7213, "warmup": 18, "persist": 4, "flatten_last": 0}` |
| 5 | +0.0356% | +0.0356% | -0.0025% | 49.8 | `{"threshold": 3.4634, "contracts": 7, "max_position": 183, "gate_window": 41, "min_prints": 1.3439, "warmup": 26, "persist": 2, "flatten_last": 16}` |
| 6 | +0.0451% | +0.0451% | -0.0043% | 52.2 | `{"threshold": 3.0657, "contracts": 3, "max_position": 142, "gate_window": 62, "min_prints": 1.3635, "warmup": 16, "persist": 2, "flatten_last": 7}` |
| 7 | +0.0634% | +0.0649% | -0.0051% | 65.0 | `{"threshold": 3.305, "contracts": 5, "max_position": 198, "gate_window": 55, "min_prints": 1.7212, "warmup": 19, "persist": 1, "flatten_last": 12}` |
| 8 | +0.0497% | +0.0497% | -0.0022% | 43.6 | `{"threshold": 3.3994, "contracts": 6, "max_position": 199, "gate_window": 61, "min_prints": 1.5925, "warmup": 20, "persist": 2, "flatten_last": 7}` |
| 9 | +0.0581% | +0.0581% | -0.0037% | 52.0 | `{"threshold": 3.019, "contracts": 7, "max_position": 164, "gate_window": 50, "min_prints": 1.6043, "warmup": 19, "persist": 2, "flatten_last": 9}` |
| 10 | +0.0385% | +0.0385% | -0.0010% | 44.6 | `{"threshold": 3.3767, "contracts": 6, "max_position": 189, "gate_window": 51, "min_prints": 1.6564, "warmup": 18, "persist": 2, "flatten_last": 18}` |
| 11 | +0.0436% | +0.0436% | -0.0025% | 26.2 | `{"threshold": 3.9267, "contracts": 7, "max_position": 194, "gate_window": 61, "min_prints": 1.6822, "warmup": 25, "persist": 2, "flatten_last": 0}` |
| 12 | +0.0380% | +0.0380% | -0.0031% | 22.2 | `{"threshold": 3.7146, "contracts": 10, "max_position": 200, "gate_window": 34, "min_prints": 1.9689, "warmup": 23, "persist": 2, "flatten_last": 0}` |
| 13 | +0.0463% | +0.0463% | -0.0045% | 30.0 | `{"threshold": 3.1929, "contracts": 5, "max_position": 200, "gate_window": 43, "min_prints": 2.028, "warmup": 23, "persist": 2, "flatten_last": 3}` |
| 14 | +0.0560% | +0.0560% | -0.0032% | 29.6 | `{"threshold": 2.9914, "contracts": 6, "max_position": 174, "gate_window": 42, "min_prints": 1.8391, "warmup": 22, "persist": 3, "flatten_last": 1}` |
| 15 | +0.0533% | +0.0560% | -0.0053% | 32.3 | `{"threshold": 3.3486, "contracts": 6, "max_position": 196, "gate_window": 63, "min_prints": 1.8107, "warmup": 23, "persist": 2, "flatten_last": 0}` |
| 16 | +0.0484% | +0.0484% | -0.0046% | 29.0 | `{"threshold": 3.1521, "contracts": 7, "max_position": 198, "gate_window": 63, "min_prints": 2.0622, "warmup": 20, "persist": 2, "flatten_last": 3}` |
| 17 | +0.0516% | +0.0516% | -0.0042% | 30.8 | `{"threshold": 2.7261, "contracts": 7, "max_position": 175, "gate_window": 57, "min_prints": 1.9682, "warmup": 13, "persist": 3, "flatten_last": 3}` |
| 18 | +0.0543% | +0.0600% | -0.0056% | 62.5 | `{"threshold": 2.1448, "contracts": 6, "max_position": 188, "gate_window": 56, "min_prints": 1.6371, "warmup": 16, "persist": 3, "flatten_last": 9}` |
| 19 | +0.0574% | +0.0574% | -0.0043% | 40.4 | `{"threshold": 2.7048, "contracts": 8, "max_position": 199, "gate_window": 56, "min_prints": 1.7622, "warmup": 17, "persist": 3, "flatten_last": 4}` |

## Holdout: the official validation episodes, scored once

Best point `{"threshold": 3.305, "contracts": 5, "max_position": 198, "gate_window": 55, "min_prints": 1.7212, "warmup": 19, "persist": 1, "flatten_last": 12}` (search fitness +0.0634%).

| seat | edge | no-harm |
|---|---|---|
| **best point** | +0.0564% | -0.0066% |
| predictor_10dec | +0.0705% | -0.1946% |
| hand_gate_7dec | +0.0849% | -0.0780% |
| best_gate_open | +0.0543% | -0.0655% |

Sanity gate: pass (vs passive +0.0564%, p 0.000964; vs random +0.0939%, p 4.16e-05). Candidate rule (edge >= 0.03%, no-harm >= -margin): pass. **Holdout PASSED.**

## Fresh-seed replication

alpha 0.0125 (4 arms counted).

| salt | passed | edge vs passive | p | edge vs random | p | no-harm |
|---|---|---|---|---|---|---|
| 6 | no | +0.0448% | 0.0274 | +0.0871% | 0.00077 | -0.0059% |
| 7 | no | +0.0249% | 0.0834 | +0.0702% | 0.000478 | -0.0034% |
| 8 | no | +0.0428% | 0.0234 | +0.0883% | 0.000459 | -0.0036% |
| 9 | yes | +0.0550% | 0.00366 | +0.0958% | 3.99e-05 | -0.0073% |
| 10 | no | +0.0191% | 0.189 | +0.0714% | 0.0053 | -0.0050% |

**Not replicated.**
