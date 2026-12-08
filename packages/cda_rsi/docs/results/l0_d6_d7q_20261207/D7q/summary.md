# D7q, 2026-12-08, Huan's PC

Transcribed from the PC session's summary of `report_d7q` (control D7; evaluator `25f2d3f7`;
cda_rsi `0bebfac`; GPU learner; 3 seeds x 1,001,472 env steps, no stops). The report's own
`README.md` and `seeds_D7q.json` stay on the PC (`rsi_runs/out/p_20261206/report_d7q/`).

| Arm | Seed plan | Mean edge | sd | t p | Gate passes | Edge per seed | No-harm per seed |
|---|---|---|---|---|---|---|---|
| D7q | **fail** at look 1 | -0.0083% | 0.055% | 0.59 | 0/3 | -0.036%, -0.044%, +0.056% | -0.29%, -0.56%, -0.73% |

- D7q minus D7, paired: -0.0077% (D7q wins 2 of 3, p 0.59). D5 minus D7: +0.0915% (3/3, p 0.027).
- Best row (highest no-harm, then edge; none pass): seed0 iter 392 policy_0, edge -0.027%,
  no-harm -0.197%. Highest-edge row: seed2 iter 441 policy_0, +0.076%, no-harm -0.34%.

No-harm cells, best rows of D7q / D7 / D6 (uncapped; `l0/D7q/cells/best_row_vs_D7_D6.md` on the PC):

| Cells | Return | Marked | Liquidation gap | Abs end position | Trades / episode |
|---|---|---|---|---|---|
| No fundamental (base, batch, taker_10bps) | -0.269% / -0.090% / -0.025% | +0.077% / +0.048% / +0.014% | -0.347% / -0.137% / -0.039% | 120 / 41 / 10 | 245 / 132 / 18 |
| No fundamental vs mm_tight | -0.760% / -0.132% / -0.020% | -0.086% / -0.031% / +0.002% | -0.675% / -0.101% / -0.023% | 171 / 20 / 5 | 198 / 61 / 9 |
| exo_replay_btc | +0.020% / +0.038% / -0.003% | same as return | 0 / 0 / 0 | 31 / 71 / 10 | 30 / 31 / 18 |
| All no-harm | -0.197% / -0.058% / -0.019% | +0.063% / +0.045% / +0.010% | -0.260% / -0.103% / -0.029% | 97 / 48 / 10 | 191 / 107 / 18 |

Edge-cell trades per episode, D7q / D7 / D6: all 95 / 66 / 18 (dial_batch 75 / 54 / 17,
dial_high_price 106 / 70 / 21, dial_settlement 92 / 72 / 15, dial_taker_10bps 106 / 68 / 18).

Self-supervised head at the last iteration (policy_0 / policy_1): seed0 mid4 0.38 / 0.45, mid16
0.25 / 0.30, flow4 0.11 / 0.08; seed1 mid4 -0.15 / 0.09, mid16 0.11 / 0.03, flow4 0.18 / 0.08;
seed2 mid4 0.55 / 0.52, mid16 0.41 / 0.22, flow4 0.25 / 0.21.
