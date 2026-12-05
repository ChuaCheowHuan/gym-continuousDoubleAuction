# Priority 4: how many seeds a result needs

Fixed before any L0 arm is trained, so a lucky first seed cannot end a test
(`cda_rsi/seedplan.py`).

**Why it is needed.** The sanity gate tests one checkpoint over 20 cells: that is evaluation
noise. Across training seeds the exogenous noise floor is sd 1.41 pt over 16 seeds, with heavy
tails (3 of 32 modules near −7.5% while the rest sat between −2.3% and −0.1%;
[phase1.md](phase1.md)). Welch's t-test, which `stats.accept` uses, is hurt by such tails.

## The stopping rule

Each seed gives a score (the mean edge score of its final trainable modules, since panel
version 4; before it, the mean exo score; or its paired difference against another arm on the
same seed) and whether any of its checkpoints passed
`sanity_gate check`. Seeds are run in a fixed order and judged at three looks:

| Look | Seeds | Can it pass? | Pass if | Stop as a fail if |
|---|---|---|---|---|
| 1 | 3 | No | | no seed passed the gate, or mean ≤ 0 |
| 2 | 5 | Yes, α 0.025 | ≥ 3 seeds passed the gate and one-sided t p < 0.025 | as look 1 |
| 3 | 8 | Yes, α 0.025 | ≥ 5 seeds passed the gate and one-sided t p < 0.025 | no pass |

Otherwise add seeds to the next look. The two looks that can pass share α 0.05 (Bonferroni), so
the family-wise error stays at or below 0.05 (a test simulates 2,000 null trials of
heavy-tailed seeds). Every look also reports a one-sided Wilcoxon signed-rank p and a bootstrap
p; they do not decide, but they show when a result rests on one seed.

```bash
python -m cda_rsi.seedplan decide --scores seeds.json   # [{"seed", "score", "gate_passed"}, ...]
python -m cda_rsi.seedplan table --sd 1.41 --gaps 2 1 0.5
```

## Seeds needed at today's spread

Normal approximation, two-sided α 0.05, power 0.8, sd 1.41 pt:

| Gap to detect | Seeds vs passive (one sample) | Seeds per arm, two arms |
|---|---|---|
| 2 pt | 4 | 8 |
| 1 pt | 16 | 32 |
| 0.5 pt | 63 | 125 |

The oracle's +0.04% is far below what any affordable seed count resolves at this spread. The
first real step is re-measuring the spread on the arm that passes (8 seeds of `noise_floor`):
a policy that trades less should spread much less. If its sd is at most 0.5 pt, the 5-seed look
resolves a 1 pt gap against passive.

## The spread is smaller now (2026-12-05)

The 1.41-point sd above was measured on agents that sent orders of hundreds of contracts. The
2026-12-05 arms trade at most 10 contracts, and their final exo scores spread about 0.02 points
across seeds (A1: +0.016%, +0.038%, +0.001%). The table above therefore overstates the seeds a
small-order arm needs; the re-measure on an arm that passes (8 seeds) replaces it.
