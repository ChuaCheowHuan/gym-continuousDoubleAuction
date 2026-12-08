# D9 no-harm diagnostic: where do the high-edge modules lose?

Read-only scoring of D9 checkpoints, cell by cell: uncapped, validation split, evaluator 25f2d3f7, the same scoring as l0/D9/cells. Each row's no-harm score is the mean return over its 16 no-harm cells: 12 no-fundamental (base, batch_clearing, taker_10bps x 4 bots) and 4 exo_replay_btc. Returns are per-episode means; liquidation gap = return - marked.

Copied from Huan's PC (`rsi_runs\out\p_20261206\l0\D9\diag\diag.md`, driver `rsi_runs\p15_d9diag.py`, 2026-12-08), verbatim except that the per-cell section ("Every no-harm cell", one 16-row table per checkpoint) stays on the PC.

## (a) No-harm split: exo_replay_btc vs no fundamental

| row | role | edge | no-harm | no-fund mean return | exo_replay mean return | no-fund contribution | exo contribution | share from no-fund |
|---|---|---|---|---|---|---|---|---|
| seed0_iter_00392_policy_0 | high edge | +0.3351% | -0.1889% | -0.2769% | +0.0753% | -0.2077% | +0.0188% | 110% |
| seed0_iter_00441_policy_0 | high edge | +0.2543% | -0.2822% | -0.4031% | +0.0805% | -0.3023% | +0.0201% | 107% |
| seed0_iter_00489_policy_0 | high edge | +0.1857% | -0.2855% | -0.4073% | +0.0799% | -0.3055% | +0.0200% | 107% |
| seed1_iter_00441_policy_1 | high edge | +0.1569% | -0.3110% | -0.4038% | -0.0326% | -0.3028% | -0.0082% | 97% |
| seed2_iter_00392_policy_0 | high edge | +0.1653% | -0.3501% | -0.4598% | -0.0210% | -0.3449% | -0.0052% | 99% |
| seed2_iter_00441_policy_0 | high edge | +0.1637% | -0.2747% | -0.3521% | -0.0427% | -0.2641% | -0.0107% | 96% |
| seed0_iter_00392_policy_1 | partner | -0.1547% | -0.2872% | -0.3799% | -0.0090% | -0.2849% | -0.0022% | 99% |
| seed1_iter_00441_policy_0 | partner | +0.0259% | -0.0278% | -0.0362% | -0.0027% | -0.0272% | -0.0007% | 98% |
| seed2_iter_00392_policy_1 | partner | +0.0205% | -0.1533% | -0.2163% | +0.0356% | -0.1622% | +0.0089% | 106% |
| seed1_iter_00489_policy_0 | best row (ref) | -0.0057% | -0.0225% | -0.0256% | -0.0133% | -0.0192% | -0.0033% | 85% |

## (c) No-fundamental loss: at the mark vs liquidation gap; and (d) edge-cell behaviour

| row | role | no-fund return | marked | liq gap | no-fund abs end pos | no-fund trades | edge abs end pos | edge trades | exo abs end pos | exo trades |
|---|---|---|---|---|---|---|---|---|---|---|
| seed0_iter_00392_policy_0 | high edge | -0.2769% | +0.0280% | -0.3050% | 117.0 | 276.2 | 750.5 | 247.9 | 145.2 | 34.8 |
| seed0_iter_00441_policy_0 | high edge | -0.4031% | -0.1118% | -0.2913% | 124.6 | 301.1 | 625.6 | 220.6 | 145.5 | 36.1 |
| seed0_iter_00489_policy_0 | high edge | -0.4073% | +0.0623% | -0.4696% | 161.5 | 265.5 | 453.8 | 166.1 | 142.2 | 34.7 |
| seed1_iter_00441_policy_1 | high edge | -0.4038% | +0.1642% | -0.5679% | 162.1 | 132.2 | 295.3 | 138.9 | 65.6 | 37.1 |
| seed2_iter_00392_policy_0 | high edge | -0.4598% | +0.2754% | -0.7352% | 277.2 | 414.8 | 488.3 | 222.0 | 33.5 | 49.5 |
| seed2_iter_00441_policy_0 | high edge | -0.3521% | +0.2128% | -0.5649% | 228.0 | 409.4 | 477.0 | 231.6 | 64.1 | 56.6 |
| seed0_iter_00392_policy_1 | partner | -0.3799% | -0.0622% | -0.3177% | 74.2 | 186.9 | 217.2 | 102.8 | 22.6 | 25.7 |
| seed1_iter_00441_policy_0 | partner | -0.0362% | +0.0397% | -0.0759% | 24.0 | 31.6 | 56.1 | 62.2 | 20.7 | 20.2 |
| seed2_iter_00392_policy_1 | partner | -0.2163% | -0.0686% | -0.1476% | 32.4 | 72.7 | 59.3 | 52.4 | 77.5 | 23.4 |
| seed1_iter_00489_policy_0 | best row (ref) | -0.0256% | +0.0120% | -0.0376% | 11.9 | 19.1 | 27.4 | 27.1 | 26.1 | 15.9 |

