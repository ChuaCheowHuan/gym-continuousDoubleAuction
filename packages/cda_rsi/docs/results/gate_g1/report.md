# Gate search gate_g1

Plan sha256 `0b19d33e279b`, evaluator digest `e3236fbf`, model sha256 `472890ac2caf`. 200 evaluations on the tuning episodes (fitness = edge - penalty x no-harm shortfall, less the idle penalty).

## Search, best point per generation

| gen | fitness | edge | no-harm | trades/ep | point |
|---|---|---|---|---|---|
| 0 | +0.0745% | +0.0745% | +0.0160% | 86.1 | `{"threshold": 1.3458, "contracts": 6, "max_position": 200, "gate_window": 14, "min_prints": 1.4794, "warmup": 9, "persist": 1, "flatten_last": 0}` |
| 1 | +0.0501% | +0.0501% | -0.0044% | 71.2 | `{"threshold": 1.6282, "contracts": 9, "max_position": 198, "gate_window": 13, "min_prints": 1.3421, "warmup": 9, "persist": 1, "flatten_last": 63}` |
| 2 | +0.0539% | +0.0539% | -0.0047% | 67.5 | `{"threshold": 1.724, "contracts": 9, "max_position": 135, "gate_window": 8, "min_prints": 1.559, "warmup": 15, "persist": 1, "flatten_last": 39}` |
| 3 | +0.0713% | +0.0827% | -0.0157% | 79.0 | `{"threshold": 1.7232, "contracts": 9, "max_position": 140, "gate_window": 10, "min_prints": 1.0424, "warmup": 20, "persist": 1, "flatten_last": 0}` |
| 4 | +0.0576% | +0.0576% | +0.0213% | 68.1 | `{"threshold": 1.5574, "contracts": 9, "max_position": 174, "gate_window": 17, "min_prints": 1.805, "warmup": 11, "persist": 1, "flatten_last": 0}` |
| 5 | +0.0632% | +0.0632% | -0.0073% | 86.4 | `{"threshold": 1.4336, "contracts": 10, "max_position": 125, "gate_window": 8, "min_prints": 1.1636, "warmup": 12, "persist": 1, "flatten_last": 30}` |
| 6 | +0.0706% | +0.0706% | +0.0083% | 87.2 | `{"threshold": 1.151, "contracts": 8, "max_position": 199, "gate_window": 13, "min_prints": 1.5021, "warmup": 31, "persist": 1, "flatten_last": 0}` |
| 7 | +0.0760% | +0.0760% | -0.0001% | 81.0 | `{"threshold": 1.6969, "contracts": 8, "max_position": 195, "gate_window": 10, "min_prints": 1.1208, "warmup": 25, "persist": 1, "flatten_last": 2}` |
| 8 | +0.0679% | +0.0679% | +0.0126% | 82.6 | `{"threshold": 1.6227, "contracts": 7, "max_position": 177, "gate_window": 33, "min_prints": 1.1439, "warmup": 30, "persist": 1, "flatten_last": 11}` |
| 9 | +0.0729% | +0.0729% | +0.0029% | 72.3 | `{"threshold": 1.9511, "contracts": 5, "max_position": 154, "gate_window": 32, "min_prints": 1.0001, "warmup": 22, "persist": 1, "flatten_last": 0}` |
| 10 | +0.0768% | +0.0768% | +0.0002% | 101.7 | `{"threshold": 1.0536, "contracts": 9, "max_position": 181, "gate_window": 24, "min_prints": 1.0484, "warmup": 27, "persist": 1, "flatten_last": 3}` |
| 11 | +0.0782% | +0.0873% | -0.0145% | 99.8 | `{"threshold": 1.1563, "contracts": 8, "max_position": 178, "gate_window": 15, "min_prints": 0.8702, "warmup": 30, "persist": 1, "flatten_last": 0}` |
| 12 | +0.0791% | +0.0791% | -0.0064% | 108.8 | `{"threshold": 0.8272, "contracts": 8, "max_position": 169, "gate_window": 13, "min_prints": 1.1297, "warmup": 28, "persist": 1, "flatten_last": 1}` |
| 13 | +0.0823% | +0.0823% | -0.0028% | 109.5 | `{"threshold": 0.7134, "contracts": 10, "max_position": 175, "gate_window": 11, "min_prints": 1.2175, "warmup": 30, "persist": 1, "flatten_last": 0}` |
| 14 | +0.0857% | +0.0857% | -0.0064% | 93.8 | `{"threshold": 1.2244, "contracts": 6, "max_position": 188, "gate_window": 17, "min_prints": 1.0741, "warmup": 30, "persist": 1, "flatten_last": 0}` |
| 15 | +0.0859% | +0.0859% | -0.0007% | 86.2 | `{"threshold": 1.366, "contracts": 9, "max_position": 145, "gate_window": 16, "min_prints": 1.0991, "warmup": 32, "persist": 1, "flatten_last": 1}` |
| 16 | +0.0853% | +0.0861% | -0.0104% | 95.8 | `{"threshold": 1.0929, "contracts": 8, "max_position": 121, "gate_window": 18, "min_prints": 0.9602, "warmup": 31, "persist": 1, "flatten_last": 0}` |
| 17 | +0.0813% | +0.0820% | -0.0103% | 103.6 | `{"threshold": 0.9013, "contracts": 9, "max_position": 121, "gate_window": 20, "min_prints": 0.9707, "warmup": 31, "persist": 1, "flatten_last": 2}` |
| 18 | +0.0895% | +0.0928% | -0.0117% | 86.5 | `{"threshold": 1.2335, "contracts": 9, "max_position": 107, "gate_window": 25, "min_prints": 1.0463, "warmup": 32, "persist": 1, "flatten_last": 0}` |
| 19 | +0.0820% | +0.0820% | -0.0052% | 83.0 | `{"threshold": 1.4577, "contracts": 10, "max_position": 117, "gate_window": 31, "min_prints": 1.0802, "warmup": 31, "persist": 1, "flatten_last": 2}` |

## Holdout: the official validation episodes, scored once

Best point `{"threshold": 1.2335, "contracts": 9, "max_position": 107, "gate_window": 25, "min_prints": 1.0463, "warmup": 32, "persist": 1, "flatten_last": 0}` (search fitness +0.0895%).

| seat | edge | no-harm |
|---|---|---|
| **best point** | +0.1181% | -0.0111% |
| predictor_10dec | +0.1353% | -0.1938% |
| hand_gate_7dec | +0.1302% | +0.0048% |
| best_gate_open | +0.1162% | -0.2444% |

Sanity gate: fail (vs passive +0.1181%, p 7.27e-05; vs random +0.1569%, p 8.69e-05). Candidate rule (edge >= 0.03%, no-harm >= -margin): fail. **Holdout FAILED.**

## Fresh-seed replication

Not run (it runs only after a holdout pass).
