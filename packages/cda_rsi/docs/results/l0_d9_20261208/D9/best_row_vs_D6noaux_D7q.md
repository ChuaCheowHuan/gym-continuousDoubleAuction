# D9 best row vs D6-noaux and D7q best rows (all uncapped)

- D9 seed1_iter_00489_policy_0: edge -0.0057%, no-harm -0.0225%
- D6-noaux seed1_iter_00489_policy_1: edge +0.0050%, no-harm -0.0271%
- D7q seed0_iter_00392_policy_0: edge -0.0271%, no-harm -0.1970%

## No-harm groups

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D9 | -0.0256% | +0.0120% | -0.0376% | 11.9 | 19.1 |
| no fundamental (base, batch_clearing, taker_10bps) | D6-noaux | -0.0339% | +0.0224% | -0.0563% | 16.8 | 26.9 |
| no fundamental (base, batch_clearing, taker_10bps) | D7q | -0.2692% | +0.0773% | -0.3465% | 119.6 | 245.0 |
| no fundamental vs mm_tight | D9 | -0.0308% | -0.0049% | -0.0260% | 6.7 | 9.8 |
| no fundamental vs mm_tight | D6-noaux | -0.0420% | -0.0041% | -0.0379% | 7.4 | 11.8 |
| no fundamental vs mm_tight | D7q | -0.7604% | -0.0857% | -0.6746% | 171.1 | 197.5 |
| exo_replay_btc | D9 | -0.0133% | -0.0133% | -0.0000% | 26.1 | 15.9 |
| exo_replay_btc | D6-noaux | -0.0067% | -0.0067% | -0.0000% | 21.6 | 21.1 |
| exo_replay_btc | D7q | +0.0198% | +0.0198% | +0.0000% | 30.5 | 30.2 |
| all no-harm | D9 | -0.0225% | +0.0057% | -0.0282% | 15.4 | 18.3 |
| all no-harm | D6-noaux | -0.0271% | +0.0152% | -0.0422% | 18.0 | 25.4 |
| all no-harm | D7q | -0.1970% | +0.0629% | -0.2599% | 97.4 | 191.3 |

## No-fundamental cells per opponent (mean over the 3 regimes)

| opponent | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| meanrev_fast | D9 | -0.0198% | +0.0045% | -0.0243% | 10.5 | 15.6 |
| meanrev_fast | D6-noaux | -0.0213% | +0.0041% | -0.0254% | 11.2 | 20.5 |
| meanrev_fast | D7q | -0.2214% | +0.0794% | -0.3009% | 116.9 | 183.4 |
| mm_tight | D9 | -0.0308% | -0.0049% | -0.0260% | 6.7 | 9.8 |
| mm_tight | D6-noaux | -0.0420% | -0.0041% | -0.0379% | 7.4 | 11.8 |
| mm_tight | D7q | -0.7604% | -0.0857% | -0.6746% | 171.1 | 197.5 |
| momentum_fast | D9 | -0.0324% | +0.0247% | -0.0571% | 17.8 | 37.1 |
| momentum_fast | D6-noaux | -0.0294% | +0.0594% | -0.0889% | 30.5 | 53.7 |
| momentum_fast | D7q | +0.0457% | +0.1597% | -0.1140% | 68.8 | 414.4 |
| random | D9 | -0.0193% | +0.0238% | -0.0431% | 12.4 | 14.0 |
| random | D6-noaux | -0.0428% | +0.0303% | -0.0731% | 18.0 | 21.7 |
| random | D7q | -0.1407% | +0.1559% | -0.2966% | 121.7 | 184.5 |

## Every cell (return / abs end pos / trades)

