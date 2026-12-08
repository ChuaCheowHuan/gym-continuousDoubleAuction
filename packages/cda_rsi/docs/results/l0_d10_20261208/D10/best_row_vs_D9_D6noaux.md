# D10 best row vs D9 and D6-noaux best rows (all uncapped)

Copied from Huan's PC (`l0\D10\cells\best_row_vs_D9_D6noaux.md`), verbatim.

- D10 seed2_iter_00489_policy_0: edge +0.6290%, no-harm -0.0687%
- D9 seed1_iter_00489_policy_0: edge -0.0057%, no-harm -0.0225%
- D6-noaux seed1_iter_00489_policy_1: edge +0.0050%, no-harm -0.0271%

## No-harm groups

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D10 | -0.1039% | +0.6728% | -0.7767% | 352.8 | 477.4 |
| no fundamental (base, batch_clearing, taker_10bps) | D9 | -0.0256% | +0.0120% | -0.0376% | 11.9 | 19.1 |
| no fundamental (base, batch_clearing, taker_10bps) | D6-noaux | -0.0339% | +0.0224% | -0.0563% | 16.8 | 26.9 |
| no fundamental vs mm_tight | D10 | +0.4157% | +0.7272% | -0.3115% | 299.9 | 325.0 |
| no fundamental vs mm_tight | D9 | -0.0308% | -0.0049% | -0.0260% | 6.7 | 9.8 |
| no fundamental vs mm_tight | D6-noaux | -0.0420% | -0.0041% | -0.0379% | 7.4 | 11.8 |
| exo_replay_btc | D10 | +0.0368% | +0.0368% | +0.0000% | 65.6 | 54.9 |
| exo_replay_btc | D9 | -0.0133% | -0.0133% | -0.0000% | 26.1 | 15.9 |
| exo_replay_btc | D6-noaux | -0.0067% | -0.0067% | -0.0000% | 21.6 | 21.1 |
| all no-harm | D10 | -0.0687% | +0.5138% | -0.5826% | 281.0 | 371.8 |
| all no-harm | D9 | -0.0225% | +0.0057% | -0.0282% | 15.4 | 18.3 |
| all no-harm | D6-noaux | -0.0271% | +0.0152% | -0.0422% | 18.0 | 25.4 |

## No-fundamental cells per opponent (mean over the 3 regimes)

| opponent | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| meanrev_fast | D10 | -0.8926% | +0.5975% | -1.4901% | 348.4 | 420.2 |
| meanrev_fast | D9 | -0.0198% | +0.0045% | -0.0243% | 10.5 | 15.6 |
| meanrev_fast | D6-noaux | -0.0213% | +0.0041% | -0.0254% | 11.2 | 20.5 |
| mm_tight | D10 | +0.4157% | +0.7272% | -0.3115% | 299.9 | 325.0 |
| mm_tight | D9 | -0.0308% | -0.0049% | -0.0260% | 6.7 | 9.8 |
| mm_tight | D6-noaux | -0.0420% | -0.0041% | -0.0379% | 7.4 | 11.8 |
| momentum_fast | D10 | -0.0794% | +0.6141% | -0.6935% | 308.3 | 771.1 |
| momentum_fast | D9 | -0.0324% | +0.0247% | -0.0571% | 17.8 | 37.1 |
| momentum_fast | D6-noaux | -0.0294% | +0.0594% | -0.0889% | 30.5 | 53.7 |
| random | D10 | +0.1406% | +0.7525% | -0.6119% | 454.8 | 393.5 |
| random | D9 | -0.0193% | +0.0238% | -0.0431% | 12.4 | 14.0 |
| random | D6-noaux | -0.0428% | +0.0303% | -0.0731% | 18.0 | 21.7 |

## Every cell (return / abs end pos / trades)

