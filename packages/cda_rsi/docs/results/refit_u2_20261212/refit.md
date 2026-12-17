# Stronger predictor for U2? (2026-12-12, exploratory, cloud, validation only)

Data: fresh recorder episodes from all 8 v6 validation dial markets (128 each, seeds 7.4M+;
test split untouched). Models (ridge, size-free features only):
- C1: 13 features, fit on dial_settlement + _u (as shipped).
- all_base: same 13 features, fit on all 8 markets.
- all_inter: + 20 products/squares of the flow terms (needs a scratch patch; the evaluator's
  predictor is linear in PublicView features).
Extra lags (count/flow_norm_16 lagged 16/32/48) added ~0.01 R2: dropped.

## Fit quality (held-out recorder episodes)

R2 0.20 (C1 on its pair) -> 0.21 (all_base) -> 0.23 (all_inter); ticks captured on rows with
|pred| >= 2: +10-15% for all_inter.

## Trading at U1's settings (threshold 2.45, 2 ct, cap 140, gate 8/1.08/7, persist 2,
## flatten 32, hold 1)

Official validation (C1's settings were picked here, so C1 is flattered):

| model | edge | p vs passive | no-harm | trades/ep |
|---|---|---|---|---|
| C1 | +0.0466% | 2e-4 | -0.0036% | 68 |
| all_base | +0.0432% | 5e-4 | -0.0046% | 50 |
| all_inter | +0.0323% | 0.007 | -0.0025% | 48 |
| all_inter, thr 3 | +0.0282% | 0.008 | -0.0012% | 36 |

Fair check, scratch seed sets 201-203 (salted validation, never used for any choice):

| model | edge 201 / 202 / 203 | mean edge | mean no-harm |
|---|---|---|---|
| C1 | +0.035 / +0.047 / +0.039% | +0.040% | -0.0047% |
| all_base | +0.030 / +0.036 / +0.037% | +0.034% | -0.0035% |
| all_inter | +0.041 / +0.048 / +0.032% | +0.040% | -0.0032% |

## Reading

A better fit does not turn into more edge: the trades come from the confident tail, which C1
already gets right, and the refits trade less at the same threshold. No refit beats C1, so U2
is not pre-registered (the plan said "only if a refit wins"). U1's edge on fresh seeds, pooling
salts 11-15 and 201-203 (8 sets): about +0.034%, no-harm about -0.004%, every set positive.
