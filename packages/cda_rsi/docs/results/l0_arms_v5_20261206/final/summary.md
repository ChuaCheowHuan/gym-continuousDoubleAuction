# Final checkpoints (iteration 489), per cell, mean over 3 seeds x 2 modules

## References (validation split)

| seat | edge | no-harm | score | abs end pos (edge cells) | trades (edge cells) |
|---|---|---|---|---|---|
| predictor | +0.1353% | -0.1938% | -0.0293% | 75.5 (80.3) | 98.5 (133.0) |
| D1_clone | +0.0809% | -0.0969% | -0.0080% | 60.9 (81.0) | 85.0 (119.3) |
| D2_clone | +0.0809% | -0.0969% | -0.0080% | 60.9 (81.0) | 85.0 (119.3) |

## D0 (6 modules)

edge -0.0110% (predictor calibration +0.135%), no-harm -0.3412%; mean |end position| 45.7 (edge 34.9, no-harm 56.6)

| role | regime | opponent | return | predictor | vs predictor | abs end pos | trades |
|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | -0.0192% | +0.3081% | -0.3273% | 27.0 | 14.4 |
| edge | dial_batch | mm_tight | +0.0006% | -0.0131% | +0.0138% | 26.5 | 13.4 |
| edge | dial_batch | momentum_fast | +0.0024% | +0.0212% | -0.0188% | 28.9 | 24.1 |
| edge | dial_batch | random | -0.0165% | +0.0942% | -0.1107% | 35.5 | 17.3 |
| edge | dial_high_price | meanrev_fast | -0.0273% | +0.3878% | -0.4151% | 36.4 | 21.4 |
| edge | dial_high_price | mm_tight | -0.0113% | +0.1138% | -0.1251% | 35.5 | 18.4 |
| edge | dial_high_price | momentum_fast | -0.0287% | +0.0409% | -0.0695% | 34.5 | 30.8 |
| edge | dial_high_price | random | -0.0079% | -0.0098% | +0.0019% | 36.0 | 18.8 |
| edge | dial_settlement | meanrev_fast | +0.0037% | +0.1528% | -0.1491% | 43.4 | 23.3 |
| edge | dial_settlement | mm_tight | -0.0212% | +0.0613% | -0.0825% | 38.9 | 19.0 |
| edge | dial_settlement | momentum_fast | +0.0002% | +0.0575% | -0.0573% | 36.4 | 29.3 |
| edge | dial_settlement | random | -0.0169% | +0.3738% | -0.3907% | 37.2 | 18.1 |
| edge | dial_taker_10bps | meanrev_fast | -0.0062% | +0.0143% | -0.0205% | 32.6 | 21.2 |
| edge | dial_taker_10bps | mm_tight | +0.0080% | +0.2880% | -0.2800% | 36.9 | 18.8 |
| edge | dial_taker_10bps | momentum_fast | -0.0118% | +0.1135% | -0.1253% | 39.0 | 28.4 |
| edge | dial_taker_10bps | random | -0.0243% | +0.1598% | -0.1841% | 33.8 | 18.2 |
| no_harm | base | meanrev_fast | -0.1075% | -0.1152% | +0.0077% | 37.2 | 46.9 |
| no_harm | base | mm_tight | -0.2526% | -0.7139% | +0.4613% | 36.3 | 30.2 |
| no_harm | base | momentum_fast | -1.1095% | -0.3565% | -0.7530% | 104.7 | 137.4 |
| no_harm | base | random | -0.3380% | -0.1552% | -0.1828% | 75.5 | 52.4 |
| no_harm | batch_clearing | meanrev_fast | -0.1130% | -0.1025% | -0.0105% | 36.5 | 45.5 |
| no_harm | batch_clearing | mm_tight | -0.2430% | -0.6678% | +0.4249% | 31.5 | 24.7 |
| no_harm | batch_clearing | momentum_fast | -0.7533% | -0.0208% | -0.7325% | 82.2 | 126.1 |
| no_harm | batch_clearing | random | -0.2569% | -0.3415% | +0.0846% | 53.6 | 44.4 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0082% | +0.0931% | -0.0849% | 46.0 | 18.8 |
| no_harm | exo_replay_btc | mm_tight | -0.0037% | +0.0977% | -0.1013% | 50.6 | 18.6 |
| no_harm | exo_replay_btc | momentum_fast | +0.0020% | +0.1110% | -0.1090% | 48.3 | 18.7 |
| no_harm | exo_replay_btc | random | -0.0011% | +0.0991% | -0.1002% | 44.4 | 17.2 |
| no_harm | taker_10bps | meanrev_fast | -0.1576% | -0.1145% | -0.0431% | 44.5 | 47.4 |
| no_harm | taker_10bps | mm_tight | -0.2556% | -0.7063% | +0.4506% | 31.4 | 27.3 |
| no_harm | taker_10bps | momentum_fast | -1.5099% | -0.1542% | -1.3557% | 115.6 | 151.8 |
| no_harm | taker_10bps | random | -0.3681% | -0.0537% | -0.3144% | 67.1 | 49.2 |