## (b) No-fundamental cells per opponent and per regime (return | marked | liq gap | abs end pos | trades)

### Per opponent (mean over the 3 regimes)

| row | meanrev_fast | mm_tight | momentum_fast | random |
|---|---|---|---|---|
| seed0_iter_00392_policy_0 | -0.1142% (-0.1074% gap, 43 lots) | -0.4084% (-0.2670% gap, 48 lots) | -0.2626% (-0.3678% gap, 261 lots) | -0.3225% (-0.4777% gap, 116 lots) |
| seed0_iter_00441_policy_0 | -0.1253% (-0.1135% gap, 63 lots) | -0.6819% (-0.4476% gap, 91 lots) | -0.4897% (-0.2420% gap, 244 lots) | -0.3154% (-0.3623% gap, 100 lots) |
| seed0_iter_00489_policy_0 | -0.2245% (-0.2158% gap, 76 lots) | -0.1264% (-0.1145% gap, 27 lots) | -0.7045% (-0.5271% gap, 341 lots) | -0.5740% (-1.0210% gap, 203 lots) |
| seed1_iter_00441_policy_1 | -0.3989% (-0.4148% gap, 152 lots) | -0.1744% (-0.4833% gap, 82 lots) | -0.4112% (-0.1792% gap, 184 lots) | -0.6305% (-1.1943% gap, 229 lots) |
| seed2_iter_00392_policy_0 | -0.6557% (-0.8565% gap, 233 lots) | -0.6083% (-0.6295% gap, 227 lots) | -0.1639% (-0.6678% gap, 251 lots) | -0.4114% (-0.7872% gap, 398 lots) |
| seed2_iter_00441_policy_0 | -0.3606% (-0.5181% gap, 173 lots) | -0.5892% (-0.5448% gap, 175 lots) | -0.2577% (-0.5829% gap, 246 lots) | -0.2008% (-0.6140% gap, 318 lots) |
| seed0_iter_00392_policy_1 | -0.1976% (-0.2139% gap, 64 lots) | -0.7720% (-0.5081% gap, 82 lots) | -0.2289% (-0.2578% gap, 70 lots) | -0.3212% (-0.2911% gap, 81 lots) |
| seed1_iter_00441_policy_0 | -0.0361% (-0.0456% gap, 22 lots) | -0.0186% (-0.0468% gap, 11 lots) | -0.0656% (-0.1289% gap, 39 lots) | -0.0246% (-0.0824% gap, 25 lots) |
| seed2_iter_00392_policy_1 | -0.0967% (-0.0878% gap, 31 lots) | -0.2621% (-0.1614% gap, 27 lots) | -0.2480% (-0.1705% gap, 28 lots) | -0.2582% (-0.1707% gap, 44 lots) |
| seed1_iter_00489_policy_0 | -0.0198% (-0.0243% gap, 11 lots) | -0.0308% (-0.0260% gap, 7 lots) | -0.0324% (-0.0571% gap, 18 lots) | -0.0193% (-0.0431% gap, 12 lots) |

### Per regime (mean over the 4 bots)

