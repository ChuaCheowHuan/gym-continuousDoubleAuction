# L0 arm D9 under panel version 5, 2026-12-08

D9 is D6-noaux with the panel's validation bots in the opponent seats of the markets without a
fundamental (`bots_no_info`, PR 75). It was trained on Huan's PC, cda_rsi db9ae4a, GPU learner,
3 seeds of 1,001,472 env steps, 17:57-19:21 PC time (UTC+8). Evaluator `25f2d3f7`.

| File | What |
|---|---|
| [report_d9/README.md](report_d9/README.md) | `l0 report`, control D6-noaux (verbatim) |
| [D9/curve.md](D9/curve.md) | every scored checkpoint, by seed and module (verbatim) |
| [D9/diag.md](D9/diag.md) | the no-harm diagnostic: the six high-edge rows, their partners and the best row, cell by cell |
| [D9/best_row_vs_D6noaux_D7q.md](D9/best_row_vs_D6noaux_D7q.md) | best rows (highest no-harm, then edge) scored cell by cell, against D6-noaux's and D7q's (verbatim) |

**Verdict: fail at look 1.** The mean edge is +0.016% (t p 0.33) and 0 of 3 seeds pass. Against
D6-noaux the paired difference is -0.004% (D9 wins 2 of 3 seeds, p 0.55).

**What changed.** In the markets where it now meets the bots, D9's best row trades least and holds
least: 19 trades an episode and 12 lots at the end, against 27 and 17 for D6-noaux and 245 and
120 for D7q. Its liquidation gap is -0.038%, against -0.056% and -0.347%. It loses least of the
three against every opponent except momentum_fast, and only -0.03% against mm_tight, where D7q
lost -0.76%. exo_replay_btc, which no arm trains in, is -0.013%.

**What did not.** Six of 18 checkpoint rows have edge above the predictor seat (+0.135%), up to
+0.335% (seed0 policy_0 at iteration 392, p 0.002 vs passive). Every one of them has no-harm
between -0.19% and -0.35%, and the rows that come close to no harm have no edge. Within a seed,
the two trained modules diverge: one finds edge, the other does not. The no-harm loss of the
high-edge rows is broken down in [D9/diag.md](D9/diag.md).

**Diagnostic** ([D9/diag.md](D9/diag.md), 2026-12-08, Huan: run it). Of each high-edge row's
no-harm loss, 96-110% comes from the no-fundamental cells; exo_replay_btc is about neutral. Five
of the six rows make money there at the mark (+0.03% to +0.28%) and then lose 0.29-0.74% to
liquidation, ending with 117-277 lots, against every bot. The modules that hold large positions
in the dial markets (295-750 lots) hold large positions in the no-information markets too, so
D9's `step_charge` and `flatten` charges, at their current strengths, do not teach the policy to
tell the two kinds of market apart.
