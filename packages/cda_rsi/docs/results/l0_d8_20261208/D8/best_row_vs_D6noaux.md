# D8 best row vs D6-noaux and D6 best rows (all uncapped)

- D8 seed1_iter_00489_policy_0: edge -0.0072%, no-harm -0.0207%
- D6-noaux seed1_iter_00489_policy_1: edge +0.0050%, no-harm -0.0271%
- D6 seed2_iter_00489_policy_1: edge -0.0030%, no-harm -0.0193%

## No-harm groups

| cells | arm | return | marked | liquidation gap | abs end pos | trades |
|---|---|---|---|---|---|---|
| no fundamental (base, batch_clearing, taker_10bps) | D8 | -0.0141% | +0.0788% | -0.0929% | 27.2 | 100.8 |
| no fundamental (base, batch_clearing, taker_10bps) | D6-noaux | -0.0339% | +0.0224% | -0.0563% | 16.8 | 26.9 |
| no fundamental (base, batch_clearing, taker_10bps) | D6 | -0.0249% | +0.0136% | -0.0385% | 10.2 | 18.0 |
| no fundamental vs mm_tight | D8 | -0.0733% | -0.0196% | -0.0537% | 9.5 | 25.9 |
| no fundamental vs mm_tight | D6-noaux | -0.0420% | -0.0041% | -0.0379% | 7.4 | 11.8 |
| no fundamental vs mm_tight | D6 | -0.0201% | +0.0024% | -0.0225% | 4.6 | 9.2 |
| exo_replay_btc | D8 | -0.0403% | -0.0403% | -0.0000% | 70.7 | 21.5 |
| exo_replay_btc | D6-noaux | -0.0067% | -0.0067% | -0.0000% | 21.6 | 21.1 |
| exo_replay_btc | D6 | -0.0026% | -0.0026% | +0.0000% | 9.7 | 18.2 |
| all no-harm | D8 | -0.0207% | +0.0490% | -0.0697% | 38.0 | 81.0 |
| all no-harm | D6-noaux | -0.0271% | +0.0152% | -0.0422% | 18.0 | 25.4 |
| all no-harm | D6 | -0.0193% | +0.0096% | -0.0289% | 10.1 | 18.1 |

## No-information cells (no-fundamental no-harm): trades/ep / abs end pos / liquidation gap

| regime | opponent | D8 | D6-noaux | D6 |
|---|---|---|---|---|
| base | meanrev_fast | 80.6 / 16.1 / -0.0441% | 14.4 / 10.8 / -0.0204% | 11.0 / 7.4 / -0.0156% |
| base | mm_tight | 28.6 / 11.9 / -0.0712% | 13.9 / 6.1 / -0.0329% | 11.5 / 6.1 / -0.0284% |
| base | momentum_fast | 132.2 / 47.6 / -0.1577% | 53.0 / 24.6 / -0.1327% | 26.5 / 10.4 / -0.0511% |
| base | random | 114.6 / 21.9 / -0.0956% | 23.4 / 25.9 / -0.0933% | 14.4 / 13.0 / -0.0551% |
| batch_clearing | meanrev_fast | 82.0 / 17.6 / -0.0198% | 28.0 / 13.0 / -0.0351% | 15.4 / 12.0 / -0.0446% |
| batch_clearing | mm_tight | 28.0 / 8.4 / -0.0504% | 11.4 / 7.6 / -0.0357% | 8.2 / 3.8 / -0.0173% |
| batch_clearing | momentum_fast | 214.5 / 56.9 / -0.1817% | 48.2 / 28.8 / -0.0535% | 47.1 / 17.5 / -0.0522% |
| batch_clearing | random | 95.5 / 27.5 / -0.0804% | 20.2 / 8.2 / -0.0451% | 13.8 / 7.4 / -0.0384% |
| taker_10bps | meanrev_fast | 74.0 / 23.1 / -0.0673% | 19.0 / 9.9 / -0.0206% | 14.0 / 11.4 / -0.0231% |
| taker_10bps | mm_tight | 21.0 / 8.4 / -0.0395% | 10.0 / 8.4 / -0.0452% | 7.9 / 4.0 / -0.0218% |
| taker_10bps | momentum_fast | 236.2 / 58.0 / -0.1713% | 59.8 / 38.0 / -0.0804% | 32.2 / 13.9 / -0.0433% |
| taker_10bps | random | 102.1 / 28.5 / -0.1362% | 21.4 / 19.9 / -0.0808% | 14.0 / 16.0 / -0.0711% |

## Trades per episode in the edge cells

| cells | D8 | D6-noaux | D6 |
|---|---|---|---|
| all edge | 37.8 | 11.7 | 17.8 |
| dial_batch | 30.3 | 10.8 | 16.8 |
| dial_high_price | 39.9 | 11.2 | 21.0 |
| dial_settlement | 34.8 | 11.9 | 15.1 |
| dial_taker_10bps | 46.2 | 13.0 | 18.3 |

## Every cell (return / abs end pos / trades)

