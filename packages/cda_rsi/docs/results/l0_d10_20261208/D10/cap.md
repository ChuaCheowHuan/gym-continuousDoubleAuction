# D10 with the position-cap overlay, caps 20 and 50 (validation)

Scoring only: evaluator 25f2d3f7, validation split, the shared baselines and the same cells as the uncapped D10 scoring. Overlay as in the D3 cap20 check (Phase 5c risk overlay seat): cap 20 = phi max_position 20, inv_soft 10, inv_skew 1.0, max_loss 0; cap 50 = max_position 50, inv_soft 25, inv_skew 1.0, max_loss 0. Uncapped values come from the D10/D9 curve rows (gate) and the cached uncapped cell records (groups). Gate = sanity_gate.decide (beats passive and random on the edge cells, no-harm within the 0.01% margin).

Copied from Huan's PC (`l0\D10\cap\cap.md`, driver `rsi_runs\p17_d10cap.py`, 2026-12-09 08:35-08:47 PC time, cda_rsi 11217fd). The gate table and the reading are verbatim. Only the best row's group table is kept here; the other rows' group tables stay on the PC.

## Gate

| arm | row | role | setting | edge | p vs passive | p vs random | no-harm vs passive | gate |
|---|---|---|---|---|---|---|---|---|
| D10 | seed2_iter_00489_policy_0 | best row | uncapped | +0.6290% | 0.0166 | 0.0114 | -0.0687% | fail |
| D10 | seed2_iter_00489_policy_0 | best row | cap 20 | -0.0068% | 0.9 | 0.0103 | -0.1141% | fail |
| D10 | seed2_iter_00489_policy_0 | best row | cap 50 | +0.0083% | 0.244 | 0.000759 | -0.4168% | fail |
| D10 | seed2_iter_00441_policy_0 | top-5 edge | uncapped | +0.7689% | 0.013 | 0.00944 | -0.0825% | fail |
| D10 | seed2_iter_00441_policy_0 | top-5 edge | cap 20 | -0.0080% | 0.913 | 0.0119 | -0.1253% | fail |
| D10 | seed2_iter_00441_policy_0 | top-5 edge | cap 50 | +0.0108% | 0.204 | 0.000808 | -0.4264% | fail |
| D10 | seed1_iter_00489_policy_1 | top-5 edge | uncapped | +0.7626% | 0.0122 | 0.00892 | -0.4791% | fail |
| D10 | seed1_iter_00489_policy_1 | top-5 edge | cap 20 | +0.0083% | 0.0386 | 0.00138 | -0.1063% | fail |
| D10 | seed1_iter_00489_policy_1 | top-5 edge | cap 50 | +0.0309% | 0.0132 | 6.84e-05 | -0.2032% | fail |
| D10 | seed2_iter_00392_policy_0 | top-5 edge | uncapped | +0.7340% | 0.0139 | 0.00992 | -0.2437% | fail |
| D10 | seed2_iter_00392_policy_0 | top-5 edge | cap 20 | -0.0137% | 0.989 | 0.0375 | -0.0948% | fail |
| D10 | seed2_iter_00392_policy_0 | top-5 edge | cap 50 | +0.0058% | 0.331 | 0.00245 | -0.3550% | fail |
| D10 | seed1_iter_00489_policy_0 | top-5 edge | uncapped | +0.6696% | 0.00904 | 0.00599 | -0.2409% | fail |
| D10 | seed1_iter_00489_policy_0 | top-5 edge | cap 20 | +0.0023% | 0.315 | 0.00286 | -0.0756% | fail |
| D10 | seed1_iter_00489_policy_0 | top-5 edge | cap 50 | +0.0215% | 0.0424 | 0.000274 | -0.1341% | fail |
| D10 | seed1_iter_00441_policy_1 | top-5 edge | uncapped | +0.6159% | 0.00613 | 0.00387 | -0.4750% | fail |
| D10 | seed1_iter_00441_policy_1 | top-5 edge | cap 20 | +0.0075% | 0.0692 | 0.00192 | -0.1059% | fail |
| D10 | seed1_iter_00441_policy_1 | top-5 edge | cap 50 | +0.0272% | 0.024 | 0.000164 | -0.2185% | fail |
| D10 | seed0_iter_00489_policy_0 | seed0 | uncapped | +0.5201% | 0.0391 | 0.0279 | -0.5492% | fail |
| D10 | seed0_iter_00489_policy_0 | seed0 | cap 20 | -0.0000% | 0.501 | 0.00398 | -0.1241% | fail |
| D10 | seed0_iter_00489_policy_0 | seed0 | cap 50 | +0.0167% | 0.0988 | 0.000361 | -0.2992% | fail |
| D9 | seed1_iter_00489_policy_0 | D9 best row (ref) | uncapped | -0.0057% | 0.728 | 0.0161 | -0.0225% | fail |
| D9 | seed1_iter_00489_policy_0 | D9 best row (ref) | cap 20 | -0.0029% | 0.872 | 0.0135 | -0.0193% | fail |

Capped rows passing the gate: 0

## Groups, best row (mean over cells: return / marked / liquidation gap / abs end pos / trades)

| setting | group | return / marked / liq gap / abs end pos / trades |
|---|---|---|
| uncapped | no fundamental | -0.1039% / +0.6728% / -0.7767% / 352.8 / 477.4 |
| uncapped | dial (edge) | +0.6290% / +0.8045% / -0.1755% / 2027.6 / 547.6 |
| uncapped | exo_replay_btc | +0.0368% / +0.0368% / +0.0000% / 65.6 / 54.9 |
| cap 20 | no fundamental | -0.1551% / -0.0742% / -0.0810% / 14.0 / 274.4 |
| cap 20 | dial (edge) | -0.0068% / -0.0078% / +0.0010% / 13.7 / 65.6 |
| cap 20 | exo_replay_btc | +0.0087% / +0.0087% / -0.0000% / 12.8 / 38.3 |
| cap 50 | no fundamental | -0.5629% / -0.3033% / -0.2596% / 40.7 / 300.0 |
| cap 50 | dial (edge) | +0.0083% / +0.0041% / +0.0042% / 41.0 / 84.5 |
| cap 50 | exo_replay_btc | +0.0215% / +0.0215% / +0.0000% / 31.6 / 44.2 |

## Reading

- **No capped row passes the gate.** That is 0 of 13 D10 capped scorings, and D9's best row at cap 20 also fails.
- **The cap removes D10's edge.** At cap 20, edge falls from +0.52-0.77% to between -0.014% and +0.008%; at cap 50, to between +0.006% and +0.031%. D10's edge came from carrying about 2,000 lots in the dial markets (uncapped dial end position 1,649-2,333). At 20-50 lots that position, and the edge with it, is gone. Edge against passive is significant (p < 0.05) only for the seed1 rows at cap 50, and at 0.02-0.03% those are far below the predictor seat (+0.135%).
- **No-harm is still not met.** At cap 20, no-harm is -0.08% to -0.13%; at cap 50, -0.13% to -0.43%, against a 0.01% margin. With the cap, the no-fundamental loss moves from the liquidation gap to the mark:
  - at cap 20, marked -0.07% to -0.10% and gap -0.03% to -0.08%;
  - the modules still trade 270-400 times per no-fundamental episode, against 18-19 for D9's best row.
- **Larger cap, larger loss.** Cap 50 is worse than cap 20 in the no-fundamental markets: the modules hold 20-41 lots there and lose at the mark as well as in the gap.
