# Stage 2 G diagnostic, 20 December 2026

**Keep G as the reference. Test whether an agent will voluntarily supply both
sides when the price compensates for the risk.** Random orders currently
sustain much of the activity. Restoring them would conceal the weakness
in the final test. No training, scoring change or promotion occurred.

## What changed in replay

The [G verdict](stage2_option_g_results.json) is unchanged. Freeze the latest
checkpoint per seed. Two stopped in phase A (5, 6), five in B (0, 2, 3, 4,
7), and one completed C (1). Each plays 64 markets using the final evaluation
key for that seed, with identical value paths, risks, targets and deadlines
across treatments. Only seed 1 has a retail-trained final policy. The
other groups are distinct populations, not successive snapshots of one seed.

The main panel crosses five maker/taker fee pairs in basis points, two signal
mixes and random orders off/on for every seed. Real mix means 40/40/20%
none/low/high, strong means 50/0/50%. On restores the training distribution
of random order probabilities. A matched key keeps exogenous draws fixed.
Endogenous orders and prices can diverge. Rates below average each seed's
median fills per active learning seat per 50 steps. Completion averages seed
means. Floor counts individual markets, not 16-market promotion checks.

| Maker/taker | Mix | Random | B completion | Rate | Floor / 320 | C completion | Rate | Floor / 64 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0/0 | Real | Off | 69.02% | 0.258 | 5 | 76.81% | 0.256 | 1 |
| 0/40 | Real | Off | 69.32% | 0.247 | 4 | 75.05% | 0.232 | 0 |
| 20/0 | Real | Off | 69.21% | 0.250 | 4 | 74.00% | 0.250 | 0 |
| 20/40 | Real | Off | 69.57% | 0.243 | 4 | 74.25% | 0.244 | 0 |
| 40/80 | Real | Off | 67.83% | 0.232 | 3 | 72.33% | 0.214 | 0 |
| Native | Strong | Off | 66.53% | 0.195 | 3 | 68.63% | 0.159 | 0 |
| Native | Real | On | 91.44% | 3.181 | 280 | 93.52% | 1.874 | 50 |

Native is 20/40 for B and 40/80 for C. Every B policy improved when random
orders returned. Stronger information alone did not restore activity. The
two A policies were different. With zero fees and random orders off, they
averaged 70.22% on strong signals versus 92.88% on the real mix. At half
fees on the real mix they reached 92.52% but lost an average 7,706 ticks per
learner. Replays test immediate responses, not the effect of learning under
different conditions. The phase transition also selects which seeds advance.

## Do traders act alike?

Sample all eight traders every 16 steps, before inventory caps and F quote
limits. With native fees and random orders off, B traders proposed just
one side 93.67% of the time. Among pairs proposing one side each, direction
agreed 99.62% within markets versus 49.56% across adjacent markets at the
same step. Only 2.89% of market snapshots had proposals on both sides.
C showed 99.55% agreement and 3.47% coverage.

Changing only a high-quality estimate from 20 ticks below to 20 above
the reference changed B inventory choices 18.85% of the time and the
bid/ask offset pair 43.44%. The directional sign changed only 8.43%.
Changing inventory risk from 10% to 90% of its range changed direction
2.77%. The policy responds to private data while often following a common
direction. Recomputed original choices matched every sampled action.

On one common set of 64 B markets with random orders off, rotate each of
the five checkpoints through every seat equally. The five rotations reuse
the markets and are not independent replications.

| Frozen policies present | Completion | Rate | Same-side agreement | Maker presence |
| --- | ---: | ---: | ---: | ---: |
| 1 | 66.79% | 0.239 | 99.63% | 0% |
| 2 | 66.89% | 0.233 | 99.65% | 0% |
| 5 | 67.14% | 0.261 | 99.64% | 0% |

On the original seed-specific B panels, sampling quote heads independently
instead of using greedy choices reached 73.66% versus 74.66% with common
random draws. Inventory remained greedy. Neither produced makers. These
experiments test inference and cross-play. They cannot rule out gains from
joint training with independent networks.

## Does supplying liquidity pay?

With random trading off, G captured 3.957 ticks per passive lot in B and
paid 1.998 in maker fees. C captured 3.717 and paid 3.986. Both had zero
qualifying makers. Sparse one-sided fills can earn positive spread without
supporting a market. The diagnostic records actual fill notional and fees.
The official census still uses its original reference-price fee threshold.

Select the first one or two seats without a target per market. Replace
only those quote proposals with bids and asks at the stated distance
from the reference, respecting caps. Leave their inventory decisions
unchanged. Unavailable seats are skipped. P&L is total per selected trader
in ticks, net of all fees and marked at terminal hidden value. It includes
market orders and inventory exposure. Slippage is mean target-seat cost
over the episode in tick-lots. All rows use native fees, real signals
and random orders off.

| Suppliers | Offset | B completion | B supplier P&L | C completion | C supplier P&L | C slippage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 5 | 99.22% | −3,574 | 97.66% | −7,952 | 2,170 |
| 1 | 8 | 99.57% | +263 | 99.17% | −4,065 | 3,180 |
| 1 | 12 | 99.59% | +6,296 | 99.08% | +1 | 4,603 |
| 1 | 16 | 99.21% | +11,590 | 98.99% | +4,497 | 6,936 |
| 2 | 5 | 99.83% | −4,960 | 98.94% | −11,628 | 2,416 |
| 2 | 12 | 99.70% | +3,479 | 99.13% | −3,907 | 6,006 |
| 2 | 16 | 99.60% | +8,033 | 98.90% | −630 | 9,500 |

In C, one supplier was available in 63 markets. Its mean baseline P&L
was +362. At 16 ticks, 60 of 63 improved, and passive fills earned
7.01 ticks per lot marked to hidden value at the end of the fifth step
including the fill step, capped at episode end. Other seats averaged
−8,071 ticks. The 121 selected traders in the two-supplier test averaged
+331 before intervention. Competition erased the gain at 16. Even at five
ticks, two suppliers produced a qualifying maker in 65.6% of markets while
losing heavily. Census membership is not evidence of profitable trading.

## Next experiment

**Proposed H.** One optional two-sided quote at ±16 ticks alongside G's
existing actions. This is the first tested width beating the selected
trader's baseline on average in C. Simply remapping every five-tick choice
to 16 left completion at 67.95% in B and 73.97% in C with zero makers.
Test voluntary joint selection from scratch. No forced seats or new reward.
A single frozen retail population and exploratory width sweep cannot establish
an optimum. Track usage, competition, total losses and execution costs. Keep
the original six criteria and seeds. Archive phase exits for paired follow-up.
Do not advance to Stage 3 on the basis of these replays.

## Reproduction

From the package root set RUN to the original G output with seed checkpoints
and OUT to a fresh directory. Use the original GPU environment and defaults.

```sh
for mode in "" --wide --behavior --two; do
  python -m cda_selfplay.g_panel --plan docs/stage2_plan.json --run "$RUN" --out "$OUT" $mode
done
python -m cda_selfplay.g_choices --plan docs/stage2_plan.json --run "$RUN" --out "$OUT"
python -m cda_selfplay.g_cross --plan docs/stage2_plan.json --run "$RUN" --out "$OUT"
```

The six CSV files are panel, wide, behavior, two, choices and cross.
Offset 0 is unchanged. In behavior, −1 samples independent quotes,
−2 uses common draws across seats and −3 remaps 5 to 16. All 30 duplicated
native controls matched completion, rate, floor, maker presence, cost and
learner P&L checks where applicable. Seed 1 reproduced the archived final
completion, rate, cost and learner P&L. All market replays checked position
limits and accounting.
