# D5 best row seed0_iter_00489_policy_1 vs D4 seed0_iter_00441_policy_0 (both uncapped), no-harm cells

D5: edge +0.0844%, no-harm -0.0306%; D4: edge +0.1159%, no-harm -0.0246%

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D4 | -0.0368% | +0.0024% | -0.0392% | 10.4 | 12.9 |
| no fundamental (base, batch_clearing, taker_10bps) | D5 | -0.0405% | +0.0004% | -0.0409% | 11.0 | 11.3 |
| no fundamental vs mm_tight | D4 | -0.0735% | -0.0224% | -0.0510% | 9.3 | 15.4 |
| no fundamental vs mm_tight | D5 | -0.0848% | -0.0300% | -0.0547% | 10.6 | 12.0 |
| exo_replay_btc | D4 | +0.0122% | +0.0122% | +0.0000% | 48.2 | 39.6 |
| exo_replay_btc | D5 | -0.0008% | -0.0008% | -0.0000% | 27.7 | 54.1 |
| all no-harm | D4 | -0.0246% | +0.0048% | -0.0294% | 19.9 | 19.6 |
| all no-harm | D5 | -0.0306% | +0.0001% | -0.0307% | 15.2 | 22.0 |

| role | regime | opponent | D5 return | D4 return | D5 marked | D4 marked | D5 abs end pos | D4 abs end pos | D5 trades | D4 trades |
|---|---|---|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | +0.2316% | +0.1915% | +0.2261% | +0.1893% | 126.5 | 97.8 | 151.9 | 133.5 |
| edge | dial_batch | mm_tight | +0.0203% | +0.0533% | +0.0155% | +0.0586% | 66.8 | 58.2 | 134.0 | 118.9 |
| edge | dial_batch | momentum_fast | -0.0194% | -0.0228% | -0.0234% | -0.0399% | 76.9 | 50.4 | 115.9 | 111.2 |
| edge | dial_batch | random | +0.0283% | +0.0355% | +0.0152% | +0.0277% | 52.4 | 62.1 | 113.0 | 97.9 |
| edge | dial_high_price | meanrev_fast | +0.2304% | +0.2494% | +0.2397% | +0.2587% | 110.1 | 117.5 | 104.0 | 95.0 |
| edge | dial_high_price | mm_tight | +0.0829% | +0.1150% | +0.0660% | +0.1004% | 56.6 | 94.1 | 124.9 | 118.1 |
| edge | dial_high_price | momentum_fast | -0.0222% | +0.0176% | -0.0197% | +0.0146% | 49.5 | 64.0 | 99.9 | 96.6 |
| edge | dial_high_price | random | -0.0545% | -0.0084% | -0.0300% | +0.0323% | 59.1 | 75.4 | 97.8 | 87.6 |
| edge | dial_settlement | meanrev_fast | +0.0663% | +0.0320% | +0.0613% | +0.0295% | 71.2 | 78.5 | 101.6 | 92.2 |
| edge | dial_settlement | mm_tight | +0.0517% | +0.1622% | +0.0584% | +0.1712% | 61.0 | 90.8 | 126.9 | 109.4 |
| edge | dial_settlement | momentum_fast | -0.0309% | +0.0510% | -0.0199% | +0.0612% | 67.0 | 92.8 | 94.0 | 94.4 |
| edge | dial_settlement | random | +0.3240% | +0.3649% | +0.2206% | +0.2773% | 111.6 | 116.1 | 91.4 | 84.4 |
| edge | dial_taker_10bps | meanrev_fast | +0.0006% | +0.0311% | -0.0187% | -0.0089% | 47.0 | 58.1 | 78.2 | 75.4 |
| edge | dial_taker_10bps | mm_tight | +0.2127% | +0.3232% | +0.1976% | +0.2927% | 89.5 | 103.5 | 116.0 | 101.5 |
| edge | dial_taker_10bps | momentum_fast | +0.2192% | +0.2075% | +0.2064% | +0.1703% | 116.4 | 94.0 | 115.5 | 109.5 |
| edge | dial_taker_10bps | random | +0.0093% | +0.0509% | +0.0016% | +0.0411% | 57.9 | 55.8 | 93.9 | 84.5 |
| no_harm | base | meanrev_fast | -0.0178% | -0.0088% | -0.0048% | -0.0006% | 7.1 | 3.6 | 10.6 | 8.6 |
| no_harm | base | mm_tight | -0.0919% | -0.0668% | -0.0457% | -0.0330% | 9.1 | 5.5 | 11.9 | 15.4 |
| no_harm | base | momentum_fast | -0.0219% | -0.0187% | +0.0145% | +0.0109% | 11.1 | 11.1 | 11.2 | 13.1 |
| no_harm | base | random | -0.0303% | -0.0156% | -0.0057% | +0.0129% | 11.8 | 11.1 | 6.8 | 7.9 |
| no_harm | batch_clearing | meanrev_fast | -0.0368% | -0.0329% | -0.0113% | -0.0084% | 7.9 | 8.2 | 13.4 | 15.6 |
| no_harm | batch_clearing | mm_tight | -0.0675% | -0.0708% | -0.0135% | -0.0103% | 10.8 | 11.4 | 11.0 | 14.1 |
| no_harm | batch_clearing | momentum_fast | -0.0082% | -0.0353% | +0.0224% | +0.0081% | 14.6 | 18.1 | 20.4 | 25.9 |
| no_harm | batch_clearing | random | -0.0265% | -0.0259% | +0.0224% | +0.0214% | 13.5 | 13.8 | 13.0 | 12.6 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0030% | +0.0132% | +0.0030% | +0.0132% | 32.2 | 50.4 | 52.0 | 37.2 |
| no_harm | exo_replay_btc | mm_tight | -0.0049% | +0.0036% | -0.0049% | +0.0036% | 23.5 | 36.2 | 56.1 | 42.8 |
| no_harm | exo_replay_btc | momentum_fast | +0.0043% | +0.0205% | +0.0043% | +0.0205% | 29.2 | 54.8 | 53.9 | 40.4 |
| no_harm | exo_replay_btc | random | -0.0057% | +0.0115% | -0.0057% | +0.0114% | 25.9 | 51.2 | 54.4 | 38.1 |
| no_harm | taker_10bps | meanrev_fast | -0.0179% | -0.0184% | -0.0045% | -0.0047% | 7.5 | 5.9 | 5.8 | 7.0 |
| no_harm | taker_10bps | mm_tight | -0.0949% | -0.0828% | -0.0309% | -0.0240% | 12.0 | 11.1 | 13.2 | 16.6 |
| no_harm | taker_10bps | momentum_fast | -0.0189% | -0.0214% | +0.0505% | +0.0369% | 12.5 | 10.0 | 10.8 | 8.9 |
| no_harm | taker_10bps | random | -0.0531% | -0.0446% | +0.0116% | +0.0193% | 13.8 | 15.1 | 8.0 | 9.4 |
