# L0 arms D0, D1, D2 under panel version 5

Evaluator `25f2d3f7`. Written by `python -m cda_rsi.l0 report` at 2026-12-06T09:16:19Z from each arm's `sanity_gate curve` output; the numbers below are copied, not re-scored.

A seed's score is the mean edge score of its modules at its final scored iteration; it passed the gate if any of its scored checkpoints passed `sanity_gate` (beats passive and random on the edge cells, no harm on the no-harm cells). The seed plan ([seed_plan.md](../../seed_plan.md)) decides; the reference columns do not.

Reference edge scores: passive +0.0000%, random -0.0388%, predictor +0.1353%, oracle (oracle(contracts=6,threshold=1.0)) +0.3468%.

## Verdicts

| Arm | Seed plan | Seeds | Mean edge | sd | t p | Gate passes | vs predictor (above, p) | vs oracle (above, p) | vs D0 (wins, p) |
|---|---|---|---|---|---|---|---|---|---|
| D0 | **fail** at look 1 | 3 | -0.0110% | 0.0264% | 0.728 | 0/3 (need 2) | -0.1463% (0/3, 0.995) | -0.3578% (0/3, 0.999) | - |
| D1 | incomplete (look 1: continue; run to 5 seeds) | 3 | +0.0045% | 0.0038% | 0.0855 | 1/3 (need 2) | -0.1307% (0/3, 1) | -0.3422% (0/3, 1) | +0.0156% (2/3, 0.226) |
| D2 | incomplete (look 1: continue; run to 5 seeds) | 3 | +0.0239% | 0.0110% | 0.0318 | 3/3 (need 2) | -0.1113% (0/3, 0.998) | -0.3228% (0/3, 1) | +0.0349% (3/3, 0.0685) |

## Seeds

| Arm | Seed | Iteration | Env steps | Edge score | Per module | No-harm vs passive | Overall | Rows passed | Passed at |
|---|---|---|---|---|---|---|---|---|---|
| D0 | seed0 | 489 | 1001472 | -0.0056% | policy_0 -0.0083%, policy_1 -0.0029% | -0.1359% | -0.0707% | 0/6 | - |
| D0 | seed1 | 489 | 1001472 | -0.0397% | policy_0 -0.0731%, policy_1 -0.0063% | -0.7271% | -0.3834% | 0/6 | - |
| D0 | seed2 | 489 | 1001472 | +0.0122% | policy_0 -0.0139%, policy_1 +0.0383% | -0.1607% | -0.0742% | 0/6 | - |
| D1 | seed0 | 489 | 1001472 | +0.0070% | policy_0 +0.0102%, policy_1 +0.0038% | -0.0080% | -0.0005% | 5/6 | 392/policy_1, 441/policy_0, 441/policy_1, 489/policy_0, 489/policy_1 |
| D1 | seed1 | 489 | 1001472 | +0.0064% | policy_0 +0.0127%, policy_1 +0.0001% | -0.0108% | -0.0022% | 0/6 | - |
| D1 | seed2 | 489 | 1001472 | +0.0002% | policy_0 +0.0010%, policy_1 -0.0005% | -0.0130% | -0.0064% | 0/6 | - |
| D2 | seed0 | 489 | 1001472 | +0.0364% | policy_0 +0.0003%, policy_1 +0.0725% | -0.0285% | +0.0039% | 1/6 | 489/policy_1 |
| D2 | seed1 | 489 | 1001472 | +0.0160% | policy_0 +0.0423%, policy_1 -0.0103% | -0.0106% | +0.0027% | 2/6 | 441/policy_0, 489/policy_0 |
| D2 | seed2 | 489 | 1001472 | +0.0193% | policy_0 +0.0229%, policy_1 +0.0157% | -0.0102% | +0.0046% | 1/6 | 489/policy_0 |

## Notes

- Commits: gym-CDA `3152f0e` (2.8.0), cda_rsi `19c675a` for training and curves, `9a7a78c` (PR #58) for this report and the final per-cell scores; evaluator `25f2d3f7` throughout. Huan's Windows PC (RTX 4060), GPU learner (gym-CDA default `num_gpus_per_learner` 0.25).
- Training: 489 iterations x 2048 = 1,001,472 env steps per seed, 3 seeds at once (`l0 train --speed --parallel 3`), order D1, D2, D0, 47-60 min per arm. No stop, crash or resume; every seed exit 0. Driver `rsi_runs/p9_dial.{cmd,py}` (log `p9_dial.log`). `sanity_gate curve` has no `--baselines` flag: the shared `baselines.json` was copied into each `curve/` (its cache path).
- Warm start (D1, D2): predictor (model.json, 5 contracts, threshold 2 ticks) cloned over 16,384 steps, category accuracy 0.893 vs majority 0.818. The clone itself (iteration 0) scores edge +0.0809%, no-harm -0.0969%, vs the predictor seat +0.1353% / -0.1938% (`rsi_runs/out/p_20261206/final/{D1_clone,predictor}.json`).
- Files on the PC: `rsi_runs/out/p_20261206/` (`baselines.json`; `l0/<arm>/curve/{curve.md,curve.png,seed*/curve.jsonl}`, `seeds.json`, `seedplan.json`; `final/` per-cell scores of every iteration-489 module, the clones and the predictor, `summary.md`).
- Meaning: D0 (no warm start) fails look 1. D1 holds little of the clone's edge (+0.005% vs +0.081% at iteration 0): PPO fine-tuning drives it to near-passive (mean |end position| 8 lots on edge cells). D2 keeps more (+0.024%, gate pass on every seed) but still about 1/5 of the predictor. Both D1 and D2 are "continue" at look 1: the seed plan allows seeds 3 and 4 for look 2.
