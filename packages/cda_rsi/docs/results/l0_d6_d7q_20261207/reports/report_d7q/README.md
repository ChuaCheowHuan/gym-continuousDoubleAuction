# L0 arm D7q (quiet-market position charge) vs D7

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-08T00:50:48Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D7 (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D7q | **fail** at look 1 | 3 | -0.0083% | 0.0554% | 0.59 | 0/3 (need 2) | -0.1435% (0/3, 0.977) | -0.3550% (0/3, 0.996) | -0.0077% (2/3, 0.593) |
| D7 | **fail** at look 1 | 3 | -0.0006% | 0.0397% | 0.509 | 0/3 (need 2) | -0.1359% (0/3, 0.986) | -0.3474% (0/3, 0.998) | - |
| D6 | **fail** at look 1 | 3 | +0.0081% | 0.0141% | 0.213 | 0/3 (need 2) | -0.1271% (0/3, 0.998) | -0.3386% (0/3, 1) | +0.0087% (1/3, 0.358) |
| D5 | **fail** at look 1 | 3 | +0.0909% | 0.0042% | 0.000353 | 0/3 (need 2) | -0.0444% (0/3, 0.999) | -0.2559% (0/3, 1) | +0.0915% (3/3, 0.0267) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D7q | seed0 | 489 | 1001472 | -0.0359% | policy_0 -0.0447%, policy_1 -0.0271% | -0.2890% | -0.1624% | 0/6 | - |
| D7q | seed1 | 489 | 1001472 | -0.0444% | policy_0 -0.0010%, policy_1 -0.0879% | -0.5610% | -0.3027% | 0/6 | - |
| D7q | seed2 | 489 | 1001472 | +0.0555% | policy_0 +0.0549%, policy_1 +0.0561% | -0.7260% | -0.3352% | 0/6 | - |
| D7 | seed0 | 489 | 1001472 | +0.0256% | policy_0 +0.0553%, policy_1 -0.0041% | -0.4353% | -0.2049% | 0/6 | - |
| D7 | seed1 | 489 | 1001472 | -0.0463% | policy_0 -0.0557%, policy_1 -0.0368% | -0.3230% | -0.1846% | 0/6 | - |
| D7 | seed2 | 489 | 1001472 | +0.0189% | policy_0 +0.0288%, policy_1 +0.0090% | -0.1234% | -0.0523% | 0/6 | - |
| D6 | seed0 | 489 | 1001472 | +0.0242% | policy_0 -0.0014%, policy_1 +0.0499% | -0.4008% | -0.1883% | 0/6 | - |
| D6 | seed1 | 489 | 1001472 | +0.0024% | policy_0 +0.0143%, policy_1 -0.0095% | -0.5360% | -0.2668% | 0/6 | - |
| D6 | seed2 | 489 | 1001472 | -0.0023% | policy_0 -0.0015%, policy_1 -0.0030% | -0.0608% | -0.0315% | 0/6 | - |
| D5 | seed0 | 489 | 1001472 | +0.0884% | policy_0 +0.0924%, policy_1 +0.0844% | -0.0369% | +0.0258% | 0/6 | - |
| D5 | seed1 | 489 | 1001472 | +0.0885% | policy_0 +0.0828%, policy_1 +0.0941% | -0.0975% | -0.0045% | 0/6 | - |
| D5 | seed2 | 489 | 1001472 | +0.0957% | policy_0 +0.0884%, policy_1 +0.1030% | -0.0843% | +0.0057% | 0/6 | - |

## Notes

- Commits: gym-CDA editable master install on the PC; cda_rsi `0bebfac` (D7, D7q). GPU learner.
- Training: 1,001,472 env steps per seed, 3 seeds at once, no stops.
- Files left on the PC: per-seed `curve.jsonl`, `curve.png` under `rsi_runs/out/p_20261206/l0/`.