| role | regime | opponent | D8 | D6-noaux | D6 |
|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -0.0293% / 19.2 / 31.2 | +0.0080% / 8.1 / 10.0 | +0.0042% / 11.2 / 13.6 |
| edge | dial_batch | mm_tight | +0.0029% / 11.8 / 19.4 | -0.0007% / 18.0 / 8.0 | -0.0136% / 9.1 / 11.0 |
| edge | dial_batch | momentum_fast | +0.0052% / 21.0 / 39.9 | +0.0092% / 12.5 / 11.9 | +0.0265% / 24.1 / 26.6 |
| edge | dial_batch | random | +0.0099% / 13.0 / 30.6 | -0.0161% / 19.4 / 13.5 | -0.0299% / 10.8 / 16.0 |
| edge | dial_high_price | meanrev_fast | -0.0342% / 15.0 / 29.8 | +0.0018% / 9.1 / 10.6 | -0.0147% / 18.4 / 16.4 |
| edge | dial_high_price | mm_tight | +0.0068% / 19.1 / 37.0 | -0.0098% / 11.1 / 14.0 | -0.0025% / 14.2 / 19.9 |
| edge | dial_high_price | momentum_fast | -0.0540% / 28.5 / 59.4 | +0.0021% / 10.8 / 11.4 | -0.0280% / 15.4 / 30.6 |
| edge | dial_high_price | random | -0.0075% / 24.9 / 33.4 | -0.0201% / 18.6 / 8.8 | -0.0245% / 13.6 / 17.1 |
| edge | dial_settlement | meanrev_fast | +0.0178% / 14.1 / 34.2 | +0.0083% / 13.0 / 14.8 | -0.0044% / 14.2 / 18.6 |
| edge | dial_settlement | mm_tight | -0.0105% / 17.2 / 22.8 | -0.0124% / 10.2 / 10.0 | -0.0113% / 8.0 / 13.0 |
| edge | dial_settlement | momentum_fast | -0.0003% / 26.2 / 46.9 | +0.0404% / 17.1 / 14.2 | +0.0298% / 18.4 / 18.9 |
| edge | dial_settlement | random | -0.0090% / 17.4 / 35.1 | +0.0380% / 10.6 / 8.8 | +0.0478% / 13.2 / 9.9 |
| edge | dial_taker_10bps | meanrev_fast | -0.0005% / 27.6 / 44.0 | +0.0221% / 19.4 / 13.2 | -0.0044% / 15.2 / 13.8 |
| edge | dial_taker_10bps | mm_tight | -0.0150% / 16.2 / 38.1 | +0.0400% / 16.0 / 13.5 | +0.0250% / 17.6 / 17.8 |
| edge | dial_taker_10bps | momentum_fast | +0.0000% / 21.6 / 63.5 | -0.0223% / 16.8 / 13.8 | -0.0352% / 21.6 / 28.0 |
| edge | dial_taker_10bps | random | +0.0023% / 25.2 / 39.0 | -0.0090% / 15.2 / 11.5 | -0.0132% / 17.5 / 13.8 |
| no_harm | base | meanrev_fast | -0.0232% / 16.1 / 80.6 | -0.0138% / 10.8 / 14.4 | -0.0160% / 7.4 / 11.0 |
| no_harm | base | mm_tight | -0.0831% / 11.9 / 28.6 | -0.0354% / 6.1 / 13.9 | -0.0284% / 6.1 / 11.5 |
| no_harm | base | momentum_fast | -0.0525% / 47.6 / 132.2 | -0.1011% / 24.6 / 53.0 | -0.0022% / 10.4 / 26.5 |
| no_harm | base | random | -0.0709% / 21.9 / 114.6 | -0.0512% / 25.9 / 23.4 | -0.0339% / 13.0 / 14.4 |
| no_harm | batch_clearing | meanrev_fast | +0.0004% / 17.6 / 82.0 | -0.0336% / 13.0 / 28.0 | -0.0484% / 12.0 / 15.4 |
| no_harm | batch_clearing | mm_tight | -0.0494% / 8.4 / 28.0 | -0.0295% / 7.6 / 11.4 | -0.0103% / 3.8 / 8.2 |
| no_harm | batch_clearing | momentum_fast | +0.1410% / 56.9 / 214.5 | -0.0325% / 28.8 / 48.2 | -0.0712% / 17.5 / 47.1 |
| no_harm | batch_clearing | random | +0.0028% / 27.5 / 95.5 | -0.0274% / 8.2 / 20.2 | -0.0334% / 7.4 / 13.8 |
| no_harm | exo_replay_btc | meanrev_fast | -0.0345% / 68.8 / 24.0 | -0.0049% / 16.4 / 21.2 | -0.0018% / 11.0 / 18.4 |
| no_harm | exo_replay_btc | mm_tight | -0.0439% / 73.0 / 20.9 | -0.0079% / 27.9 / 21.9 | -0.0034% / 10.2 / 18.8 |
| no_harm | exo_replay_btc | momentum_fast | -0.0423% / 69.9 / 19.5 | -0.0066% / 19.2 / 21.5 | -0.0036% / 9.5 / 19.1 |
| no_harm | exo_replay_btc | random | -0.0404% / 71.0 / 21.8 | -0.0075% / 22.9 / 19.9 | -0.0016% / 8.0 / 16.6 |
| no_harm | taker_10bps | meanrev_fast | -0.0423% / 23.1 / 74.0 | -0.0163% / 9.9 / 19.0 | -0.0187% / 11.4 / 14.0 |
| no_harm | taker_10bps | mm_tight | -0.0875% / 8.4 / 21.0 | -0.0611% / 8.4 / 10.0 | -0.0215% / 4.0 / 7.9 |
| no_harm | taker_10bps | momentum_fast | +0.0946% / 58.0 / 236.2 | +0.0453% / 38.0 / 59.8 | +0.0197% / 13.9 / 32.2 |
| no_harm | taker_10bps | random | +0.0003% / 28.5 / 102.1 | -0.0497% / 19.9 / 21.4 | -0.0344% / 16.0 / 14.0 |