| role | regime | opponent | D10 | D9 | D6-noaux |
|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -1.0377% / 1969.5 / 535.1 | -0.0412% / 27.8 / 22.2 | +0.0080% / 8.1 / 10.0 |
| edge | dial_batch | mm_tight | +1.6241% / 1786.6 / 476.4 | +0.0189% / 23.2 / 12.8 | -0.0007% / 18.0 / 8.0 |
| edge | dial_batch | momentum_fast | +0.3003% / 1833.8 / 557.9 | +0.0378% / 32.1 / 32.6 | +0.0092% / 12.5 / 11.9 |
| edge | dial_batch | random | +0.6168% / 1691.0 / 441.8 | -0.0199% / 22.2 / 20.2 | -0.0161% / 19.4 / 13.5 |
| edge | dial_high_price | meanrev_fast | +1.9206% / 1954.1 / 552.8 | +0.0138% / 29.1 / 30.6 | +0.0018% / 9.1 / 10.6 |
| edge | dial_high_price | mm_tight | +0.4825% / 2141.1 / 554.2 | +0.0379% / 33.1 / 24.9 | -0.0098% / 11.1 / 14.0 |
| edge | dial_high_price | momentum_fast | -0.0231% / 1954.5 / 621.5 | -0.0533% / 34.0 / 40.5 | +0.0021% / 10.8 / 11.4 |
| edge | dial_high_price | random | -0.1923% / 2045.4 / 488.1 | -0.0272% / 25.8 / 20.1 | -0.0201% / 18.6 / 8.8 |
| edge | dial_settlement | meanrev_fast | -0.3049% / 2131.1 / 569.4 | +0.0178% / 32.6 / 37.8 | +0.0083% / 13.0 / 14.8 |
| edge | dial_settlement | mm_tight | +2.4875% / 2163.0 / 579.2 | +0.0036% / 21.9 / 19.5 | -0.0124% / 10.2 / 10.0 |
| edge | dial_settlement | momentum_fast | +1.0980% / 2169.1 / 641.2 | +0.0308% / 30.4 / 36.4 | +0.0404% / 17.1 / 14.2 |
| edge | dial_settlement | random | +1.8664% / 2176.8 / 510.5 | -0.0304% / 13.8 / 16.0 | +0.0380% / 10.6 / 8.8 |
| edge | dial_taker_10bps | meanrev_fast | +1.5167% / 1938.1 / 516.4 | -0.0698% / 32.8 / 36.8 | +0.0221% / 19.4 / 13.2 |
| edge | dial_taker_10bps | mm_tight | +0.8382% / 2094.5 / 558.6 | +0.0414% / 31.2 / 25.9 | +0.0400% / 16.0 / 13.5 |
| edge | dial_taker_10bps | momentum_fast | -1.2179% / 2239.6 / 657.4 | -0.0523% / 35.8 / 38.5 | -0.0223% / 16.8 / 13.8 |
| edge | dial_taker_10bps | random | +0.0887% / 2153.9 / 501.6 | +0.0012% / 12.0 / 19.4 | -0.0090% / 15.2 / 11.5 |
| no_harm | base | meanrev_fast | -0.6922% / 359.8 / 468.1 | -0.0257% / 9.2 / 12.8 | -0.0138% / 10.8 / 14.4 |
| no_harm | base | mm_tight | +0.2165% / 306.2 / 337.6 | -0.0502% / 8.8 / 9.4 | -0.0354% / 6.1 / 13.9 |
| no_harm | base | momentum_fast | +0.0523% / 275.4 / 807.9 | -0.0674% / 18.1 / 31.4 | -0.1011% / 24.6 / 53.0 |
| no_harm | base | random | +0.2910% / 451.2 / 421.1 | -0.0284% / 21.5 / 15.9 | -0.0512% / 25.9 / 23.4 |
| no_harm | batch_clearing | meanrev_fast | -1.3242% / 340.4 / 360.2 | -0.0122% / 9.0 / 18.1 | -0.0336% / 13.0 / 28.0 |
| no_harm | batch_clearing | mm_tight | +0.6247% / 276.2 / 305.2 | -0.0171% / 6.9 / 10.9 | -0.0295% / 7.6 / 11.4 |
| no_harm | batch_clearing | momentum_fast | +0.0344% / 291.6 / 672.9 | -0.0074% / 14.9 / 40.5 | -0.0325% / 28.8 / 48.2 |
| no_harm | batch_clearing | random | -0.1263% / 392.5 / 347.1 | -0.0230% / 8.2 / 12.4 | -0.0274% / 8.2 / 20.2 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0444% / 82.6 / 54.9 | -0.0127% / 21.5 / 16.2 | -0.0049% / 16.4 / 21.2 |
| no_harm | exo_replay_btc | mm_tight | +0.0379% / 73.2 / 56.1 | -0.0177% / 29.9 / 15.0 | -0.0079% / 27.9 / 21.9 |
| no_harm | exo_replay_btc | momentum_fast | +0.0356% / 53.1 / 53.4 | -0.0069% / 17.9 / 15.8 | -0.0066% / 19.2 / 21.5 |
| no_harm | exo_replay_btc | random | +0.0294% / 53.2 / 55.4 | -0.0158% / 35.2 / 16.5 | -0.0075% / 22.9 / 19.9 |
| no_harm | taker_10bps | meanrev_fast | -0.6615% / 345.0 / 432.2 | -0.0215% / 13.4 / 16.0 | -0.0163% / 9.9 / 19.0 |
| no_harm | taker_10bps | mm_tight | +0.4058% / 317.1 / 332.1 | -0.0252% / 4.5 / 9.0 | -0.0611% / 8.4 / 10.0 |
| no_harm | taker_10bps | momentum_fast | -0.3249% / 358.0 / 832.5 | -0.0225% / 20.5 / 39.5 | +0.0453% / 38.0 / 59.8 |
| no_harm | taker_10bps | random | +0.2570% / 520.6 / 412.1 | -0.0065% / 7.5 / 13.8 | -0.0497% / 19.9 / 21.4 |