## D1 (6 modules)

edge +0.0045% (predictor calibration +0.135%), no-harm -0.0106%; mean |end position| 12.1 (edge 8.1, no-harm 16.0)

| role | regime | opponent | return | predictor | vs predictor | abs end pos | trades |
|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | +0.0018% | +0.3081% | -0.3063% | 6.0 | 3.2 |
| edge | dial_batch | mm_tight | +0.0034% | -0.0131% | +0.0166% | 4.7 | 2.6 |
| edge | dial_batch | momentum_fast | -0.0011% | +0.0212% | -0.0223% | 5.3 | 2.3 |
| edge | dial_batch | random | +0.0015% | +0.0942% | -0.0927% | 5.6 | 3.0 |
| edge | dial_high_price | meanrev_fast | +0.0089% | +0.3878% | -0.3789% | 12.9 | 4.1 |
| edge | dial_high_price | mm_tight | +0.0078% | +0.1138% | -0.1060% | 5.0 | 2.3 |
| edge | dial_high_price | momentum_fast | +0.0006% | +0.0409% | -0.0403% | 9.4 | 3.7 |
| edge | dial_high_price | random | -0.0032% | -0.0098% | +0.0066% | 8.6 | 3.2 |
| edge | dial_settlement | meanrev_fast | -0.0051% | +0.1528% | -0.1579% | 12.9 | 5.1 |
| edge | dial_settlement | mm_tight | -0.0012% | +0.0613% | -0.0624% | 5.6 | 3.1 |
| edge | dial_settlement | momentum_fast | +0.0043% | +0.0575% | -0.0532% | 7.6 | 3.6 |
| edge | dial_settlement | random | +0.0151% | +0.3738% | -0.3587% | 9.6 | 3.0 |
| edge | dial_taker_10bps | meanrev_fast | +0.0041% | +0.0143% | -0.0101% | 10.7 | 3.6 |
| edge | dial_taker_10bps | mm_tight | +0.0088% | +0.2880% | -0.2792% | 5.5 | 2.8 |
| edge | dial_taker_10bps | momentum_fast | +0.0159% | +0.1135% | -0.0976% | 11.6 | 4.9 |
| edge | dial_taker_10bps | random | +0.0112% | +0.1598% | -0.1486% | 8.8 | 3.2 |
| no_harm | base | meanrev_fast | -0.0157% | -0.1152% | +0.0995% | 4.7 | 3.4 |
| no_harm | base | mm_tight | -0.0165% | -0.7139% | +0.6974% | 2.2 | 2.5 |
| no_harm | base | momentum_fast | -0.0198% | -0.3565% | +0.3368% | 12.4 | 8.3 |
| no_harm | base | random | -0.0241% | -0.1552% | +0.1311% | 7.8 | 3.9 |
| no_harm | batch_clearing | meanrev_fast | -0.0213% | -0.1025% | +0.0812% | 5.1 | 3.4 |
| no_harm | batch_clearing | mm_tight | -0.0098% | -0.6678% | +0.6580% | 2.7 | 2.7 |
| no_harm | batch_clearing | momentum_fast | -0.0143% | -0.0208% | +0.0065% | 10.7 | 11.4 |
| no_harm | batch_clearing | random | -0.0281% | -0.3415% | +0.3134% | 10.9 | 5.9 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0139% | +0.0931% | -0.0792% | 44.9 | 33.3 |
| no_harm | exo_replay_btc | mm_tight | +0.0069% | +0.0977% | -0.0908% | 40.4 | 36.8 |
| no_harm | exo_replay_btc | momentum_fast | +0.0097% | +0.1110% | -0.1013% | 42.8 | 34.3 |
| no_harm | exo_replay_btc | random | +0.0076% | +0.0991% | -0.0915% | 45.6 | 34.7 |
| no_harm | taker_10bps | meanrev_fast | -0.0076% | -0.1145% | +0.1069% | 2.7 | 2.3 |
| no_harm | taker_10bps | mm_tight | -0.0191% | -0.7063% | +0.6872% | 2.9 | 2.7 |
| no_harm | taker_10bps | momentum_fast | -0.0018% | -0.1542% | +0.1524% | 8.7 | 10.0 |
| no_harm | taker_10bps | random | -0.0299% | -0.0537% | +0.0238% | 12.1 | 5.6 |

