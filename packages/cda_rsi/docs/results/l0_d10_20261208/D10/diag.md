# D10 no-harm diagnostic: rows edge > seat, plus the best row

Read-only scoring of D10 checkpoints, cell by cell: uncapped, validation split, evaluator 25f2d3f7, the same scoring as l0/D10/cells. Each row's no-harm score is the mean return over its 16 no-harm cells: 12 no-fundamental (base, batch_clearing, taker_10bps x 4 bots) and 4 exo_replay_btc. Returns are per-episode means; liquidation gap = return - marked.

Copied from Huan's PC (`l0\D10\diag\diag.md`, 2026-12-08), verbatim for tables (a), (c) and (d). The per-opponent and per-regime tables and the per-cell section stay on the PC, and the reading below is shortened.

## (a) No-harm split: exo_replay_btc vs no fundamental

| row | role | edge | no-harm | no-fund mean return | exo_replay mean return | no-fund contribution | exo contribution | share from no-fund |
|---|---|---|---|---|---|---|---|---|
| seed2_iter_00441_policy_0 | edge > seat | +0.7689% | -0.0825% | -0.1226% | +0.0378% | -0.0920% | +0.0094% | 111% |
| seed1_iter_00489_policy_1 | edge > seat | +0.7626% | -0.4791% | -0.6323% | -0.0193% | -0.4742% | -0.0048% | 99% |
| seed2_iter_00392_policy_0 | edge > seat | +0.7340% | -0.2437% | -0.3404% | +0.0462% | -0.2553% | +0.0115% | 105% |
| seed1_iter_00489_policy_0 | edge > seat | +0.6696% | -0.2409% | -0.3451% | +0.0716% | -0.2588% | +0.0179% | 107% |
| seed1_iter_00441_policy_1 | edge > seat | +0.6159% | -0.4750% | -0.6394% | +0.0181% | -0.4795% | +0.0045% | 101% |
| seed1_iter_00441_policy_0 | edge > seat | +0.5873% | -0.2113% | -0.2969% | +0.0456% | -0.2227% | +0.0114% | 105% |
| seed1_iter_00392_policy_0 | edge > seat | +0.5837% | -0.2887% | -0.3888% | +0.0114% | -0.2916% | +0.0029% | 101% |
| seed0_iter_00489_policy_0 | edge > seat | +0.5201% | -0.5492% | -0.7736% | +0.1239% | -0.5802% | +0.0310% | 106% |
| seed0_iter_00441_policy_0 | edge > seat | +0.4770% | -0.4066% | -0.5663% | +0.0725% | -0.4247% | +0.0181% | 104% |
| seed1_iter_00392_policy_1 | edge > seat | +0.4010% | -0.2082% | -0.2939% | +0.0486% | -0.2204% | +0.0122% | 106% |
| seed0_iter_00392_policy_0 | edge > seat | +0.3695% | -0.4967% | -0.6739% | +0.0350% | -0.5054% | +0.0088% | 102% |
| seed2_iter_00489_policy_0 | best row (ref) | +0.6290% | -0.0687% | -0.1039% | +0.0368% | -0.0780% | +0.0092% | 113% |

## (c) No-fundamental loss: at the mark vs liquidation gap; and (d) edge-cell behaviour

| row | role | no-fund return | marked | liq gap | no-fund abs end pos | no-fund trades | edge abs end pos | edge trades | exo abs end pos | exo trades |
|---|---|---|---|---|---|---|---|---|---|---|
| seed2_iter_00441_policy_0 | edge > seat | -0.1226% | +0.5467% | -0.6694% | 313.9 | 463.3 | 2333.0 | 580.2 | 71.3 | 52.8 |
| seed1_iter_00489_policy_1 | edge > seat | -0.6323% | +0.2188% | -0.8511% | 193.6 | 443.0 | 2328.6 | 617.8 | 32.2 | 58.4 |
| seed2_iter_00392_policy_0 | edge > seat | -0.3404% | +0.2551% | -0.5955% | 228.1 | 496.0 | 2224.3 | 584.7 | 87.6 | 51.6 |
| seed1_iter_00489_policy_0 | edge > seat | -0.3451% | -0.0808% | -0.2643% | 185.6 | 370.1 | 1932.8 | 540.5 | 124.6 | 49.7 |
| seed1_iter_00441_policy_1 | edge > seat | -0.6394% | +0.2717% | -0.9111% | 256.3 | 416.6 | 1648.7 | 482.9 | 61.3 | 54.0 |
| seed1_iter_00441_policy_0 | edge > seat | -0.2969% | -0.0211% | -0.2759% | 173.5 | 352.7 | 1514.1 | 450.5 | 67.4 | 48.8 |
| seed1_iter_00392_policy_0 | edge > seat | -0.3888% | -0.0774% | -0.3113% | 145.9 | 384.7 | 1412.8 | 454.0 | 26.5 | 47.4 |
| seed0_iter_00489_policy_0 | edge > seat | -0.7736% | -0.0290% | -0.7446% | 217.7 | 440.3 | 1996.7 | 575.0 | 229.8 | 49.8 |
| seed0_iter_00441_policy_0 | edge > seat | -0.5663% | +0.5336% | -1.0999% | 406.4 | 497.0 | 1699.0 | 516.2 | 144.5 | 49.9 |
| seed1_iter_00392_policy_1 | edge > seat | -0.2939% | +0.4472% | -0.7411% | 482.6 | 396.2 | 1036.3 | 360.6 | 110.7 | 51.0 |
| seed0_iter_00392_policy_0 | edge > seat | -0.6739% | +0.4786% | -1.1525% | 418.5 | 434.2 | 1144.6 | 400.6 | 78.3 | 49.1 |
| seed2_iter_00489_policy_0 | best row (ref) | -0.1039% | +0.6728% | -0.7767% | 352.8 | 477.4 | 2027.6 | 547.6 | 65.6 | 54.9 |

## Reading (shortened)

- **Edge.** 11 of 18 rows beat the predictor seat (+0.135%); the best is +0.77%. Every row fails no-harm, and 96-113% of the loss is again in the no-fundamental cells. exo_replay_btc is slightly positive.
- **Mechanism.** The no-fundamental loss is almost all liquidation gap (-0.26% to -1.15% per row), and returns at the mark are mostly positive.
- **Positions grew instead of shrinking.** No-fundamental end positions are 146-483 lots (D9's high-edge rows: 117-277; D9's best row: 12). Edge-cell end positions are 1036-2333 lots (D9: 295-750).
- **Opponents.** All four bots lose. The gap is largest against meanrev_fast (down to -1.79%) and random.

## Note added in the cloud

A rollout of the training wrappers (`rsi_curriculum`, then `rsi_flatten` at coeff 0.2 / window 128, under random play) shows the charge firing only in the no-fundamental regimes (base, batch_clearing, taker_10bps) and never in the dial regimes. There it was about 75% of each step's absolute reward. The charge works as built: the policy was charged heavily for inventory in those markets and still learned larger positions everywhere.
