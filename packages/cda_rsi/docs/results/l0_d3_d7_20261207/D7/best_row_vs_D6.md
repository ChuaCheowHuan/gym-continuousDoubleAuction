# D7 best row seed0_iter_00441_policy_1 vs D6 best row seed2_iter_00489_policy_1 (both uncapped), no-harm cells

D7: edge +0.0158%, no-harm -0.0580%; D6: edge -0.0030%, no-harm -0.0193%

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D6 | -0.0249% | +0.0136% | -0.0385% | 10.2 | 18.0 |
| no fundamental (base, batch_clearing, taker_10bps) | D7 | -0.0899% | +0.0475% | -0.1374% | 40.7 | 132.4 |
| no fundamental vs mm_tight | D6 | -0.0201% | +0.0024% | -0.0225% | 4.6 | 9.2 |
| no fundamental vs mm_tight | D7 | -0.1324% | -0.0310% | -0.1014% | 19.6 | 61.0 |
| exo_replay_btc | D6 | -0.0026% | -0.0026% | +0.0000% | 9.7 | 18.2 |
| exo_replay_btc | D7 | +0.0376% | +0.0376% | +0.0000% | 71.3 | 31.1 |
| all no-harm | D6 | -0.0193% | +0.0096% | -0.0289% | 10.1 | 18.1 |
| all no-harm | D7 | -0.0580% | +0.0450% | -0.1030% | 48.3 | 107.1 |

| role | regime | opponent | D7 return | D6 return | D7 marked | D6 marked | D7 abs end pos | D6 abs end pos | D7 trades | D6 trades |
|---|---|---|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -0.0939% | +0.0042% | -0.1079% | +0.0051% | 114.4 | 11.2 | 51.2 | 13.6 |
| edge | dial_batch | mm_tight | +0.0972% | -0.0136% | +0.1007% | -0.0088% | 88.4 | 9.1 | 46.1 | 11.0 |
| edge | dial_batch | momentum_fast | +0.0367% | +0.0265% | -0.0059% | +0.0118% | 83.8 | 24.1 | 69.4 | 26.6 |
| edge | dial_batch | random | +0.0110% | -0.0299% | +0.0179% | -0.0258% | 77.4 | 10.8 | 48.1 | 16.0 |
| edge | dial_high_price | meanrev_fast | +0.0195% | -0.0147% | +0.0219% | -0.0133% | 75.4 | 18.4 | 64.0 | 16.4 |
| edge | dial_high_price | mm_tight | -0.0031% | -0.0025% | -0.0151% | -0.0034% | 130.0 | 14.2 | 61.8 | 19.9 |
| edge | dial_high_price | momentum_fast | -0.0244% | -0.0280% | -0.0367% | -0.0282% | 108.5 | 15.4 | 97.1 | 30.6 |
| edge | dial_high_price | random | -0.0342% | -0.0245% | -0.0384% | -0.0289% | 99.4 | 13.6 | 55.5 | 17.1 |
| edge | dial_settlement | meanrev_fast | +0.0201% | -0.0044% | -0.0154% | -0.0207% | 94.4 | 14.2 | 67.6 | 18.6 |
| edge | dial_settlement | mm_tight | +0.1439% | -0.0113% | +0.1488% | -0.0096% | 93.6 | 8.0 | 59.1 | 13.0 |
| edge | dial_settlement | momentum_fast | +0.1300% | +0.0298% | +0.1585% | +0.0389% | 141.2 | 18.4 | 101.5 | 18.9 |
| edge | dial_settlement | random | -0.0276% | +0.0478% | -0.0319% | +0.0275% | 109.4 | 13.2 | 60.5 | 9.9 |
| edge | dial_taker_10bps | meanrev_fast | +0.0312% | -0.0044% | +0.0073% | -0.0193% | 91.8 | 15.2 | 60.6 | 13.8 |
| edge | dial_taker_10bps | mm_tight | +0.1096% | +0.0250% | +0.1051% | +0.0136% | 121.6 | 17.6 | 64.1 | 17.8 |
| edge | dial_taker_10bps | momentum_fast | -0.1728% | -0.0352% | -0.2071% | -0.0280% | 150.9 | 21.6 | 96.0 | 28.0 |
| edge | dial_taker_10bps | random | +0.0099% | -0.0132% | +0.0114% | -0.0103% | 110.1 | 17.5 | 51.0 | 13.8 |
| no_harm | base | meanrev_fast | -0.0662% | -0.0160% | +0.0252% | -0.0004% | 31.2 | 7.4 | 102.2 | 11.0 |
| no_harm | base | mm_tight | -0.0752% | -0.0284% | +0.0024% | -0.0000% | 18.5 | 6.1 | 63.1 | 11.5 |
| no_harm | base | momentum_fast | -0.1128% | -0.0022% | +0.0761% | +0.0488% | 83.9 | 10.4 | 270.1 | 26.5 |
| no_harm | base | random | -0.1046% | -0.0339% | +0.2789% | +0.0213% | 64.5 | 13.0 | 122.4 | 14.4 |
| no_harm | batch_clearing | meanrev_fast | -0.0782% | -0.0484% | +0.0130% | -0.0038% | 26.9 | 12.0 | 92.6 | 15.4 |
| no_harm | batch_clearing | mm_tight | -0.1363% | -0.0103% | -0.0383% | +0.0070% | 16.1 | 3.8 | 54.2 | 8.2 |
| no_harm | batch_clearing | momentum_fast | -0.0591% | -0.0712% | +0.0366% | -0.0190% | 56.5 | 17.5 | 237.5 | 47.1 |
| no_harm | batch_clearing | random | -0.0839% | -0.0334% | +0.0041% | +0.0050% | 28.2 | 7.4 | 98.8 | 13.8 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0431% | -0.0018% | +0.0431% | -0.0018% | 72.4 | 11.0 | 28.8 | 18.4 |
| no_harm | exo_replay_btc | mm_tight | +0.0381% | -0.0034% | +0.0381% | -0.0034% | 73.5 | 10.2 | 33.4 | 18.8 |
| no_harm | exo_replay_btc | momentum_fast | +0.0457% | -0.0036% | +0.0457% | -0.0036% | 84.4 | 9.5 | 32.4 | 19.1 |
| no_harm | exo_replay_btc | random | +0.0234% | -0.0016% | +0.0234% | -0.0016% | 54.9 | 8.0 | 29.8 | 16.6 |
| no_harm | taker_10bps | meanrev_fast | -0.0176% | -0.0187% | +0.0404% | +0.0043% | 26.1 | 11.4 | 107.8 | 14.0 |
| no_harm | taker_10bps | mm_tight | -0.1858% | -0.0215% | -0.0571% | +0.0003% | 24.1 | 4.0 | 65.5 | 7.9 |
| no_harm | taker_10bps | momentum_fast | +0.0004% | +0.0197% | +0.1516% | +0.0630% | 65.2 | 13.9 | 260.9 | 32.2 |
| no_harm | taker_10bps | random | -0.1593% | -0.0344% | +0.0366% | +0.0368% | 46.9 | 16.0 | 114.0 | 14.0 |
