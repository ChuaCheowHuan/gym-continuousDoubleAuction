# L0 arm D9 (panel bots in the no-information markets) vs D6-noaux

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-08T11:20:23Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D6-noaux (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D9 | **fail** at look 1 | 3 | +0.0159% | 0.0527% | 0.327 | 0/3 (need 2) | -0.1194% (0/3, 0.97) | -0.3309% (0/3, 0.996) | -0.0044% (2/3, 0.547) |
| D6-noaux | **fail** at look 1 | 3 | +0.0202% | 0.0183% | 0.0975 | 0/3 (need 2) | -0.1150% (0/3, 0.996) | -0.3265% (0/3, 0.999) | - |
| D6 | **fail** at look 1 | 3 | +0.0081% | 0.0141% | 0.213 | 0/3 (need 2) | -0.1271% (0/3, 0.998) | -0.3386% (0/3, 1) | -0.0121% (1/3, 0.845) |
| D7q | **fail** at look 1 | 3 | -0.0083% | 0.0554% | 0.59 | 0/3 (need 2) | -0.1435% (0/3, 0.977) | -0.3550% (0/3, 0.996) | -0.0285% (1/3, 0.779) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D9 | seed0 | 489 | 1001472 | +0.0568% | policy_0 +0.1857%, policy_1 -0.0721% | -0.2750% | -0.1091% | 0/6 | - |
| D9 | seed1 | 489 | 1001472 | +0.0344% | policy_0 -0.0057%, policy_1 +0.0745% | -0.1301% | -0.0478% | 0/6 | - |
| D9 | seed2 | 489 | 1001472 | -0.0435% | policy_0 -0.0800%, policy_1 -0.0070% | -0.1062% | -0.0749% | 0/6 | - |
| D6-noaux | seed0 | 489 | 1001472 | +0.0348% | policy_0 +0.0366%, policy_1 +0.0330% | -0.3431% | -0.1541% | 0/6 | - |
| D6-noaux | seed1 | 489 | 1001472 | -0.0003% | policy_0 -0.0055%, policy_1 +0.0050% | -0.0824% | -0.0413% | 0/6 | - |
| D6-noaux | seed2 | 489 | 1001472 | +0.0262% | policy_0 +0.0493%, policy_1 +0.0030% | -0.1028% | -0.0383% | 0/6 | - |
| D6 | seed0 | 489 | 1001472 | +0.0242% | policy_0 -0.0014%, policy_1 +0.0499% | -0.4008% | -0.1883% | 0/6 | - |
| D6 | seed1 | 489 | 1001472 | +0.0024% | policy_0 +0.0143%, policy_1 -0.0095% | -0.5360% | -0.2668% | 0/6 | - |
| D6 | seed2 | 489 | 1001472 | -0.0023% | policy_0 -0.0015%, policy_1 -0.0030% | -0.0608% | -0.0315% | 0/6 | - |
| D7q | seed0 | 489 | 1001472 | -0.0359% | policy_0 -0.0447%, policy_1 -0.0271% | -0.2890% | -0.1624% | 0/6 | - |
| D7q | seed1 | 489 | 1001472 | -0.0444% | policy_0 -0.0010%, policy_1 -0.0879% | -0.5610% | -0.3027% | 0/6 | - |
| D7q | seed2 | 489 | 1001472 | +0.0555% | policy_0 +0.0549%, policy_1 +0.0561% | -0.7260% | -0.3352% | 0/6 | - |

## Notes

- Copied verbatim from Huan's PC (`rsi_runs\out\p_20261206\report_d9\README.md`); only the seed-plan link was re-pointed for this folder.
- cda_rsi db9ae4a on Huan's PC, GPU learner, 3 seeds at once, 1,001,472 env steps each, no stops; trained 17:57-19:21 PC time (UTC+8), 2026-12-08.
- Seed plan: fail at look 1. See [../README.md](../README.md) for the reading.
