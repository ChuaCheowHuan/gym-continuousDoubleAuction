# L0 arm D10 under panel version 5, 2026-12-08

D10 is D9 with `rsi_flatten` at coeff 0.2 over the last 128 steps in the markets without a fundamental (`flatten_strong`, PR 83). Trained on Huan's PC: cda_rsi 70a9d9b, GPU learner, 3 seeds of 1,001,472 env steps, 22:08-23:43 PC time (UTC+8). Evaluator `25f2d3f7`.

| File | What |
|---|---|
| [report_d10/README.md](report_d10/README.md) | `l0 report`, control D9 (verbatim) |
| [D10/curve.md](D10/curve.md) | every scored checkpoint's edge and no-harm |
| [D10/best_row_vs_D9_D6noaux.md](D10/best_row_vs_D9_D6noaux.md) | best rows scored cell by cell (verbatim) |
| [D10/cap.md](D10/cap.md) | the top rows rescored with the 20- and 50-lot cap overlay (no training) |
| [D10/diag.md](D10/diag.md) | the no-harm diagnostic for the 11 rows above the predictor seat and the best row |

**Verdict: fail at look 1.** The mean edge is +0.398% (t p 0.065), above the predictor seat in all 3 seeds and +0.38% over D9 (3/3, p 0.065). But 0 of 18 rows pass no-harm (-0.07% to -0.55%).

**What happened.** The stronger charge did not shrink positions; positions grew everywhere. The best row ends dial-market episodes holding about 2,000 lots (D9's best: about 30) and no-information episodes holding 353 lots (D9's best: 12). Returns per cell swing from -1.2% to +2.5%. In the no-information markets the best row earns +0.67% at the mark and gives back 0.78% to liquidation. A cloud rollout confirms the charge fires only in those markets and dominates their reward, so this is not a wiring fault. One policy still serves both kinds of market, and the dial markets' payoff to large positions wins.

**Cap check** ([D10/cap.md](D10/cap.md), 2026-12-09, Huan: "score D10 capped"). With the 20- or
50-lot position cap, no row passes: the edge falls to -0.014% to +0.031%, and no-harm is still
-0.08% to -0.43%. D10's edge came from the size of its positions, not from a signal it could use
at a sane size. The predictor seat earns +0.135% with 5 contracts.
