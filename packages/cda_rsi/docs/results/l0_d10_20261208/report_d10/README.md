# L0 arm D10 (strong no-information end charge) vs D9

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-08T15:28:53Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D9 (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D10 | **fail** at look 1 | 3 | +0.3975% | 0.2760% | 0.065 | 0/3 (need 2) | +0.2622% (3/3, 0.121) | +0.0507% (1/3, 0.39) | +0.3816% (3/3, 0.0646) |
| D9 | **fail** at look 1 | 3 | +0.0159% | 0.0527% | 0.327 | 0/3 (need 2) | -0.1194% (0/3, 0.97) | -0.3309% (0/3, 0.996) | - |
| D6-noaux | **fail** at look 1 | 3 | +0.0202% | 0.0183% | 0.0975 | 0/3 (need 2) | -0.1150% (0/3, 0.996) | -0.3265% (0/3, 0.999) | +0.0044% (1/3, 0.453) |
| D7q | **fail** at look 1 | 3 | -0.0083% | 0.0554% | 0.59 | 0/3 (need 2) | -0.1435% (0/3, 0.977) | -0.3550% (0/3, 0.996) | -0.0241% (1/3, 0.633) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D10 | seed0 | 489 | 1001472 | +0.2424% | policy_0 +0.5201%, policy_1 -0.0353% | -0.4864% | -0.1220% | 0/6 | - |
| D10 | seed1 | 489 | 1001472 | +0.7161% | policy_0 +0.6696%, policy_1 +0.7626% | -0.3600% | +0.1781% | 0/6 | - |
| D10 | seed2 | 489 | 1001472 | +0.2340% | policy_0 +0.6290%, policy_1 -0.1611% | -0.1036% | +0.0652% | 0/6 | - |
| D9 | seed0 | 489 | 1001472 | +0.0568% | policy_0 +0.1857%, policy_1 -0.0721% | -0.2750% | -0.1091% | 0/6 | - |
| D9 | seed1 | 489 | 1001472 | +0.0344% | policy_0 -0.0057%, policy_1 +0.0745% | -0.1301% | -0.0478% | 0/6 | - |
| D9 | seed2 | 489 | 1001472 | -0.0435% | policy_0 -0.0800%, policy_1 -0.0070% | -0.1062% | -0.0749% | 0/6 | - |
| D6-noaux | seed0 | 489 | 1001472 | +0.0348% | policy_0 +0.0366%, policy_1 +0.0330% | -0.3431% | -0.1541% | 0/6 | - |
| D6-noaux | seed1 | 489 | 1001472 | -0.0003% | policy_0 -0.0055%, policy_1 +0.0050% | -0.0824% | -0.0413% | 0/6 | - |
| D6-noaux | seed2 | 489 | 1001472 | +0.0262% | policy_0 +0.0493%, policy_1 +0.0030% | -0.1028% | -0.0383% | 0/6 | - |
| D7q | seed0 | 489 | 1001472 | -0.0359% | policy_0 -0.0447%, policy_1 -0.0271% | -0.2890% | -0.1624% | 0/6 | - |
| D7q | seed1 | 489 | 1001472 | -0.0444% | policy_0 -0.0010%, policy_1 -0.0879% | -0.5610% | -0.3027% | 0/6 | - |
| D7q | seed2 | 489 | 1001472 | +0.0555% | policy_0 +0.0549%, policy_1 +0.0561% | -0.7260% | -0.3352% | 0/6 | - |

## Notes

- Copied verbatim from Huan's PC (`rsi_runs\out\p_20261206\report_d10\README.md`); only the seed-plan link was re-pointed for this folder.
- cda_rsi 70a9d9b (PR 83), GPU learner, 3 seeds at once, 489 iterations (1,001,472 env steps) each, no stop or resume; 3153-3515 s of training per seed.
- Seed plan: fail at look 1. See [../README.md](../README.md).
