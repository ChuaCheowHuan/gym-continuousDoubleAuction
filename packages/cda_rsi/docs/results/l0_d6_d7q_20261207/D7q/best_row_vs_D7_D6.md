# D7q best row vs D7 and D6 best rows (all uncapped)

- D7q seed0_iter_00392_policy_0: edge -0.0271%, no-harm -0.1970%
- D7 seed0_iter_00441_policy_1: edge +0.0158%, no-harm -0.0580%
- D6 seed2_iter_00489_policy_1: edge -0.0030%, no-harm -0.0193%

## No-harm cells

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D7q | -0.2692% | +0.0773% | -0.3465% | 119.6 | 245.0 |
| no fundamental (base, batch_clearing, taker_10bps) | D7 | -0.0899% | +0.0475% | -0.1374% | 40.7 | 132.4 |
| no fundamental (base, batch_clearing, taker_10bps) | D6 | -0.0249% | +0.0136% | -0.0385% | 10.2 | 18.0 |
| no fundamental vs mm_tight | D7q | -0.7604% | -0.0857% | -0.6746% | 171.1 | 197.5 |
| no fundamental vs mm_tight | D7 | -0.1324% | -0.0310% | -0.1014% | 19.6 | 61.0 |
| no fundamental vs mm_tight | D6 | -0.0201% | +0.0024% | -0.0225% | 4.6 | 9.2 |
| exo_replay_btc | D7q | +0.0198% | +0.0198% | +0.0000% | 30.5 | 30.2 |
| exo_replay_btc | D7 | +0.0376% | +0.0376% | +0.0000% | 71.3 | 31.1 |
| exo_replay_btc | D6 | -0.0026% | -0.0026% | +0.0000% | 9.7 | 18.2 |
| all no-harm | D7q | -0.1970% | +0.0629% | -0.2599% | 97.4 | 191.3 |
| all no-harm | D7 | -0.0580% | +0.0450% | -0.1030% | 48.3 | 107.1 |
| all no-harm | D6 | -0.0193% | +0.0096% | -0.0289% | 10.1 | 18.1 |

## Trades per episode in the edge cells

| cells | D7q | D7 | D6 |
|---|---|---|---|
| all edge | 94.7 | 65.9 | 17.8 |
| dial_batch | 74.9 | 53.7 | 16.8 |
| dial_high_price | 106.1 | 69.6 | 21.0 |
| dial_settlement | 92.0 | 72.2 | 15.1 |
| dial_taker_10bps | 105.7 | 67.9 | 18.3 |

## Every cell (return / abs end pos / trades)

