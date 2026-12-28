# Report: clipping gradients at 0.5 against no clipping

**Verdict: INCONCLUSIVE.** The head-to-head interval includes 0. By the [plan](plan.md), 0.5 stays the default. The largest
harm the interval allows is 0.37 of starting NAV.

## The run

- All 10 runs finished on 2026-12-28, 11:19 to 17:37, from commit `9825376` on Huan's RTX 4060: 38 iterations and 9,961,472
  steps each. No crash, no restart, no order dropped, and the NAV audit was exact throughout.
- Scoring played 1,920 episodes in 277 s. The numbers below were computed again from `score_episodes.npz` by a separate
  script, and agree.
- Nothing departed from the plan. The same session planned, ran and analysed it, so this is not an independent review.

## Results

All numbers are NAV change as a fraction of starting NAV. An interval is the two-sided 95% t interval over five seeds.

| Seed | Head to head: `clip` less `none` | `clip` over random | `none` over random |
|---|---|---|---|
| 0 | -0.145 | 6.69 | 6.61 |
| 1 | +0.644 | 4.09 | 4.62 |
| 2 | +0.057 | 6.33 | 6.33 |
| 3 | -0.066 | 6.44 | 6.23 |
| 4 | -0.218 | 5.93 | 6.24 |
| **Mean** | **+0.055** | **5.90** | **6.01** |
| **95% interval** | **-0.373 to +0.483** | 4.59 to 7.20 | 5.03 to 6.98 |

- **Head to head (decides):** the interval includes 0. Two seeds favour `clip` and three favour `none`.
- **Against random traders:** both arms are clearly above 0, so both learned.

## Exploratory (not in the plan, decides nothing)

Head to head for each trained agent, 128 episodes each, with the standard error over episodes:

| Seed | Agent 0 | Agent 1 |
|---|---|---|
| 0 | -1.294 ± 0.016 | +1.005 ± 0.019 |
| 1 | -0.104 ± 0.017 | +1.392 ± 0.030 |
| 2 | +0.134 ± 0.010 | -0.019 ± 0.020 |
| 3 | -0.476 ± 0.017 | +0.345 ± 0.018 |
| 4 | -0.480 ± 0.030 | +0.045 ± 0.003 |

- **The spread comes from training, not from scoring.** One agent beats its twin by a lot in nearly every episode, and the
  other agent of the same run loses by as much. More scoring episodes would not narrow the interval; more seeds would.
- **A small effect is out of reach.** The standard deviation over seeds is 0.34. An interval of ±0.1 would need about 50 seeds.
- **One weak agent.** Agent 0 of seed 1 gained 1.6 (`clip`) and 2.3 (`none`) against random traders, where the others
  gained 5.0 to 5.9. It ended training with a return near -1.2 in both arms, so clipping is not the likely cause. The two arms
  of a seed start from the same weights.

## Not tested

- Runs longer than 10 million steps, the `realistic` market, 64 markets, or other clip values.
- The default market, which has no order limit.
- How often the clip was active in these runs: the gradient's size is not logged.

## Next step proposed

Keep 0.5 and stop here. There is no sign that clipping helps or harms in a steady direction, and finding a smaller effect
would cost days of GPU time.

## Note added later on 2026-12-28

All scores above count a position still open at the end at the market price, which the agents' own orders move, and not at
what the last step pays for it ([changelog](../../docs/17_changelog.md) 253). Replays show that every agent pair mostly buys
and holds (252). Read "over random" as money at the market price, not as skill. The verdict was not computed again.
