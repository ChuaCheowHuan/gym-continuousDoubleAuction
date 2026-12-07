# L0 arms D3, D4, D5 (anchored to the clone) vs D2 under panel version 5

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-07T14:56:08Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D2 (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D2 | incomplete (look 1: continue; run to 5 seeds) | 3 | +0.0239% | 0.0110% | 0.0318 | 3/3 (need 2) | -0.1113% (0/3, 0.998) | -0.3228% (0/3, 1) | - |
| D3 | **fail** at look 1 | 3 | +0.0980% | 0.0037% | 0.000237 | 0/3 (need 2) | -0.0372% (0/3, 0.998) | -0.2487% (0/3, 1) | +0.0741% (3/3, 0.00624) |
| D4 | **fail** at look 1 | 3 | +0.0993% | 0.0098% | 0.00162 | 0/3 (need 2) | -0.0360% (0/3, 0.988) | -0.2475% (0/3, 1) | +0.0754% (3/3, 0.00427) |
| D5 | **fail** at look 1 | 3 | +0.0909% | 0.0042% | 0.000353 | 0/3 (need 2) | -0.0444% (0/3, 0.999) | -0.2559% (0/3, 1) | +0.0670% (3/3, 0.00627) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D2 | seed0 | 489 | 1001472 | +0.0364% | policy_0 +0.0003%, policy_1 +0.0725% | -0.0285% | +0.0039% | 1/6 | 489/policy_1 |
| D2 | seed1 | 489 | 1001472 | +0.0160% | policy_0 +0.0423%, policy_1 -0.0103% | -0.0106% | +0.0027% | 2/6 | 441/policy_0, 489/policy_0 |
| D2 | seed2 | 489 | 1001472 | +0.0193% | policy_0 +0.0229%, policy_1 +0.0157% | -0.0102% | +0.0046% | 1/6 | 489/policy_0 |
| D3 | seed0 | 489 | 1001472 | +0.0939% | policy_0 +0.0690%, policy_1 +0.1187% | -0.0858% | +0.0040% | 0/6 | - |
| D3 | seed1 | 489 | 1001472 | +0.0993% | policy_0 +0.0934%, policy_1 +0.1052% | -0.0855% | +0.0069% | 0/6 | - |
| D3 | seed2 | 489 | 1001472 | +0.1009% | policy_0 +0.0944%, policy_1 +0.1074% | -0.0801% | +0.0104% | 0/6 | - |
| D4 | seed0 | 489 | 1001472 | +0.1013% | policy_0 +0.0971%, policy_1 +0.1054% | -0.0506% | +0.0253% | 0/6 | - |
| D4 | seed1 | 489 | 1001472 | +0.0886% | policy_0 +0.0769%, policy_1 +0.1003% | -0.0515% | +0.0186% | 0/6 | - |
| D4 | seed2 | 489 | 1001472 | +0.1080% | policy_0 +0.1127%, policy_1 +0.1033% | -0.0423% | +0.0328% | 0/6 | - |
| D5 | seed0 | 489 | 1001472 | +0.0884% | policy_0 +0.0924%, policy_1 +0.0844% | -0.0369% | +0.0258% | 0/6 | - |
| D5 | seed1 | 489 | 1001472 | +0.0885% | policy_0 +0.0828%, policy_1 +0.0941% | -0.0975% | -0.0045% | 0/6 | - |
| D5 | seed2 | 489 | 1001472 | +0.0957% | policy_0 +0.0884%, policy_1 +0.1030% | -0.0843% | +0.0057% | 0/6 | - |

## Notes (fill in by hand)

- Commits: gym-CDA `?`, cda_rsi `?`; machine and learner (GPU or CPU).
- Training: steps per seed, seeds at once, any stop and resume.
- Warm start (D1, D2): the clone's category accuracy against the majority action.
- Files left on the PC (per-seed `curve.jsonl`, `curve.png`).
- What it means, and the next step the seed plan allows.
