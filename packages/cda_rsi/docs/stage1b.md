# Stage 1b: a position charge or limit (draft, not built)

**Superseded 2026-12-18.** The owner folded cda_rsi's L0 track into the self-play plan (decision 16), so neither option below will be built. The work continues in [packages/cda_selfplay](../../cda_selfplay/README.md). The draft is kept as written.

Status (as drafted): draft for Huan's choice, 2026-12-15. Nothing here is built or run. Once Huan picks an
option, the chosen arms are built, tested and pre-registered (plan.json with its sha) in one PR,
as stage 1 was, and they run on the PC only on Huan's typed go.

## Why

Stage 1 ([stage1.md](stage1.md#results)) failed on position, not on direction. S1 leans the way
the mid moves next (lean-move 0.22-0.27) but its position does not follow the mispricing
(pos-gap about 0), and the PC report has seed 0 ending evaluation episodes about 1,000 lots
short. Nothing in its reward makes a large open position cost anything until settlement.

For scale, the oracle seat in the same market (cloud, 12 episodes, 3 idle seats) holds 82 lots on
average, at most about 200, and settles +0.44% an episode.

## The two options

| | A: charge plus cap (recommended) | B: limit only |
|---|---|---|
| What changes | a holding charge each step on every lot held, plus a hard cap | a hard cap only |
| Holding charge | 1e-8 of starting NAV per lot per step, on the same ramp as the order charge | none |
| Cap | 200 lots (`rsi_poslimit`, already in the repo) | 200 lots (`rsi_poslimit`) |
| What it teaches | to size: big positions cost more for every step they are held | only to stay under 200; no reason to hold less |
| New code | a holding term in `rsi_fundreward` | none beyond the ramp fix |
| PC time | about 1.5 h (82 min training, 3 seeds in parallel, plus evaluation) | about 1.5 h |

Sizing the charge: at 1e-8 per lot-step the oracle's holding (82 lots for 512 steps) costs about
0.04% an episode, a tenth of its edge, while S1's 1,000 lots cost about 0.5%. So the charge leaves
an informed position worth holding and makes S1's pile-up a clear loss. The cap of 200 is the
oracle's own maximum: a backstop, rarely reached by a policy that sizes well.

## Common to both

- **Ramp fix.** In stage 1 every 100k-step restart set the order-charge ramp back to a quarter.
  The wrapper will start its average from the last 50 episodes in the seed's episode log, so a
  restart carries on where it stopped.
- **Market, seats, steps, seeds, stop rule:** as stage 1 (lag 16, 3 idle opponents, 1M steps,
  seeds 0-2).
- **Control:** stage 1's S1 result as recorded. Running both A and B also gives each as the
  other's control (about 3 h together).
- **Scoring:** at the same 200-lot cap (the evaluator's position overlay), so the policy is scored
  in the market it trained in.
- **Pass rule:** stage 1's, unchanged: lean-move >= 0.2, pos-gap >= 0.2, >= 10 trades, and an
  evaluation edge above 0 with p < 0.05, on 2 of 3 seeds.

## Open check

Huan's read-only log check (stage 1 thread) still tells whether a few large episodes carried
S1's training return. It does not change this choice.
