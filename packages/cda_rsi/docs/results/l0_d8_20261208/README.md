# L0 arm D8 under panel version 5, 2026-12-08

D8 is D6-noaux with the predictor's order-flow features and a 16-step memory kept in the module
(`flow`, `rsi_flow`, PR 73). It was trained on Huan's PC, cda_rsi fc596b3, GPU learner, 3 seeds of
1,001,472 env steps at once, 14:59-17:19 PC time (UTC+8), about 16.5 s an iteration (D7q 8.9 s).
No crash and no state or sequence error. Evaluator `25f2d3f7`.

| File | What |
|---|---|
| [report_d8/README.md](report_d8/README.md) | `l0 report`, control D6-noaux, D6, D7 and D5 for reference (verbatim) |
| [D8/curve.md](D8/curve.md) | every scored checkpoint, by seed and module (verbatim) |
| [D8/best_row_vs_D6noaux.md](D8/best_row_vs_D6noaux.md) | best rows (highest no-harm, then edge) scored cell by cell, against D6-noaux's and D6's; the no-information cells one by one (verbatim) |

**Verdict: fail at look 1.** The mean edge is -0.147% (t p 0.995), all 18 checkpoint rows are
negative, and 0 of 3 seeds pass. No-harm vs passive per seed: -0.52%, -2.37%, -0.68%. Against
D6-noaux the paired difference is -0.167% (D8 wins 0 of 3 seeds, p 0.989). policy_1 is the worse
module in every seed (edge -0.21% to -0.34% at iteration 489).

**No-information cells** (the 12 no-harm cells without a fundamental), best rows, uncapped: D8
trades 101 times an episode (D6-noaux 27, D6 18), ends with 27 lots (17, 10) and has a liquidation
gap of -0.093% (-0.056%, -0.039%). Against momentum_fast it trades 132-236 times and ends with
48-58 lots. It is ahead at the mark (+0.079% against +0.022%) and gives that back when the end
position is liquidated. In exo_replay_btc it ends with 71 lots and loses -0.040% (D6-noaux 22 lots,
-0.007%). The memory of order flow made the policy trade more and hold more, as D7's activity
input did, and showed no edge from the flow signal.