| role | regime | opponent | D9 | D6-noaux | D7q |
|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -0.0412% / 27.8 / 22.2 | +0.0080% / 8.1 / 10.0 | -0.0648% / 31.5 / 65.6 |
| edge | dial_batch | mm_tight | +0.0189% / 23.2 / 12.8 | -0.0007% / 18.0 / 8.0 | -0.0343% / 24.6 / 57.8 |
| edge | dial_batch | momentum_fast | +0.0378% / 32.1 / 32.6 | +0.0092% / 12.5 / 11.9 | -0.0147% / 46.2 / 96.6 |
| edge | dial_batch | random | -0.0199% / 22.2 / 20.2 | -0.0161% / 19.4 / 13.5 | -0.0000% / 51.5 / 79.8 |
| edge | dial_high_price | meanrev_fast | +0.0138% / 29.1 / 30.6 | +0.0018% / 9.1 / 10.6 | -0.0443% / 47.6 / 103.6 |
| edge | dial_high_price | mm_tight | +0.0379% / 33.1 / 24.9 | -0.0098% / 11.1 / 14.0 | -0.0787% / 47.2 / 86.5 |
| edge | dial_high_price | momentum_fast | -0.0533% / 34.0 / 40.5 | +0.0021% / 10.8 / 11.4 | -0.0929% / 41.5 / 137.0 |
| edge | dial_high_price | random | -0.0272% / 25.8 / 20.1 | -0.0201% / 18.6 / 8.8 | -0.0483% / 42.1 / 97.2 |
| edge | dial_settlement | meanrev_fast | +0.0178% / 32.6 / 37.8 | +0.0083% / 13.0 / 14.8 | +0.0740% / 33.2 / 101.8 |
| edge | dial_settlement | mm_tight | +0.0036% / 21.9 / 19.5 | -0.0124% / 10.2 / 10.0 | +0.0255% / 39.4 / 76.1 |
| edge | dial_settlement | momentum_fast | +0.0308% / 30.4 / 36.4 | +0.0404% / 17.1 / 14.2 | +0.0263% / 39.8 / 101.4 |
| edge | dial_settlement | random | -0.0304% / 13.8 / 16.0 | +0.0380% / 10.6 / 8.8 | -0.1216% / 63.9 / 88.9 |
| edge | dial_taker_10bps | meanrev_fast | -0.0698% / 32.8 / 36.8 | +0.0221% / 19.4 / 13.2 | -0.0508% / 39.5 / 119.9 |
| edge | dial_taker_10bps | mm_tight | +0.0414% / 31.2 / 25.9 | +0.0400% / 16.0 / 13.5 | +0.0323% / 32.5 / 89.8 |
| edge | dial_taker_10bps | momentum_fast | -0.0523% / 35.8 / 38.5 | -0.0223% / 16.8 / 13.8 | -0.1216% / 41.2 / 123.9 |
| edge | dial_taker_10bps | random | +0.0012% / 12.0 / 19.4 | -0.0090% / 15.2 / 11.5 | +0.0806% / 43.4 / 89.4 |
| no_harm | base | meanrev_fast | -0.0257% / 9.2 / 12.8 | -0.0138% / 10.8 / 14.4 | -0.0622% / 113.4 / 189.4 |
| no_harm | base | mm_tight | -0.0502% / 8.8 / 9.4 | -0.0354% / 6.1 / 13.9 | -0.9265% / 174.4 / 202.4 |
| no_harm | base | momentum_fast | -0.0674% / 18.1 / 31.4 | -0.1011% / 24.6 / 53.0 | -0.0597% / 41.0 / 422.0 |
| no_harm | base | random | -0.0284% / 21.5 / 15.9 | -0.0512% / 25.9 / 23.4 | -0.1175% / 127.2 / 197.0 |
| no_harm | batch_clearing | meanrev_fast | -0.0122% / 9.0 / 18.1 | -0.0336% / 13.0 / 28.0 | -0.3976% / 124.4 / 178.8 |
| no_harm | batch_clearing | mm_tight | -0.0171% / 6.9 / 10.9 | -0.0295% / 7.6 / 11.4 | -0.3552% / 165.2 / 187.6 |
| no_harm | batch_clearing | momentum_fast | -0.0074% / 14.9 / 40.5 | -0.0325% / 28.8 / 48.2 | +0.1790% / 98.9 / 398.8 |
| no_harm | batch_clearing | random | -0.0230% / 8.2 / 12.4 | -0.0274% / 8.2 / 20.2 | +0.0256% / 122.6 / 179.0 |
| no_harm | exo_replay_btc | meanrev_fast | -0.0127% / 21.5 / 16.2 | -0.0049% / 16.4 / 21.2 | +0.0207% / 27.4 / 31.5 |
| no_harm | exo_replay_btc | mm_tight | -0.0177% / 29.9 / 15.0 | -0.0079% / 27.9 / 21.9 | +0.0143% / 22.5 / 29.5 |
| no_harm | exo_replay_btc | momentum_fast | -0.0069% / 17.9 / 15.8 | -0.0066% / 19.2 / 21.5 | +0.0180% / 31.5 / 29.4 |
| no_harm | exo_replay_btc | random | -0.0158% / 35.2 / 16.5 | -0.0075% / 22.9 / 19.9 | +0.0261% / 40.6 / 30.2 |
| no_harm | taker_10bps | meanrev_fast | -0.0215% / 13.4 / 16.0 | -0.0163% / 9.9 / 19.0 | -0.2045% / 113.0 / 182.1 |
| no_harm | taker_10bps | mm_tight | -0.0252% / 4.5 / 9.0 | -0.0611% / 8.4 / 10.0 | -0.9993% / 173.8 / 202.5 |
| no_harm | taker_10bps | momentum_fast | -0.0225% / 20.5 / 39.5 | +0.0453% / 38.0 / 59.8 | +0.0178% / 66.6 / 422.4 |
| no_harm | taker_10bps | random | -0.0065% / 7.5 / 13.8 | -0.0497% / 19.9 / 21.4 | -0.3303% / 115.1 / 177.6 |
