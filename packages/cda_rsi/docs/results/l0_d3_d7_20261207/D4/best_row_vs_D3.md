# D4 best row seed0_iter_00441_policy_0 vs D3 seed1_iter_00489_policy_0 (both uncapped), no-harm cells

D4: edge +0.1159%, no-harm -0.0246%; D3: edge +0.0934%, no-harm -0.0744%

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D3 | -0.0960% | +0.0821% | -0.1781% | 37.9 | 39.5 |
| no fundamental (base, batch_clearing, taker_10bps) | D4 | -0.0368% | +0.0024% | -0.0392% | 10.4 | 12.9 |
| exo_replay_btc | D3 | -0.0096% | -0.0096% | -0.0000% | 12.6 | 48.6 |
| exo_replay_btc | D4 | +0.0122% | +0.0122% | +0.0000% | 48.2 | 39.6 |
| all no-harm | D3 | -0.0744% | +0.0592% | -0.1336% | 31.6 | 41.8 |
| all no-harm | D4 | -0.0246% | +0.0048% | -0.0294% | 19.9 | 19.6 |

| role | regime | opponent | D4 return | D3 return | D4 marked | D4 abs end pos | D3 abs end pos | D4 trades | D3 trades |
|---|---|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | +0.1915% | +0.2038% | +0.1893% | 97.8 | 134.6 | 133.5 | 148.8 |
| edge | dial_batch | mm_tight | +0.0533% | +0.0270% | +0.0586% | 58.2 | 56.2 | 118.9 | 127.2 |
| edge | dial_batch | momentum_fast | -0.0228% | -0.0411% | -0.0399% | 50.4 | 71.0 | 111.2 | 113.2 |
| edge | dial_batch | random | +0.0355% | +0.0430% | +0.0277% | 62.1 | 65.6 | 97.9 | 107.0 |
| edge | dial_high_price | meanrev_fast | +0.2494% | +0.3201% | +0.2587% | 117.5 | 128.1 | 95.0 | 104.6 |
| edge | dial_high_price | mm_tight | +0.1150% | +0.1206% | +0.1004% | 94.1 | 70.8 | 118.1 | 119.4 |
| edge | dial_high_price | momentum_fast | +0.0176% | +0.0041% | +0.0146% | 64.0 | 48.9 | 96.6 | 97.8 |
| edge | dial_high_price | random | -0.0084% | -0.0548% | +0.0323% | 75.4 | 67.6 | 87.6 | 92.2 |
| edge | dial_settlement | meanrev_fast | +0.0320% | +0.0571% | +0.0295% | 78.5 | 74.2 | 92.2 | 102.0 |
| edge | dial_settlement | mm_tight | +0.1622% | +0.0907% | +0.1712% | 90.8 | 62.2 | 109.4 | 110.4 |
| edge | dial_settlement | momentum_fast | +0.0510% | -0.0314% | +0.0612% | 92.8 | 82.6 | 94.4 | 96.2 |
| edge | dial_settlement | random | +0.3649% | +0.3083% | +0.2773% | 116.1 | 106.6 | 84.4 | 92.5 |
| edge | dial_taker_10bps | meanrev_fast | +0.0311% | +0.0206% | -0.0089% | 58.1 | 53.2 | 75.4 | 79.5 |
| edge | dial_taker_10bps | mm_tight | +0.3232% | +0.2413% | +0.2927% | 103.5 | 84.0 | 101.5 | 106.1 |
| edge | dial_taker_10bps | momentum_fast | +0.2075% | +0.1943% | +0.1703% | 94.0 | 105.1 | 109.5 | 114.8 |
| edge | dial_taker_10bps | random | +0.0509% | -0.0088% | +0.0411% | 55.8 | 56.5 | 84.5 | 92.4 |
| no_harm | base | meanrev_fast | -0.0088% | -0.0368% | -0.0006% | 3.6 | 14.9 | 8.6 | 34.0 |
| no_harm | base | mm_tight | -0.0668% | -0.0572% | -0.0330% | 5.5 | 8.0 | 15.4 | 33.2 |
| no_harm | base | momentum_fast | -0.0187% | -0.1195% | +0.0109% | 11.1 | 43.0 | 13.1 | 28.0 |
| no_harm | base | random | -0.0156% | -0.1673% | +0.0129% | 11.1 | 81.4 | 7.9 | 38.6 |
| no_harm | batch_clearing | meanrev_fast | -0.0329% | -0.0381% | -0.0084% | 8.2 | 18.0 | 15.6 | 51.8 |
| no_harm | batch_clearing | mm_tight | -0.0708% | -0.0810% | -0.0103% | 11.4 | 14.5 | 14.1 | 32.2 |
| no_harm | batch_clearing | momentum_fast | -0.0353% | -0.0198% | +0.0081% | 18.1 | 39.9 | 25.9 | 47.4 |
| no_harm | batch_clearing | random | -0.0259% | -0.2468% | +0.0214% | 13.8 | 83.2 | 12.6 | 61.5 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0132% | -0.0034% | +0.0132% | 50.4 | 16.5 | 37.2 | 46.4 |
| no_harm | exo_replay_btc | mm_tight | +0.0036% | -0.0118% | +0.0036% | 36.2 | 12.9 | 42.8 | 50.4 |
| no_harm | exo_replay_btc | momentum_fast | +0.0205% | -0.0114% | +0.0205% | 54.8 | 8.4 | 40.4 | 49.2 |
| no_harm | exo_replay_btc | random | +0.0115% | -0.0118% | +0.0114% | 51.2 | 12.8 | 38.1 | 48.4 |
| no_harm | taker_10bps | meanrev_fast | -0.0184% | -0.0729% | -0.0047% | 5.9 | 30.6 | 7.0 | 39.5 |
| no_harm | taker_10bps | mm_tight | -0.0828% | -0.0267% | -0.0240% | 11.1 | 7.4 | 16.6 | 39.0 |
| no_harm | taker_10bps | momentum_fast | -0.0214% | -0.0985% | +0.0369% | 10.0 | 34.9 | 8.9 | 26.0 |
| no_harm | taker_10bps | random | -0.0446% | -0.1871% | +0.0193% | 15.1 | 78.6 | 9.4 | 43.0 |