## D2 (6 modules)

edge +0.0239% (predictor calibration +0.135%), no-harm -0.0164%; mean |end position| 32.0 (edge 38.7, no-harm 25.2)

| role | regime | opponent | return | predictor | vs predictor | abs end pos | trades |
|---|---|---|---|---|---|---|---|
| edge | dial_batch | meanrev_fast | +0.0055% | +0.3081% | -0.3026% | 24.5 | 11.9 |
| edge | dial_batch | mm_tight | +0.0397% | -0.0131% | +0.0528% | 27.0 | 12.1 |
| edge | dial_batch | momentum_fast | +0.0277% | +0.0212% | +0.0065% | 51.0 | 26.2 |
| edge | dial_batch | random | -0.0093% | +0.0942% | -0.1035% | 45.3 | 17.0 |
| edge | dial_high_price | meanrev_fast | +0.0406% | +0.3878% | -0.3472% | 43.2 | 18.5 |
| edge | dial_high_price | mm_tight | +0.0273% | +0.1138% | -0.0865% | 32.1 | 14.4 |
| edge | dial_high_price | momentum_fast | +0.0121% | +0.0409% | -0.0288% | 59.3 | 29.2 |
| edge | dial_high_price | random | -0.0015% | -0.0098% | +0.0082% | 39.2 | 15.9 |
| edge | dial_settlement | meanrev_fast | -0.0082% | +0.1528% | -0.1610% | 40.0 | 20.4 |
| edge | dial_settlement | mm_tight | +0.0253% | +0.0613% | -0.0359% | 24.4 | 12.1 |
| edge | dial_settlement | momentum_fast | +0.0427% | +0.0575% | -0.0148% | 38.5 | 22.9 |
| edge | dial_settlement | random | +0.0651% | +0.3738% | -0.3087% | 35.4 | 13.3 |
| edge | dial_taker_10bps | meanrev_fast | +0.0602% | +0.0143% | +0.0459% | 41.4 | 16.5 |
| edge | dial_taker_10bps | mm_tight | +0.0418% | +0.2880% | -0.2462% | 28.8 | 13.5 |
| edge | dial_taker_10bps | momentum_fast | +0.0112% | +0.1135% | -0.1023% | 54.0 | 29.1 |
| edge | dial_taker_10bps | random | +0.0024% | +0.1598% | -0.1575% | 35.8 | 13.5 |
| no_harm | base | meanrev_fast | -0.0222% | -0.1152% | +0.0930% | 10.1 | 13.7 |
| no_harm | base | mm_tight | -0.0333% | -0.7139% | +0.6806% | 7.1 | 8.7 |
| no_harm | base | momentum_fast | -0.0417% | -0.3565% | +0.3149% | 27.8 | 29.3 |
| no_harm | base | random | -0.0231% | -0.1552% | +0.1321% | 19.6 | 16.4 |
| no_harm | batch_clearing | meanrev_fast | -0.0209% | -0.1025% | +0.0816% | 13.9 | 17.6 |
| no_harm | batch_clearing | mm_tight | -0.0484% | -0.6678% | +0.6194% | 9.5 | 10.7 |
| no_harm | batch_clearing | momentum_fast | -0.0207% | -0.0208% | +0.0001% | 37.1 | 45.6 |
| no_harm | batch_clearing | random | -0.0331% | -0.3415% | +0.3083% | 17.2 | 16.4 |
| no_harm | exo_replay_btc | meanrev_fast | +0.0112% | +0.0931% | -0.0819% | 46.5 | 29.8 |
| no_harm | exo_replay_btc | mm_tight | +0.0054% | +0.0977% | -0.0923% | 45.9 | 30.6 |
| no_harm | exo_replay_btc | momentum_fast | +0.0098% | +0.1110% | -0.1012% | 49.6 | 30.3 |
| no_harm | exo_replay_btc | random | +0.0061% | +0.0991% | -0.0931% | 45.1 | 28.5 |
| no_harm | taker_10bps | meanrev_fast | -0.0205% | -0.1145% | +0.0940% | 12.6 | 14.9 |
| no_harm | taker_10bps | mm_tight | -0.0276% | -0.7063% | +0.6786% | 7.9 | 10.4 |
| no_harm | taker_10bps | momentum_fast | +0.0039% | -0.1542% | +0.1581% | 28.5 | 28.0 |
| no_harm | taker_10bps | random | -0.0080% | -0.0537% | +0.0457% | 24.2 | 18.7 |

