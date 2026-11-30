# Phase 0 results (2026-11-30)

Phase 0's gate (plan §7): *the evaluator scores today's league; we know the seed spread and how
many seeds separate two arms.* Both are met, with one finding that changes how every later
phase is scored.

Measured on a 4-core cloud CPU, gym-CDA 2.3.0 at `1c5f4ea`, evaluator digest `d1557ae7…`.
Raw numbers: [results/phase0/](results/phase0/).

## What was built

| Piece | Where | Doc |
|---|---|---|
| Frozen evaluator: panel of scripted opponents (random, market maker, momentum, mean reversion) in validation and sealed test splits, held-out regimes, league snapshots by hash, invariant checks on every step, liquidation-value scoring, SHA-256 freeze | `cda_rsi/evaluator/` | [evaluator.md](evaluator.md) |
| Cross-play matrix with mean and Nash-averaged ratings, non-transitive triangles | `cda_rsi/evaluator/crossplay.py` | [evaluator.md](evaluator.md) |
| Acceptance statistics: Welch test, Holm, seeds needed, smallest detectable gap | `cda_rsi/evaluator/stats.py` | [evaluator.md](evaluator.md) |
| Seed noise floor: train N seeds with gym-CDA, score them, report | `cda_rsi/noise_floor.py` | below |
| Live order-book recorder for free crypto feeds | `cda_rsi/live/` | [recorder.md](recorder.md) |

## Finding: the league's profit exists only at the mark

gym-CDA's PPO league, at the standard tier, learns to end episodes holding positions of
thousands of contracts (a mean absolute final position of 3,000 to 7,500 against the panel).
Its NAV is marked at the mid, which its own buying moves, in a book far too thin to sell into.

| 16 trained modules, validation split | Mean | sd across seeds |
|---|---|---|
| NAV at the mark (gym-CDA's number) | **+35.7%** per episode | 15.4 points |
| NAV at liquidation value (the evaluator's score) | **−15.7%** per episode | 8.3 points |

The counterparties are the random traders: their shorts are marked down by the same amount.
NAV conservation holds throughout (0 invariant hits in 768 scored episodes), so this is not an
accounting bug: it is a scoring choice, and the marked NAV rewards a position nobody could
close. That is the evaluator-hacking failure the plan's §9 warns about, found by the first
league before any self-improvement loop exists.

So the evaluator scores **liquidation value** (the final position closed against the final
book, the unabsorbed rest at the deepest visible price halved for a long, raised 50% for a
short). The 0.5 haircut is a convention, and the score moves with it; the marked NAV is
reported beside it so the gap is always visible.

The modules split into two groups. Eleven are accumulators (about −20% liquidated, +45% at the
mark). Five trade more quietly and pass more often (about −2% liquidated, +8% at the mark).
Which one a run produces depends on the seed.

Decision for Huan (below): fix this at the source in gym-CDA, so training stops rewarding it.

## Noise floor

8 seeds of `python -m gym_continuousDoubleAuction.train.train --agents 4 --max-step 512
--iters 30` (2 trainable modules, 2 random baselines; 21.5 minutes for all 8, three at a time
on 4 cores). Each module scored on the validation split: 4 opponents x 3 regimes x 4 episodes.

| | Value |
|---|---|
| Run score (mean of the two trainable modules), mean over seeds | −15.7% |
| **sd across seeds** | **8.3 points** |
| Evaluation noise of one checkpoint (sem over its 48 episodes) | 2.5 points |

Training-seed variance is about three times one checkpoint's evaluation noise, so more seeds
buy more than more evaluation episodes.

Seeds per arm to separate two arms (two-sided, alpha 0.05, power 0.8):

| Gap | One comparison | 10 candidates tried (Bonferroni) |
|---|---|---|
| 1 sd (8.3 points) | 16 | 27 |
| 0.5 sd (4.2 points) | 63 | 107 |
| 5 points | 44 | 74 |

| Seeds per arm | Smallest gap detected |
|---|---|
| 3 | 19.0 points |
| 5 | 14.7 points |
| 8 | 11.6 points |
| 10 | 10.4 points |

This matches cda_disco_rl's finding that no arm separated from PPO in 30 iterations: at this
tier, only very large gains are visible with a handful of seeds. The distribution is bimodal
(accumulators and quiet modules), so a normal approximation overstates precision; a later run
with more seeds should check it.

## Cross-play of today's league

Four seeds' `policy_0`, idle and the validation panel, half the seats each
([results/phase0/crossplay.md](results/phase0/crossplay.md)):

- The Nash mix is entirely seed 0's module, an accumulator. In a market where it holds half the
  seats, the other side of its position is held by the other policy, which then cannot sell.
  It beats every other trained module by 57 to 74 points.
- The quiet modules (seeds 1, 3) lose little to anyone and beat the scripted panel slightly.
- One non-transitive triangle (seed 1 > idle > seed 3 > seed 1), from near-zero entries:
  noise, not a cycle worth acting on.

So against the panel the accumulator loses, and head to head it wins. Strength in cross-play
and score against the panel disagree, which is why the plan scores both.

## Recorder

Written and tested against a local WebSocket server (raw bytes kept, reconnects and gaps
recorded, hourly gzip files, crash-safe flushes). This environment cannot reach the exchanges,
so it has **not yet recorded real data**: start it on an always-on machine
([recorder.md](recorder.md)).

## Decisions for Huan

1. **Fix the accumulation exploit in gym-CDA** (recommended before Phase 1): settle or force-
   flatten positions at episode end, or cap position size, so the training reward stops paying
   for it. Today the evaluator only stops it from being *selected*.
2. **Start the recorder** on your machine.
3. **The liquidation haircut** (0.5) is a convention. Keep it, or pick another and re-freeze.

## Next

Phase 1 (information process in gym-CDA) can start; it can run beside the recorder. Before
Phase 2, re-measure the noise floor after the fix in decision 1, since the bimodality comes
from the exploit.
