# L0 arm D6 and its ablation

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-07T19:48:02Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D6-noaux (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D6 | **fail** at look 1 | 3 | +0.0081% | 0.0141% | 0.213 | 0/3 (need 2) | -0.1271% (0/3, 0.998) | -0.3386% (0/3, 1) | -0.0121% (1/3, 0.845) |
| D6-noaux | **fail** at look 1 | 3 | +0.0202% | 0.0183% | 0.0975 | 0/3 (need 2) | -0.1150% (0/3, 0.996) | -0.3265% (0/3, 0.999) | - |
| D5 | **fail** at look 1 | 3 | +0.0909% | 0.0042% | 0.000353 | 0/3 (need 2) | -0.0444% (0/3, 0.999) | -0.2559% (0/3, 1) | +0.0706% (3/3, 0.01) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D6 | seed0 | 489 | 1001472 | +0.0242% | policy_0 -0.0014%, policy_1 +0.0499% | -0.4008% | -0.1883% | 0/6 | - |
| D6 | seed1 | 489 | 1001472 | +0.0024% | policy_0 +0.0143%, policy_1 -0.0095% | -0.5360% | -0.2668% | 0/6 | - |
| D6 | seed2 | 489 | 1001472 | -0.0023% | policy_0 -0.0015%, policy_1 -0.0030% | -0.0608% | -0.0315% | 0/6 | - |
| D6-noaux | seed0 | 489 | 1001472 | +0.0348% | policy_0 +0.0366%, policy_1 +0.0330% | -0.3431% | -0.1541% | 0/6 | - |
| D6-noaux | seed1 | 489 | 1001472 | -0.0003% | policy_0 -0.0055%, policy_1 +0.0050% | -0.0824% | -0.0413% | 0/6 | - |
| D6-noaux | seed2 | 489 | 1001472 | +0.0262% | policy_0 +0.0493%, policy_1 +0.0030% | -0.1028% | -0.0383% | 0/6 | - |
| D5 | seed0 | 489 | 1001472 | +0.0884% | policy_0 +0.0924%, policy_1 +0.0844% | -0.0369% | +0.0258% | 0/6 | - |
| D5 | seed1 | 489 | 1001472 | +0.0885% | policy_0 +0.0828%, policy_1 +0.0941% | -0.0975% | -0.0045% | 0/6 | - |
| D5 | seed2 | 489 | 1001472 | +0.0957% | policy_0 +0.0884%, policy_1 +0.1030% | -0.0843% | +0.0057% | 0/6 | - |

## Notes

- Commits: gym-CDA editable master install on the PC; cda_rsi `0b6be04`. GPU learner.
- Training: 1,001,472 env steps per seed, 3 seeds at once. D6 stopped near iteration 320 when the PC restarted and resumed from the iteration-294 checkpoint (iterations 295-320 retrained); D6-noaux had no stops.
- Files left on the PC: per-seed `curve.jsonl`, `curve.png` under `rsi_runs/out/p_20261206/l0/`.
