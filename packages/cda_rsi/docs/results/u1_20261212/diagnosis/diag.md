# Where G2 loses no-harm, and a fix (2026-12-12, exploratory, validation only)

G2's point (C1 model; threshold 2.45, 2 contracts, cap 140, window 8, min_prints 1.08, warmup 7,
persist 2, flatten 4). Official validation episodes; passive/random from v6_baselines_20261212.
Not pre-registered: the variants were chosen after looking at validation, so these numbers
are a lead, not a result. Edge = mean edge-cell return; no-harm = vs passive (margin -0.01%).

## 1. The loss is end-of-episode liquidation

noise_mm_1tick (no fundamental, positions sold at the book): G2 marked -0.006%, liquidation
-0.026%. Base and taker cells: marked positive, liquidation negative. In dial markets it is the
other way round: the held position is paid at the fundamental, worth +0.02..0.06% in the `_u`
cells. Holding to the end is both the edge (dial) and the loss (no-info).

## 2. Blunt fixes trade edge for no-harm

| variant | edge | no-harm | nm1 liq | trades/ep |
|---|---|---|---|---|
| G2 as run (flatten 4) | +0.0466% | -0.0084% | -0.026% | |
| flatten 32 | +0.0309% | -0.0015% | -0.009% | 73 |
| flatten 64 | +0.0229% | -0.0027% | -0.008% | 69 |
| flatten 128 | +0.0108% | -0.0025% | -0.007% | 57 |
| cap 50 | +0.0343% | -0.0083% | -0.026% | 59 |
| cap 20 | +0.0211% | -0.0055% | -0.010% | 44 |

## 3. Signal-aware unwind keeps the edge

Scratch patch (site/unwind_patch.py, evaluator files unchanged): in the last F steps, keep the
position while the predictor still points its way by >= h ticks, otherwise unwind.

| variant | edge | no-harm | nm1 liq | trades/ep |
|---|---|---|---|---|
| h 0, F 32 | +0.0478% | -0.0043% | -0.013% | 67 |
| h 1, F 32 | +0.0466% | -0.0036% | -0.012% | 68 |
| h 2, F 32 | +0.0441% | -0.0034% | -0.011% | 69 |
| h 1, F 64 | +0.0399% | -0.0033% | -0.008% | 66 |
| h 1, F 128 | +0.0214% | -0.0025% | -0.007% | 57 |

h 1, F 32: same edge as G2, no-harm loss more than halved (0.0064% inside the margin instead of
0.0016%). G2's pooled fresh-seed no-harm was -0.0090%; a ~0.005% gain would put it near -0.004%.

## Proposed next step (needs Huan)

Add `hold_ticks` to the gated_predictor seat (default off, so every old seat re-scores
identically; evaluator re-freeze reviewed by merge). Pre-register candidate U1 = G2's point +
flatten 32 + hold 1, and judge it on fresh seed sets only (validation was used to pick it):
replication salts 11-15 at the ledger alpha (v6 k=5 -> 0.01), plus the official validation
gate. Cloud, ~20 min. Sealed v6 test only on Huan's typed OK.