| row | base | batch_clearing | taker_10bps | exo_replay_btc |
|---|---|---|---|---|
| seed0_iter_00392_policy_0 | -0.3442% (-0.3652% gap, 146 lots) | -0.2375% (-0.2279% gap, 81 lots) | -0.2491% (-0.3218% gap, 124 lots) | +0.0753% (+0.0000% gap, 145 lots) |
| seed0_iter_00441_policy_0 | -0.3804% (-0.3061% gap, 138 lots) | -0.3582% (-0.2580% gap, 108 lots) | -0.4707% (-0.3098% gap, 128 lots) | +0.0805% (+0.0000% gap, 146 lots) |
| seed0_iter_00489_policy_0 | -0.4684% (-0.5706% gap, 195 lots) | -0.3686% (-0.4469% gap, 131 lots) | -0.3850% (-0.3914% gap, 159 lots) | +0.0799% (+0.0000% gap, 142 lots) |
| seed1_iter_00441_policy_1 | -0.4242% (-0.6099% gap, 173 lots) | -0.3922% (-0.5676% gap, 152 lots) | -0.3949% (-0.5262% gap, 161 lots) | -0.0326% (-0.0000% gap, 66 lots) |
| seed2_iter_00392_policy_0 | -0.6634% (-0.8681% gap, 285 lots) | -0.3693% (-0.5954% gap, 232 lots) | -0.3468% (-0.7422% gap, 314 lots) | -0.0210% (+0.0000% gap, 34 lots) |
| seed2_iter_00441_policy_0 | -0.5133% (-0.6584% gap, 241 lots) | -0.2206% (-0.4276% gap, 175 lots) | -0.3223% (-0.6088% gap, 269 lots) | -0.0427% (-0.0000% gap, 64 lots) |
| seed0_iter_00392_policy_1 | -0.3223% (-0.3101% gap, 71 lots) | -0.4397% (-0.3448% gap, 76 lots) | -0.3777% (-0.2983% gap, 75 lots) | -0.0090% (-0.0000% gap, 23 lots) |
| seed1_iter_00441_policy_0 | -0.0489% (-0.0921% gap, 27 lots) | -0.0293% (-0.0580% gap, 18 lots) | -0.0304% (-0.0777% gap, 27 lots) | -0.0027% (-0.0000% gap, 21 lots) |
| seed2_iter_00392_policy_1 | -0.2282% (-0.1763% gap, 33 lots) | -0.2177% (-0.1327% gap, 33 lots) | -0.2029% (-0.1338% gap, 31 lots) | +0.0356% (+0.0000% gap, 78 lots) |
| seed1_iter_00489_policy_0 | -0.0429% (-0.0517% gap, 14 lots) | -0.0149% (-0.0303% gap, 10 lots) | -0.0189% (-0.0309% gap, 11 lots) | -0.0133% (-0.0000% gap, 26 lots) |

## Reading

**Where the loss sits.** Almost all of the no-harm loss comes from the 12 no-fundamental cells: 96-110% for every high-edge row. exo_replay_btc is roughly neutral: -0.04% to +0.08% mean return, with a liquidation gap of exactly 0 there (it marks to the replayed price).

**Inventory into liquidation, not trading at the mark.** In the no-fundamental cells, 5 of the 6 high-edge rows have a *positive* marked return, from +0.03% to +0.28%. Their whole loss is the liquidation gap, from -0.29% to -0.74%. In other words, they trade profitably at the mark, then end the episode holding 117-277 lots, and closing out that position against a market with no fundamental anchor costs more than everything they earned. Only seed0 iter 441 also loses at the mark (-0.11%), and it still loses -0.29% more in the gap. The partner modules show the same pattern on a smaller scale.

**Against which bots.** All four bots, so the loss is not specific to one opponent. The gap is generally largest against random (down to -1.19%) and momentum_fast (end positions of 184-341 lots, the biggest of any bot). Against meanrev_fast and mm_tight it is smaller for seed0, but large for seed2. All three regimes lose by similar amounts, and base is usually the worst.

**Do they carry edge-market behaviour into the no-information markets? Yes.** The modules that hold large positions in the edge cells (295-750 lots, 139-248 trades) also hold large positions in the no-information cells:
- 117-277 lots and 132-415 trades for the high-edge rows;
- 24-74 lots and 32-187 trades for the partners;
- 12 lots and 19 trades for the best row.

Every high-edge row has a much larger no-fundamental end position than the best row. In this sample, edge and no-harm move in opposite directions, with abs end position as the common driver. The modules have not learned to tell when there is information to trade on. They build inventory everywhere, and only in the edge markets does that inventory pay off.

**Implication.** The no-harm failure is an end-of-episode inventory problem, not an execution problem. Changes that target it directly should keep the edge and fix no-harm. Two examples:
- a training penalty on terminal or held inventory;
- making the agent flatten before the horizon in the no-fundamental regimes.

By contrast, more anti-overtrading pressure (trade counts) would tackle the wrong measure.

## Note added in the cloud

D9 already trains with both of those penalties in the no-fundamental markets: `step_charge` (every step valued at gym-CDA's liquidation value) and `flatten` (0.02 x |position| x mid / starting NAV on each of the last 64 steps). The high-edge modules held 117-277 lots there anyway, so at these strengths the charges do not make the policy tell the two kinds of market apart.
