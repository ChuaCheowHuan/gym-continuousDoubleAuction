# A5 with the 20-lot position cap (evaluator c5caa23d)

Each kept checkpoint scored as module + the pinned overlay (`cda_rsi/execution/overlay.py`), phi `{"max_position": 20, "inv_soft": 10, "inv_skew": 1.0}`, gated against A5's cached passive and random records (`sanity_gate.decide`). Script: `/mnt/project-files/rsi/gate_overlay.py`; output on the PC at `rsi_runs\out\p_20261205\diag\A5_gate_cap20.{json,txt}`.

| run | iteration | module | gate | edge cells | no-harm vs passive | edge vs passive p | edge vs random p |
|---|---|---|---|---|---|---|---|
| seed0 | 392 | policy_0 | fail | +0.0009% | +0.0055% | 0.26 | 3.9e-07 |
| seed0 | 392 | policy_1 | **pass** | +0.0092% | -0.0007% | 1.8e-07 | 2.5e-08 |
| seed0 | 441 | policy_0 | fail | +0.0006% | +0.0006% | 0.33 | 4.6e-07 |
| seed0 | 441 | policy_1 | fail | +0.0069% | -0.0169% | 2.2e-05 | 7.7e-08 |
| seed0 | 489 | policy_0 | fail | -0.0004% | +0.0069% | 0.6 | 5.6e-07 |
| seed0 | 489 | policy_1 | fail | +0.0071% | -0.0207% | 1.4e-05 | 6.3e-08 |
| seed1 | 392 | policy_0 | **pass** | +0.0096% | -0.0078% | 2.2e-11 | 3.4e-08 |
| seed1 | 392 | policy_1 | fail | +0.0170% | -0.0186% | 3.8e-11 | 1.6e-09 |
| seed1 | 441 | policy_0 | **pass** | +0.0094% | -0.0073% | 2.7e-11 | 5.7e-08 |
| seed1 | 441 | policy_1 | **pass** | +0.0178% | -0.0052% | 1.8e-11 | 8.9e-09 |
| seed1 | 489 | policy_0 | **pass** | +0.0049% | +0.0099% | 1.5e-07 | 1.4e-07 |
| seed1 | 489 | policy_1 | **pass** | +0.0138% | -0.0078% | 4.1e-12 | 1e-08 |
| seed2 | 392 | policy_0 | **pass** | +0.0155% | -0.0040% | 3.8e-12 | 1.2e-08 |
| seed2 | 392 | policy_1 | fail | +0.0021% | -0.0289% | 0.037 | 2.2e-07 |
| seed2 | 441 | policy_0 | fail | +0.0099% | -0.0201% | 9e-12 | 5.1e-08 |
| seed2 | 441 | policy_1 | fail | +0.0018% | -0.0189% | 0.047 | 3.1e-07 |
| seed2 | 489 | policy_0 | fail | +0.0082% | -0.0326% | 8.2e-12 | 1.1e-07 |
| seed2 | 489 | policy_1 | fail | +0.0033% | -0.0541% | 0.00096 | 2.4e-07 |
