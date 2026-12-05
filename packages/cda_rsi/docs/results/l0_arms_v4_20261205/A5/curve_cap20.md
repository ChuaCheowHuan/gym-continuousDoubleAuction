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
| seed3 | 392 | policy_0 | **pass** | +0.0049% | +0.0043% | 7e-05 | 3.7e-07 |
| seed3 | 392 | policy_1 | **pass** | +0.0079% | +0.0091% | 4e-11 | 1.3e-07 |
| seed3 | 441 | policy_0 | **pass** | +0.0037% | +0.0240% | 0.00057 | 6.1e-07 |
| seed3 | 441 | policy_1 | fail | +0.0056% | -0.0187% | 2.9e-08 | 3e-07 |
| seed3 | 489 | policy_0 | **pass** | +0.0027% | +0.0143% | 0.00081 | 6.2e-07 |
| seed3 | 489 | policy_1 | fail | +0.0042% | -0.0130% | 7.3e-08 | 2.2e-07 |
| seed4 | 392 | policy_0 | fail | +0.0062% | -0.0173% | 3.2e-08 | 1.3e-07 |
| seed4 | 392 | policy_1 | fail | +0.0394% | -0.0375% | 1.1e-17 | 4.2e-11 |
| seed4 | 441 | policy_0 | **pass** | +0.0057% | +0.0060% | 7.9e-08 | 1.9e-07 |
| seed4 | 441 | policy_1 | **pass** | +0.0332% | -0.0001% | 4.1e-13 | 3.7e-10 |
| seed4 | 489 | policy_0 | **pass** | +0.0044% | +0.0098% | 1.2e-08 | 3.7e-07 |
| seed4 | 489 | policy_1 | fail | +0.0300% | -0.0188% | 9.5e-16 | 3.4e-10 |

Seeds 3 and 4 were added for look 2. 14 of 30 rows pass, and every seed has at least one pass.