| role | regime | opponent | D7q | D7 | D6 |
|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -0.0648% / 31.5 / 65.6 | -0.0939% / 114.4 / 51.2 | +0.0042% / 11.2 / 13.6 |
| edge | dial_batch | mm_tight | -0.0343% / 24.6 / 57.8 | +0.0972% / 88.4 / 46.1 | -0.0136% / 9.1 / 11.0 |
| edge | dial_batch | momentum_fast | -0.0147% / 46.2 / 96.6 | +0.0367% / 83.8 / 69.4 | +0.0265% / 24.1 / 26.6 |
| edge | dial_batch | random | -0.0000% / 51.5 / 79.8 | +0.0110% / 77.4 / 48.1 | -0.0299% / 10.8 / 16.0 |
| edge | dial_high_price | meanrev_fast | -0.0443% / 47.6 / 103.6 | +0.0195% / 75.4 / 64.0 | -0.0147% / 18.4 / 16.4 |
| edge | dial_high_price | mm_tight | -0.0787% / 47.2 / 86.5 | -0.0031% / 130.0 / 61.8 | -0.0025% / 14.2 / 19.9 |
| edge | dial_high_price | momentum_fast | -0.0929% / 41.5 / 137.0 | -0.0244% / 108.5 / 97.1 | -0.0280% / 15.4 / 30.6 |
| edge | dial_high_price | random | -0.0483% / 42.1 / 97.2 | -0.0342% / 99.4 / 55.5 | -0.0245% / 13.6 / 17.1 |
| edge | dial_settlement | meanrev_fast | +0.0740% / 33.2 / 101.8 | +0.0201% / 94.4 / 67.6 | -0.0044% / 14.2 / 18.6 |
| edge | dial_settlement | mm_tight | +0.0255% / 39.4 / 76.1 | +0.1439% / 93.6 / 59.1 | -0.0113% / 8.0 / 13.0 |
| edge | dial_settlement | momentum_fast | +0.0263% / 39.8 / 101.4 | +0.1300% / 141.2 / 101.5 | +0.0298% / 18.4 / 18.9 |
| edge | dial_settlement | random | -0.1216% / 63.9 / 88.9 | -0.0276% / 109.4 / 60.5 | +0.0478% / 13.2 / 9.9 |
| edge | dial_taker_10bps | meanrev_fast | -0.0508% / 39.5 / 119.9 | +0.0312% / 91.8 / 60.6 | -0.0044% / 15.2 / 13.8 |
| edge | dial_taker_10bps | mm_tight | +0.0323% / 32.5 / 89.8 | +0.1096% / 121.6 / 64.1 | +0.0250% / 17.6 / 17.8 |
| edge | dial_taker_10bps | momentum_fast | -0.1216% / 41.2 / 123.9 | -0.1728% / 150.9 / 96.0 | -0.0352% / 21.6 / 28.0 |
| edge | dial_taker_10bps | random | +0.0806% / 43.4 / 89.4 | +0.0099% / 110.1 / 51.0 | -0.0132% / 17.5 / 13.8 |
| no_harm | base | meanrev_fast | -0.0622% / 113.4 / 189.4 | -0.0662% / 31.2 / 102.2 | -0.0160% / 7.4 / 11.0 |
| no_harm | base | mm_tight | -0.9265% / 174.4 / 202.4 | -0.0752% / 18.5 / 63.1 | -0.0284% / 6.1 / 11.5 |
| no_harm | base | momentum_fast | -0.0597% / 41.0 / 422.0 | -0.1128% / 83.9 / 270.1 | -0.0022% / 10.4 / 26.5 |
| no_harm | base | random | -0.1175% / 127.2 / 197.0 | -0.1046% / 64.5 / 122.4 | -0.0339% / 13.0 / 14.4 |
| no_harm | batch_clearing | meanrev_fast | -0.3976% / 124.4 / 178.8 | -0.0782% / 26.9 / 92.6 | -0.0484% / 12.0 / 15.4 |
| no_harm | batch_clearing | mm_tight | -0.3552% / 165.2 / 187.6 | -0.1363% / 16.1 / 54.2 | -0.0103% / 3.8 / 8.2 |
| no_harm | batch_clearing | momentum_fast | +0.1790% / 98.9 / 398.8 | -0.0591% / 56.5 / 237.5 | -0.0712% / 17.5 / 47.1 |
| no_harm | batch_clearing | random | +0.0256% / 122.6 / 179.0 | -0.0839% / 28.2 / 98.8 | -0.0334% / 7.4 / 13.8 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0207% / 27.4 / 31.5 | +0.0431% / 72.4 / 28.8 | -0.0018% / 11.0 / 18.4 |
| no_harm | exo_replay_btc | mm_tight | +0.0143% / 22.5 / 29.5 | +0.0381% / 73.5 / 33.4 | -0.0034% / 10.2 / 18.8 |
| no_harm | exo_replay_btc | momentum_fast | +0.0180% / 31.5 / 29.4 | +0.0457% / 84.4 / 32.4 | -0.0036% / 9.5 / 19.1 |
| no_harm | exo_replay_btc | random | +0.0261% / 40.6 / 30.2 | +0.0234% / 54.9 / 29.8 | -0.0016% / 8.0 / 16.6 |
| no_harm | taker_10bps | meanrev_fast | -0.2045% / 113.0 / 182.1 | -0.0176% / 26.1 / 107.8 | -0.0187% / 11.4 / 14.0 |
| no_harm | taker_10bps | mm_tight | -0.9993% / 173.8 / 202.5 | -0.1858% / 24.1 / 65.5 | -0.0215% / 4.0 / 7.9 |
| no_harm | taker_10bps | momentum_fast | +0.0178% / 66.6 / 422.4 | +0.0004% / 65.2 / 260.9 | +0.0197% / 13.9 / 32.2 |
| no_harm | taker_10bps | random | -0.3303% / 115.1 / 177.6 | -0.1593% / 46.9 / 114.0 | -0.0344% / 16.0 / 14.0 |
