# L0 arms A3 and A4 under panel version 4 (2026-12-05, Huan's PC)

Evaluator `c5caa23d`. Each arm: 3 seeds x 1M env steps (489 iterations), three seeds at once with
`--speed`, the default GPU learner. `sanity_gate curve --every 1` scored the three kept checkpoints
(392, 441, 489) of `policy_0` and `policy_1`. Look 1 uses iteration 489 (the mean edge score of the
two modules). `curve.md`, `seeds.json` and `seedplan.json` per arm; the per-seed `curve.jsonl` and
`curve.png` stayed on the PC (`rsi_runs\out\p_20261205\l0\`). The A4 warm start cloned the panel
market maker on the GPU: 16,384 steps, category accuracy 0.686 against 0.474 for the majority action.
