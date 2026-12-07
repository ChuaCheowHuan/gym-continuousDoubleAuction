# L0 arms D3, D4, D5 and D7 under panel version 5

Evaluator `25f2d3f7` (gym-CDA 2.8.0), validation split only, Huan's Windows PC (RTX 4060, GPU
learner), 2026-12-06/07. Each arm: 3 seeds at 1,001,472 env steps (489 iterations x 2048),
checkpoints 392, 441 and 489 (`policy_0`, `policy_1`) scored with `sanity_gate curve`, then
seed-plan look 1 with `l0 report`. The numbers below are copied from those files, not re-scored.

| Arm | What it adds | Look 1 | Mean edge (t p) | No-harm (seed range, iter 489) | Gate passes |
|---|---|---|---|---|---|
| D3 | D2 + KL anchor to the clone (`rsi_anchor` 0.2), gentle lr/entropy (PR #61) | **fail** | +0.0980% (0.0002) | -0.080% to -0.086% | 0 / 18 |
| D3 + 20-lot overlay | D3's checkpoints scored with the phi cap (max_position 20) | **fail** | +0.031% to +0.036% per row | -0.024% to -0.040% | 0 / 18 |
| D4 | anchor only on edge-market rows (`edge_only`, PR #62) | **fail** | +0.0993% (0.0016) | -0.042% to -0.052% | 0 / 18 |
| D5 | D4 + end-of-episode flatten charge in no-fundamental markets (`rsi_flatten`, PR #63) | **fail** | +0.0909% (0.0004) | -0.037% to -0.098% | 0 / 18 |
| D7 | D6 (pure RL) + market activity from the tape as an input (`rsi_activity`, PR #68) | **fail** | -0.0006% (0.51) | -0.12% to -0.44% | 0 / 18 |

Reference edge scores: passive 0, random -0.039%, predictor +0.135%, oracle +0.347%. D3 to D5
beat D2 on edge in 3 of 3 seeds (+0.067% to +0.075%, p 0.004 to 0.006); every one of their
checkpoints fails on no-harm alone. D7 is compared with D6 (its control): -0.0087% (2/3 wins,
p 0.64).

## Files

- `reports/report_d3`, `report_d4`, `report_d5`: `l0 report` pages over D2 and the new arm(s),
  control D2 (`report_d5` holds D2 to D5 together). `reports/report_d7`: D7, D6 and D6-noaux,
  control D6.
- `<arm>/curve.md`, `seeds.json`, `seedplan.json`: each arm's curve and look 1.
- `D3_cap20/`: D3's 18 checkpoints under the 20-lot overlay (`gate_cap20.md`), and the best
  capped row cell by cell, capped against uncapped (`best_row_cells.md`).
- `D4/best_row_vs_D3.md`, `D5/best_row_vs_D4.md`, `D7/best_row_vs_D6.md`: the best row of each
  arm against the previous one, per no-harm cell group (return, marked, liquidation gap, end
  position, trades) and per cell.
- `drivers/`: the crash-resumable PC drivers (`p10_d3*` D3, `p11_d3_cap20*`, `p12_d4*`,
  `p13_d5*`, `p12_d7*`). They import `rsi_runs/p5_arms_resume.py`, which is not in this repository,
  and follow `p9_dial.py` from the D0-D2 results.

## Notes

- Commits: gym-CDA `3152f0e` (2.8.0) throughout. cda_rsi `1568616` (main after PR #61) for D3 and
  its cap check, `87afb33` (PR #62 head) for D4, main after PR #63 for D5, `0bebfac` (main after
  PR #68) for D7. Evaluator `25f2d3f7` for every score.
- D3: the PC crashed (bugcheck 0x13A) right after D3's training finished, with every checkpoint
  intact; the curve, look 1 and report were run afterwards by `p10_d3a`. D3s (anchor coeff 1.0)
  was not trained: Huan chose to score D3 only.
- D4, D5 and D7 ran without a stop. D7 was trained by the "Build D6 pure-RL arm" thread's PC
  session after D6; D6's own results are recorded by that thread.
- Where the no-harm loss comes from (best rows, no-fundamental cells):

  | Arm | Return | Marked | Liquidation gap | Abs end position | Trades per episode |
  |---|---|---|---|---|---|
  | D3 | -0.096% | +0.082% | -0.178% | 37.9 lots | 39.5 |
  | D4 | -0.037% | +0.002% | -0.039% | 10.4 lots | 12.9 |
  | D5 | -0.041% | +0.000% | -0.041% | 11.0 lots | 11.3 |
  | D7 | -0.090% | +0.048% | -0.137% | 40.7 lots | 132.4 |

  D3 carries the clone's positions into markets with no fundamental and pays liquidation for
  them. D4 cuts that by three quarters. D5's flatten charge does not shrink the last ~10 lots:
  flattening early costs about the same spread as liquidation, and these markets earn about 0 at
  the mark, so every trade there is cost. D7's activity input did not teach it to sit out; it
  trades ten times more than D4 there.
- Sit-out check (cloud, scratch, not an official seat; threshold chosen on the same cells): the
  predictor gated on a public reading of market activity (other traders' aggressing orders per
  step over the last 32 steps below 1.0 to 1.5 means sit out) passes the panel v5 sanity gate:
  edge +0.130% to +0.134%, no-harm -0.005% to +0.014% (ungated -0.198%). It is the reason D7 was
  built; it stays unofficial unless an evaluator change makes it a seat.
- Files left on the PC: `rsi_runs/out/p_20261206/l0/{D3,D4,D5,D7}/` (per-seed `curve.jsonl`,
  `curve.png`, checkpoints) and `report_d3`, `report_d4`, `report_d5`, `report_d7`.
