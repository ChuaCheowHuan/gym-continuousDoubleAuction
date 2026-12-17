# L0 arm D7 (market activity as an input) vs D6

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-07T21:05:14Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D6 (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D7 | **fail** at look 1 | 3 | -0.0006% | 0.0397% | 0.509 | 0/3 (need 2) | -0.1359% (0/3, 0.986) | -0.3474% (0/3, 0.998) | -0.0087% (2/3, 0.642) |
| D6 | **fail** at look 1 | 3 | +0.0081% | 0.0141% | 0.213 | 0/3 (need 2) | -0.1271% (0/3, 0.998) | -0.3386% (0/3, 1) | - |
| D6-noaux | **fail** at look 1 | 3 | +0.0202% | 0.0183% | 0.0975 | 0/3 (need 2) | -0.1150% (0/3, 0.996) | -0.3265% (0/3, 0.999) | +0.0121% (2/3, 0.155) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D7 | seed0 | 489 | 1001472 | +0.0256% | policy_0 +0.0553%, policy_1 -0.0041% | -0.4353% | -0.2049% | 0/6 | - |
| D7 | seed1 | 489 | 1001472 | -0.0463% | policy_0 -0.0557%, policy_1 -0.0368% | -0.3230% | -0.1846% | 0/6 | - |
| D7 | seed2 | 489 | 1001472 | +0.0189% | policy_0 +0.0288%, policy_1 +0.0090% | -0.1234% | -0.0523% | 0/6 | - |
| D6 | seed0 | 489 | 1001472 | +0.0242% | policy_0 -0.0014%, policy_1 +0.0499% | -0.4008% | -0.1883% | 0/6 | - |
| D6 | seed1 | 489 | 1001472 | +0.0024% | policy_0 +0.0143%, policy_1 -0.0095% | -0.5360% | -0.2668% | 0/6 | - |
| D6 | seed2 | 489 | 1001472 | -0.0023% | policy_0 -0.0015%, policy_1 -0.0030% | -0.0608% | -0.0315% | 0/6 | - |
| D6-noaux | seed0 | 489 | 1001472 | +0.0348% | policy_0 +0.0366%, policy_1 +0.0330% | -0.3431% | -0.1541% | 0/6 | - |
| D6-noaux | seed1 | 489 | 1001472 | -0.0003% | policy_0 -0.0055%, policy_1 +0.0050% | -0.0824% | -0.0413% | 0/6 | - |
| D6-noaux | seed2 | 489 | 1001472 | +0.0262% | policy_0 +0.0493%, policy_1 +0.0030% | -0.1028% | -0.0383% | 0/6 | - |

## Notes (fill in by hand)

- Commits: gym-CDA `?`, cda_rsi `?`; machine and learner (GPU or CPU).
- Training: steps per seed, seeds at once, any stop and resume.
- Warm start (D1, D2): the clone's category accuracy against the majority action.
- Files left on the PC (per-seed `curve.jsonl`, `curve.png`).
- What it means, and the next step the seed plan allows.
