# Stage 2: a market of learners that trades

Build plan, Stage 2. It switches on:

- the core loop (L0.1), training every learning seat with one shared network;
- the per-episode market sampler (signal qualities, traits, random share);
- the fixed curriculum (L1.1, [`config/curriculum.json`](../cda_selfplay/config/curriculum.json)).

Each of 8 population seeds trains from scratch. It is then judged in the last curriculum phase with retail fees and the random share at zero. Code: [`cda_selfplay/stage2.py`](../cda_selfplay/stage2.py) and [`scripts/stage2.py`](../scripts/stage2.py).

## 1. The pre-registered plan (frozen 2026-12-18, before any Stage 2 training)

[`stage2_plan.json`](stage2_plan.json), sha-256 `96056d5caebbbb6b5dd5335940bbd20224e14744bfeca0bf5a3df9347a24d751`. The runner logs the digest of the plan it reads, so a run on any other plan is visible.

**Primary test.** In the last phase, each of six criteria holds on at least 7 of the 8 seeds:

- target completion of at least 0.95;
- need-driven cost falling over the last phase;
- no seat past its cap;
- the trade floor met;
- the median of each of the five stylized facts inside its band;
- the census.

**The curriculum.**

| Phase | Signals | Fees |
| --- | --- | --- |
| a | Strong: half the seats high-quality | None |
| b | The real mix | Half fees |
| c | The real mix | Retail fees |

An early phase advances after the learning target (trade floor met, completion at least 0.9) holds on 3 evaluations in a row, one every 50 iterations. A seed that has not advanced after 1,000 iterations of an early phase stops as stalled. The last phase runs 2,000 iterations.

**Evaluation.** 64 fresh episodes, every learning seat greedy, random share zero.

**Three rules settled in the plan, from what Stage 1b measured:**

1. **A maker must capture more than its own maker fee per contract.** Random quoting meets the Stage 0 maker thresholds (stage1b.md section 7).
2. **Informed takers are counted only in markets with a high-signal seat.** With 8 seats and a 20% chance of high quality, 17% of markets have none.
3. **The step budget is 2,000 last-phase iterations per seed, about 16 million env steps.** That replaces the provisional 2 million steps: the K1 check needed about 16 million to train one seat.

**Reported beside the verdict:**

- the same census on a random-acting population;
- the informed seats' mean P&L per seed (E_inf) and its spread, which Stage 3's power calculation needs.

**If it fails.** Core fixes first (pressure to trade, trait spread, random share). Then up to 2 L3 research candidates, each reported to the owner before it runs.

**Running.** In WSL2 on the RTX 4060, through a launcher that starts the runner again after a crash. Each seed checkpoints at every evaluation, and finished seeds are skipped (P12).

## 2. Result of the pre-registered run (2026-12-18): failed

The run read the frozen plan (its log shows sha-256 `96056d5c…`). It took 65 minutes in one attempt on the RTX 4060, with no crash. Results: [`stage2_results.json`](stage2_results.json).

**Verdict: Stage 2 failed.** Every seed stalled in curriculum phase a. The need-driven seats never reached the 0.9 target completion that advances the curriculum. No seed reached the judged phase, so all six criteria score 0 of 8.

| Seed | Target completion: first / best / last evaluation | Trade floor: worst share of markets met | Need-driven cost: first → last |
| --- | --- | --- | --- |
| 0 | 0.25 / 0.34 / 0.14 | 0.81 | 719 → 2,223 |
| 1 | 0.25 / 0.30 / 0.15 | 0.81 | 1,165 → 2,135 |
| 2 | 0.24 / 0.31 / 0.30 | 0.88 | 1,208 → 2,160 |
| 3 | 0.20 / 0.25 / 0.15 | 0.81 | 801 → 1,830 |
| 4 | 0.21 / 0.31 / 0.17 | 0.94 | 1,010 → 2,386 |
| 5 | 0.31 / 0.31 / 0.21 | 0.81 | 601 → 2,844 |
| 6 | 0.22 / 0.29 / 0.26 | 0.94 | 887 → 2,938 |
| 7 | 0.28 / 0.30 / 0.15 | 0.94 | 664 → 2,170 |

**Diagnosis (inferred from the configured values; to be confirmed by the fix's run).** The two need traits work against each other.

- **The inventory penalty.** It charges `risk × position²` every step. Its coefficient is drawn from [0, 2e-5], mean 1e-5. At the mean, holding a 40-lot target costs about 0.016 reward a step, so about 1.6 to 4.8 over the 100 to 300 steps between reaching the target and the deadline.
- **The target penalty.** Missing a 40-lot target entirely costs one charge of 40 × 0.05 = 2.0, at the deadline step only.

So for most seats holding both traits, staying flat costs less than meeting the target, and the seats learned exactly that: completion stayed low while their trading costs rose. Two things add to it:

- **The target penalty is one sparse charge.** It often comes hundreds of steps ahead, and at a discount of 0.99 per step it is nearly invisible early on.
- **The advance rule also asked for the trade floor in all 16 evaluation markets.** Some evaluations met it in only 13.

**What this does not show.** Nothing about whether makers, informed takers or edge emerge: the judged phase was never reached. The plan's next step applies: core fixes first, each a counted arm reported to the owner before it runs.

## 3. Option B (2026-12-19) failed to advance

The only training change from [PR #450](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/pull/450)
was the inventory reference. Through the deadline, a targeted seat pays
`risk × (position − target)²` each step. Otherwise it pays `risk × position²`.
The deadline still adds 0.05 per lot of absolute error. This rewards early execution.
The frozen plan above, PPO, market settings and seeds 0–7 stayed fixed.
See [results](stage2_option_b_results.json) and the [Stage 2 ledger](stage2_arms.json).
Version 1 in this local ledger denotes the original Stage 2 evaluation protocol.

**All eight stalled in phase a.** No evaluation reached 90% completion, even when all
16 markets met the trade floor. Advancement needs both for three consecutive evaluations.
The runner scores all six criteria 0/8 because phase c was never evaluated.

Each row compares the same seed at iteration 1,000. Best is the maximum across 20
evaluations. Floor counts evaluations with all 16 markets above or at the floor.
Cost is mean cumulative taker slippage for target seats in tick-lots per episode,
so it can increase with volume. Phase a has no fees.

| Seed | Original % | B % | B best % | Original cost | B cost | Original floor | B floor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 14.3 | 46.3 | 50.8 | 2223 | 2056 | 16 | 14 |
| 1 | 14.9 | 46.3 | 52.5 | 2135 | 2701 | 16 | 19 |
| 2 | 29.7 | 52.6 | 55.1 | 2160 | 2628 | 17 | 17 |
| 3 | 15.0 | 48.0 | 51.4 | 1830 | 2531 | 16 | 19 |
| 4 | 16.6 | 45.9 | 54.3 | 2386 | 2556 | 16 | 18 |
| 5 | 20.5 | 53.0 | 53.0 | 2844 | 2484 | 16 | 19 |
| 6 | 26.1 | 55.9 | 55.9 | 2938 | 3195 | 17 | 17 |
| 7 | 15.4 | 47.1 | 50.4 | 2170 | 1392 | 17 | 16 |

Mean final completion rose from 19.1% to 49.4% (+30.3 percentage points).
Mean final cost rose from 2,336 to 2,443 (+4.6%), rising on five seeds.
Across all 160 evaluations per arm, the floor held in 131 originally and 139 with B.
These descriptive comparisons use both runs' progress.jsonl logs. The original
summary matched the archived result byte for byte.

The RTX 4060 run took 103 minutes 29 seconds including one exit 139. The launcher
resumed seed 2 at iteration 550 with saved parameters and optimizer state but a fresh
market. All 160 evaluation points are present exactly once. Excluding seed 2, mean
final completion rose from 17.5% to 48.9% and no seed advanced.

### Next decision

Stay in Stage 2. The change helped every seed, but the result does not isolate
reward strength from execution constraints. First compare intended orders, fills
and signed inventory gaps by time remaining, risk coefficient and target size.
Check slippage per filled lot alongside total cost. If seats rarely try to close
gaps, test stronger trading pressure as a separate counted arm. If they try and
cannot fill, examine counterparties and available depth before changing incentives.
Keep the judge fixed. Report each proposed arm to the owner before running it.

The RSI build plan and design call for core fixes first, then up to two approved
L3 research candidates if needed. After a Stage 2 pass, run the one-time recorded
market realism report, freeze populations and use the measured earnings spread
to set the Stage 3 power calculation and gate before training a candidate.

## 4. Why option B stalls (2026-12-19)

**The learned order choices are the main bottleneck near the deadline.** Liquidity
also matters once agents consistently ask for the right trades. This diagnostic
cannot separate weak incentives from difficulty learning how to act on them.

We replayed iteration 1,000 of each frozen option B policy on its original 16
phase a markets (128 episodes, 507 target seats). Every control reproduced its
saved completion and cost. The [seed results](stage2_diagnostic.csv) use the same
evaluation keys and greedy policies. Each mean weights seeds equally. Replays
change later market states, so these are paired interventions with feedback.

| Replay | Mean completion | Seeds at or above 90% |
| --- | ---: | ---: |
| base, learned actions | 49.4% | 0 |
| liquid, guarantee market fills | 48.2% | 0 |
| direct, select the assigned target on the existing book | 87.2% | 0 |
| both, direct and guarantee fills | 95.8% | 8 |
| guard, suppress the adverse deadline quote alone | 51.7% | 0 |
| protected, direct and guard on the existing book | 90.5% | 7 |

The diagnostic window was the final 20 steps through each seat's deadline.
Direct changes only the desired inventory action, preserving the 20-lot order
cap. Liquid supplies the unfilled remainder of any targeted seat's market order
at the reference price off tape, including orders going the wrong way. This
synthetic counterparty is for diagnosis only. The two follow-up guard probes
omit the ask for a positive target or bid for a negative target on the deadline
step alone. All overrides are confined to replay.

Of 405 seats still short when their deadline turn began, 147 requested a market
trade toward the target, 179 requested the opposite and 79 requested none.
The counts use actual inventory at the turn, after earlier trades in that step.
They describe market orders, not intent to trade passively. Across the window,
only 5,187 of 35,905 requested lots toward the target filled on the book in the
control. Repeated requests can cover the same gap. With direct orders, mean
completion just after the deadline market order was 90.6%. Subsequent quote
fills brought it down to 87.2%. Completion caps overshoots at 100%. Only 351 of
507 protected seats finished exactly on target.

**Proposed next arm.** Retain B and the 0.05 deadline charge. Test a single
additional reward for reducing absolute target error during the last 20 steps,
with an equal debit for increasing it. Use end-of-step positions so passive
fills count. Pre-register the coefficient, keep the book and judge fixed, and
monitor costs and overshoots. No overrides in training or scoring. This replay
does not establish a Stage 2 pass, which requires repeated advancement checks
and the phase c judge. No new policy was trained or selected.

From the package directory, with RUN pointing to the option B checkpoint root
and OUT to a fresh diagnostic directory, reproduce with

```sh
python -m cda_selfplay.diagnostic --plan docs/stage2_plan.json --run "$RUN" --out "$OUT" --window 20
python scripts/diagnostic_summary.py "$OUT"
```

## 5. Option C, registered before training on 2026-12-19

One counted arm from scratch on seeds 0–7. Keep B and the separate 0.05 charge per
lot of absolute deadline error. For each targeted seat in the final 20 steps through
the deadline, add 0.05 times the decrease in absolute target error from the start
to the end of the step. An increase costs the same per lot. The scale matches the
deadline charge. No forced trades, extra liquidity or quote restrictions.
Use the same frozen plan, PPO, curriculum and six criteria as section 1, each
requiring seven of eight seeds. Compare phase a completion, slippage and trade
floor with both earlier runs. The plan digest covers the plan, not the reward code.

### Result on 2026-12-19

**Failed.** All eight seeds exhausted 1,000 iterations in phase a. No evaluation
reached 90% completion. The six criteria each score 0/8 because no seed reached
the phase c judge. See the [verdict](stage2_option_c_results.json),
[per-seed comparison](stage2_comparison.csv) and [ledger](stage2_arms.json).

| Phase a measure | PR #450 | Option B | Option C |
| --- | ---: | ---: | ---: |
| Mean completion at iteration 1,000 | 19.1% | 49.4% | 49.3% |
| Mean completion over all evaluations | 19.1% | 40.4% | 42.4% |
| Highest single completion | 33.7% | 55.9% | 55.4% |
| Mean taker slippage at iteration 1,000 (tick-lots) | 2,336 | 2,443 | 2,506 |
| Evaluations meeting the floor in all 16 markets | 131/160 | 139/160 | 140/160 |
| Seeds advancing | 0/8 | 0/8 | 0/8 |

Each row in the CSV summarizes one seed's 20 evaluations, every 50 iterations.
The histories match the progress logs for all 480 observations. Final means give
each seed equal weight. Slippage is cumulative per target seat per episode, so
more volume can raise it. Phase a carries no fees.

C beat the original on final completion on all eight seeds (+30.2 percentage
points). Against B it gained on four and lost on four, averaging −0.11 percentage
points with 2.6% higher mean final slippage. Excluding B's resumed seed 2 leaves
the difference at −0.17 points. Averaged across the training evaluations, C gained
on every seed (+2.05 points overall). That gain did not persist at the endpoint.

Use B as the reference for the next experiment. The undiscounted progress payments
sum to 0.05 times the opening gap minus 0.05 times the closing gap. For a fixed
opening gap they give the same total for early and late progress. PPO discounts
the payments, so this identity alone cannot explain the result. Before changing
reward strength again, check whether the desired-position action responds to a
change in the displayed target or time remaining with the market held fixed.

Run commit `870b91c` took 67 minutes 17 seconds on the RTX 4060 in one attempt
with JAX memory preallocation disabled. For B, use `b1886dc` or set
`progress_coefficient` to zero. The original baseline is `a764c77`.
To reproduce C from the package directory, set OUT to a fresh output path and run

```sh
XLA_PYTHON_CLIENT_PREALLOCATE=false python scripts/stage2.py --plan docs/stage2_plan.json --out "$OUT"
```

## 6. Matched policy responses (2026-12-19)

**B responds to the target, weakly to risk and barely to the countdown. C shows
the same pattern.** Keep B as the reference. These are frozen policy queries,
with no intervention in training, scoring or the order book.

For each seed we replayed both iteration 1,000 policies in their original 16
phase a markets. All 16 seed-policy pairs reproduced final completion and
slippage. We took the observation just before the deadline step for 342 of 507
target seats per run. These seats could still have 128 steps remaining without
exceeding the episode. We queried both policies on both sets of observations,
giving 684 paired comparisons per policy. The two histories share initial draws.
They are not independent replicates.

We changed one private input at a time. Position, cash, signals, book, tape and
episode clock stayed fixed. Each percentage below averages the two histories
and eight seeds equally. The order is the greedy desired position minus observed
inventory, clipped to ±20 lots. Changes include size and direction. Trades before
the seat acts can still change the actual order, and orders may go unfilled.

| Input change | B order changed | C order changed | B probability mass shifted | C probability mass shifted |
| --- | ---: | ---: | ---: | ---: |
| Target −40 to +40 | 63.27% | 61.68% | 61.26% | 60.33% |
| Target −10 to +10 | 20.91% | 19.84% | 19.82% | 19.04% |
| Target +10 to +40 | 30.26% | 30.68% | 29.35% | 29.50% |
| Target −10 to −40 | 31.28% | 31.62% | 29.44% | 30.03% |
| Steps 128 to 1 | 1.82% | 1.86% | 1.94% | 1.82% |
| Steps 20 to 1 | 0.13% | 0.00% | 0.29% | 0.27% |
| Risk 10% to 90% of maximum | 9.20% | 9.23% | 10.03% | 9.66% |

Probability mass shifted is total variation distance between desired-position
distributions. See [mean responses](stage2_response.csv). For target changes,
signed measures count desired positions with the assigned sign. For time and
risk changes, toward measures use only seats short in the target direction.
Adverse quote probability is the chance of selecting a nonzero ask for a buy
target or bid for a sell target. Expected error uses desired positions before fills.

- Reversing the 40-lot target moved the mean desired position by only 12.93 lots
  for B and 13.23 for C. A changed order need not be a correct order.
- From 20 steps to one, B changed one intended order out of 684 and C changed
  none. On both histories separately the rate stayed below 0.3%. For short
  seats, the probability of requesting progress moved from 36.66% to 36.57%
  for B and 37.85% to 37.77% for C. Neither policy became more urgent.
- Raising risk from 0.000002 to 0.000018 lowered expected absolute position
  error by 0.81 lots for B and 0.58 for C, but the probability of requesting
  progress among short seats fell by about three percentage points for each.

**Proposed next experiment.** Start from B with C's coefficient zero. Add a
single private input for a targeted seat with a live deadline. Multiply the
signed target gap clipped to one market order and divided by the order limit
by a linear urgency weight rising from 1/20 at 20 steps to 1 at the deadline.
Use zero outside that window. The current clock changes by only 19/512 over
those steps. The probe establishes low sensitivity, but cannot establish that
clock scaling caused it. This feature tests that hypothesis without forcing
orders. Register one arm, hold the reward, liquidity and judge fixed, and
repeat both the matched probe and the full gate. Check slippage and overshoot
alongside completion. No such arm has run.

To regenerate per-seed rows from the package directory, point RUNS at the
parent of stage2-option-b and stage2-option-c. The mean CSV averages each
numeric response by policy and pair, excluding counts and identifiers.

```sh
python -m cda_selfplay.response --plan docs/stage2_plan.json --runs "$RUNS" --out response.csv
```

## 7. Option D, registered before training on 2026-12-19

One counted arm on seeds 0–7 from scratch with section 1's frozen plan, PPO,
curriculum and six pass criteria. Relative to B, add one private observation.
For a seat with 1 to 20 steps remaining, multiply its signed gap divided by
the market order limit and clipped to [−1, 1] by (21 − steps remaining) / 20.
Otherwise the feature is zero. Keep target-relative inventory risk through
the deadline and the 0.05 per-lot deadline charge. C's progress coefficient
is zero. There are no order overrides. Compare with PR #450, B and C.
The extra input changes the first layer's shape, so equal seeds do not imply
identical initial weights. For B/C checkpoints use urgency_window zero.

### Result on 2026-12-19

**D failed Stage 2.** All eight seeds stalled after 1,000 iterations of phase a.
The runner scores all six criteria 0/8 when no seed reaches phase c. That leaves
actual retail-fee performance unmeasured. Commit `af11bb9` trained locally on
the RTX 4060 in 65 minutes 39 seconds in one attempt. All four runs logged
the section 1 plan digest. The [results](stage2_option_d_results.json),
[ledger](stage2_arms.json) and [per-seed comparison](stage2_comparison.csv)
record the outcome. All 640 evaluation records matched the seed histories.

| Phase a measure | PR #450 | B | C | D |
| --- | ---: | ---: | ---: | ---: |
| Mean completion at iteration 1,000 | 19.1% | 49.4% | 49.3% | 72.7% |
| Mean completion across evaluations | 19.1% | 40.4% | 42.4% | 65.6% |
| Highest single evaluation | 33.7% | 55.9% | 55.4% | 84.7% |
| Mean final slippage (tick-lots) | 2,336 | 2,443 | 2,506 | 2,553 |
| Evaluations meeting the floor in all 16 markets | 131/160 | 139/160 | 140/160 | 137/160 |
| Seeds advancing | 0/8 | 0/8 | 0/8 | 0/8 |

D improved final completion on every matched seed against all three baselines.
Relative to B, mean completion rose 23.3 percentage points and cumulative final
slippage rose 4.5%. These totals do not measure cost per lot.

### Did the signal change decisions?

Yes. We reran section 6 with `--include-d`, querying D on the same B/C histories
and recalculating its derived feature when the displayed gap or countdown changed.
The previous B/C means reproduced within 0.00001. See [responses](stage2_response.csv).

| Matched change | B order changed | C order changed | D order changed |
| --- | ---: | ---: | ---: |
| Target −40 to +40 | 63.27% | 61.68% | 89.04% |
| Steps 20 to 1 | 0.13% | 0.00% | 52.75% |
| Risk 10% to 90% of maximum | 9.20% | 9.23% | 10.35% |

Among short seats the probability D assigned to a market order toward the target
rose from 37.7% to 70.7% as time fell from 20 steps to one. These are intended
orders on matched observations. They do not tell us what filled in D's markets.

### Advancement and next step

The 90% curriculum rule first appears in [Stage 0's L1.1 schedule](loops.md)
at `7db7edc` (PR #442), before the Stage 2 plan. No calibration for that exact
number was found. Each targeted seat contributes its signed deadline position
divided by its signed target, clipped to [0, 1]. This gives equal weight to
small and large targets and prevents overshoots from covering another seat's
shortfall. The gate checks sustained execution as well as market activity.
Only two of D's 160 evaluations reached 80%, neither reached 85%. Even an 80%
cutoff would not yield three consecutive successes in these histories.

Keep D as the diagnostic reference. Before another training arm, replay D's
own trajectories to measure when orders begin, how much fills, and how often
later quotes undo progress. Test earlier urgency only if late execution is
the bottleneck. Stage 3 stays on hold. The plan allows core fixes first, then
up to two approved L3 research candidates, each counted separately.

## 8. Option D execution replay (2026-12-19)

**Keep D as the reference. Starting earlier helped modestly. The largest gain
from a single intervention came from consistently choosing the assigned target.**
The frozen D policies replayed their original 128 markets with 507 target seats.
No training or gate change took place. Each row averages the eight seeds equally.
See [the seed results](stage2_d_execution.csv).

| Replay | Mean completion | Seeds at or above 90% |
| --- | ---: | ---: |
| D as trained | 72.7% | 0 |
| Start urgency 40 steps before the deadline instead of 20 | 75.5% | 0 |
| Guarantee market fills | 74.5% | 0 |
| Suppress the adverse quote on the deadline step | 74.3% | 0 |
| Direct inventory actions to the target on the existing book | 88.4% | 2 |
| Direct actions and suppress the adverse deadline quote | 91.0% | 5 |
| Direct actions and guarantee fills | 97.0% | 8 |

The interventions follow section 4. Only the earlier replay changes the input
ramp. It keeps the real deadlines fixed and uses the original weights. The other
interventions use the original 20-step window. Orders change subsequent market
states, so these effects cannot be added. None of these replays is a gate pass.

**Timing.** With 20, 10 and 5 steps left, mean completion immediately before
the seat's turn was 43.5%, 58.4% and 67.9% for D versus 63.4%, 72.4% and
73.1% for the earlier ramp. The 19.8-point lead with 20 steps left shrank
to 2.8 points at the deadline. Five seeds improved, three declined. Mean
episode slippage rose from 2,553 to 2,632 tick-lots. This does not establish
what retraining would do, but gives little evidence that timing is the primary
constraint. No longer-window training arm was launched.

**Orders and fills.** On the deadline turn, 351 seats were short. Of those,
212 requested a trade toward the target, 117 away and 22 none. Of the 212,
130 got no market fill, 34 got partial fills and 48 filled in full. This is a
real constraint. Guaranteeing every requested market fill also executes trades
in the wrong direction, so its modest net effect does not rule out thin depth.
Directing orders improved all eight seeds. On top of that change, guaranteed
fills added 8.5 points. The policy and available counterparties interact.

**Quotes.** After the deadline market order, further trades reduced completion
for 35 seats and increased it for 51. Across seeds, the mean fell from 72.8%
to 72.7%. Suppressing just the adverse quote added 1.6 points in a separate
replay. Neither result points to quotes as the main cause.

**Control checks.** An initial instrumented seed 5 control returned 71.7%
versus the saved 72.7%. The original evaluator reproduced the saved result.
The completed run therefore also measured the control and earlier ramp with
the original evaluator separately. All eight controls matched saved completion,
slippage and floor, and all 16 traced completion and slippage values matched
the separate evaluations. Excluding seed 5 leaves 72.7% versus 75.2%.
The earlier discrepancy's cause remains unconfirmed.

**Decision timing.** The [decision traces](stage2_d_decisions.csv) reproduced
all control positions, requests and fills. Of the 117 wrong-way requests, 112
had unchanged inventory between observation and turn. Already at observation,
115 choices pointed away from the target, two requested no change and none
pointed toward it. Stale inventory explains very little of this pattern.

**Next decision.** Keep D as the reference and the judge fixed. Investigate
how the desired-position action is learned. One candidate for a separate arm
is a target-relative position choice near the deadline, where the neutral action
means aiming at the assigned target. Preserve access to the full action grid
and test execution costs and overshoot. No such policy was trained. Stage 3
remains on hold.

To reproduce, set RUN to D's checkpoint root and OUT to a fresh trace directory.
The CSV uses the original evaluator for the two official columns. The other
columns come from the traces. Synthetic fills have no comparable slippage.

```sh
python -m cda_selfplay.diagnostic --plan docs/stage2_plan.json --run "$RUN" --out "$OUT" --window 20 --urgency-window 20 --earlier 40
python scripts/diagnostic_summary.py "$OUT"
python -m cda_selfplay.diagnostic --plan docs/stage2_plan.json --run "$RUN" --out "$OUT-decisions" --window 20 --urgency-window 20 --decisions
python scripts/diagnostic_summary.py "$OUT-decisions"
```

## 9. Option E, registered before training on 2026-12-19

One counted arm from scratch on seeds 0–7. Keep D's observations and B's
reward, including the separate 0.05 deadline charge and no C progress payment.
Keep section 1's PPO settings, schedule and six criteria, each requiring seven
of eight seeds. Compare completion, slippage, trade floor and advancement with
D, C, B and PR #450.

During the final 20 steps through the deadline, score desired inventory as
an offset from the assigned target. Otherwise use zero as the reference.
The policy has 21 inventory scores for offsets of −10 through +10 grid bins.
For each decision only the 11 offsets leading to legal positions enter the
categorical distribution. A +30 target permits offsets of −80 through +20 lots.
The center score aims at +30. No action is forced. Both quote heads, the
market order cap and the exchange's absolute position grid are unchanged.
The larger output layer changes initialization even with matching seeds.
PPO stores the decision-time reference for its updates. Set relative_window
to zero to restore the previous policy shape for older checkpoints.

### Result on 2026-12-19

**Failed.** E was the first run to meet the phase a learning target at individual
evaluations. No seed sustained it for three consecutive evaluations. All eight
stalled at 1,000 iterations. The runner scores each final criterion 0/8 because
the retail-fee phase was never reached. No conclusions about phase c follow.

| Phase a measure | PR #450 | B | C | D | E |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mean completion at iteration 1,000 | 19.1% | 49.4% | 49.3% | 72.7% | 81.2% |
| Mean completion over training evaluations | 19.1% | 40.4% | 42.4% | 65.6% | 75.6% |
| Best single evaluation | 33.7% | 55.9% | 55.4% | 84.7% | 91.0% |
| Mean final slippage (tick-lots) | 2,336 | 2,443 | 2,506 | 2,553 | 2,899 |
| Trade floor met in all 16 markets (out of 160) | 131 | 139 | 140 | 137 | 139 |
| Both advancement conditions met (out of 160) | 0 | 0 | 0 | 0 | 3 |
| Seeds advancing | 0 | 0 | 0 | 0 | 0 |

Seed 1 scored 90.48% at iteration 550, seed 4 scored 91.02% at 950 and
seed 5 scored 90.54% at 700. All three met the floor. Completion alone
prevented a streak even if the floor had been ignored. The thresholds stayed
fixed throughout.

E improved final completion over D on all eight seeds, by 8.5 percentage
points on average. Mean final slippage rose 13.6%, with increases on seven
seeds. This measures cumulative cost per target seat in fee-free episodes.
It cannot distinguish higher volume from higher cost per filled lot. Before
changing the policy again, compare these two quantities and inspect missed
fills and overshoots on E's own histories. For E checkpoint replays pass
`--urgency-window 20 --relative-window 20` to the diagnostic in section 8.

Training commit `0ab8dbd` ran locally on the RTX 4060 in 67 minutes 57 seconds
without a restart. The [five-run comparison](stage2_comparison.csv) was checked
against all 800 evaluation rows and saved histories. Each run logged the same
section 1 plan digest. See [E's result](stage2_option_e_results.json) and
the [arms ledger](stage2_arms.json).

## 10. Frozen E execution and score variability (2026-12-19)

**Keep E as the reference.** Order choices and liquidity interact. Giving
every requested market order a fill moved completion only 0.15 percentage
points. Directing inventory choices to the target on the existing book added
6.30 points. Combining those changes added 15.12 points. These are diagnostic
overrides on 128 original phase a markets, with no training or gate changes.
All eight E controls reproduced final completion, floor and slippage.

| Replay | Mean completion | Seeds ≥90% | Exact / 507 | Overshot / 507 | Mean absolute error (lots) |
| --- | ---: | ---: | ---: | ---: | ---: |
| E | 81.2% | 0 | 88 | 207 | 8.92 |
| Guarantee market fills | 81.4% | 1 | 79 | 268 | 11.78 |
| Suppress adverse quote at deadline | 83.5% | 0 | 103 | 230 | 8.84 |
| Suppress it throughout final 20 steps | 86.6% | 2 | 122 | 256 | 8.85 |
| Direct to target | 87.5% | 1 | 276 | 42 | 3.88 |
| Direct and suppress adverse deadline quote | 90.8% | 5 | 329 | 47 | 3.15 |
| Direct and guarantee fills | 96.3% | 8 | 405 | 24 | 0.91 |

See the [paired replays](stage2_e_execution.csv) and [20-step quote test](stage2_e_window.csv).
Means give equal weight to seeds. Counts pool seats. Overrides follow section 4.
The adverse quote is an ask for a positive target or a bid for a negative one.
Suppressing it can worsen overshoot. These interventions change later market
states and cannot be treated as independent contributions or Stage 2 passes.

**Orders and passive fills.** Of 227 seats short at the deadline turn, 181
requested progress, 42 requested the opposite and four requested no change.
Of the 181, 110 received no immediate market fill, 35 partial and 36 full.
After the seat finished submitting orders, passive fills lowered completion
for 47 seats and raised it for five. The mean fell from 82.77% to 81.20%.
Over the last 20 steps, 104 seats reached full completion at a step end but
finished short. This includes reversals by any mechanism. Overshoots receive
full completion yet still incur the absolute-error charge. E overshot by
1,695 lots in total. Full-window quote suppression increased that to 2,412.

**Cost.** The [D comparison](stage2_d_cost.csv) uses seeds 0–4, 6 and 7.
Their original D positions, requests and fills matched exactly. D seed 5's
instrumented replay twice produced 71.72% versus the saved 72.74%, a discrepancy
also seen in section 8. The cause is unresolved. Exclude it from both arms.
Across the seven pairs, mean taker volume per target seat rose from 633.2
to 739.6 lots (+16.8%) while mean slippage rose from 2,459 to 2,852 tick-lots
(+16.0%). Dividing mean cost by mean volume gives 3.88 versus 3.86 ticks per lot.
Including the divergent replay gives 3.90 versus 3.85. Volume explains the
increase. The counter includes crossing limits and all episode steps, matching
the cost numerator. Synthetic fills are excluded from cost comparisons.

**Why peaks fade.** Only final weights survive. For each seed we held those
weights fixed across the 20 original batches of 16 evaluation markets. The
[frozen scores](stage2_e_panels.csv) averaged 81.3%. Within-seed standard
deviations ranged from 3.9 to 5.6 percentage points. Five batches cleared
both conditions. Each next batch fell below 90%, even without a policy update.
Market variation can produce this pattern. It does not explain every historical
peak. On the three original passing batches, the frozen scores were 82.1%,
84.7% and 91.9% for seeds 1, 4 and 5 respectively. Only the last still passed
the completion threshold. These are reused markets, not independent validation.

**Next decision.** Test a quote rule that limits order size to the remaining
gap and avoids moving away from the target once reached. First run it as a
frozen replay and check available depth, exact hits, overshoot, slippage per
lot and the trade floor. Broad quote suppression alone mainly raised the
capped score. Any training arm needs its own registration. Stage 3 stays on hold.

To reproduce, set RUNS to the directory containing the Stage 2 runs and OUT
to a fresh directory. Use Python from the self-play package root.

```sh
plan=docs/stage2_plan.json
e="$RUNS/stage2-option-e/out"
python -m cda_selfplay.diagnostic --plan "$plan" --run "$e" --out "$OUT/base" --window 20 --urgency-window 20 --relative-window 20
python -m cda_selfplay.diagnostic --plan "$plan" --run "$e" --out "$OUT/guard" --window 20 --urgency-window 20 --relative-window 20 --guard-window
python -m cda_selfplay.diagnostic --plan "$plan" --run "$RUNS/stage2-option-d/out" --out "$OUT/d" --window 20 --urgency-window 20 --decisions --seeds 0 1 2 3 4 6 7
for mode in base guard d; do python scripts/diagnostic_summary.py "$OUT/$mode" > "$OUT/$mode.csv"; done
python -m cda_selfplay.frozen_panels --plan "$plan" --run "$e" --out "$OUT/panels.csv"
```

## 11. Option F replay with frozen E policies (2026-12-19)

**Test F in training next.** F improved completion on 147 of 160 matched
batches and raised the mean for every seed. No seed met the two early-phase
conditions three times in a row. This replay did not train a policy, change
the judge or advance Stage 2.

During the final 20 steps through its deadline, a targeted seat can bid only
when below its target and ask only when above it. Each new quote is limited to
the smaller of the proposed quantity and the remaining gap at submission.
At the target it posts neither side. This rule uses actual inventory after
market fills. It never creates a quote or modifies the policy's market orders.
Earlier resting quotes can still fill before the seat cancels them on its turn.

### All 160 original batches

Each final E policy replayed its 20 original batches of 16 phase a markets.
The [paired rows](stage2_f_panels.csv) use frozen E as the control in both
arms. The original column records historical training scores for context.
All frozen controls matched section 10. These markets were reused.

| Measure | E | E with F |
| --- | ---: | ---: |
| Mean completion | 81.31% | 85.87% |
| Exact inventory matches out of 10,246 targets | 1,731 | 3,769 |
| Overshoots | 4,195 | 3,897 |
| Mean absolute error (lots) | 8.47 | 7.06 |
| Mean cumulative slippage per target seat (tick-lots) | 2,717 | 2,677 |
| Mean slippage per taker lot (ticks) | 3.816 | 3.824 |
| Markets meeting the floor out of 2,560 | 2,542 | 2,543 |
| Batches meeting both advancement conditions | 5 | 30 |
| Longest streak within one seed | 1 | 2 |

Means weight batches equally. Counts pool seats or markets. F reached 90%
in 31 batches, one of which missed the floor. Seeds 2 and 4 each sustained
two consecutive successes. The mean of the within-batch median fill rates
fell from 19.80 to 19.32 per active learner per 50 steps.

### Final-batch execution and liquidity

Across the eight final batches, each control reproduced the archived E order
trace. The [execution results](stage2_f_execution.csv) show completion rising
from 81.2% to 88.1%, exact matches from 88 to 193 of 507, and overshoots
falling from 207 to 204. Seats reaching full completion during the window
then finishing short fell from 104 to 27. Both arms met the floor in 125 of
128 markets. Mean cumulative slippage rose from 2,899 to 2,919 tick-lots here.

On the 9,351 market steps with at least one live window, end-of-step resting
depth fell from 38.09 to 35.54 lots (−6.7%). Both sides had resting orders
on 32.66% versus 32.40% of these steps. Learners without targets filled
40,289 of 352,329 requested market lots (11.4%) versus 41,158 of 346,480
(11.9%). Less depth did not reduce their aggregate fill share in this sample.
Monitor depth, quote participation and the maker census during any training run.

A separate diagnostic (directgap) also forced the desired inventory to the
target during the window. It reached 93.4% mean completion and 436 exact
matches. This override is excluded from F and the 160-batch comparison.

To reproduce from the package root, set E to the E checkpoint root and OUT
to a fresh directory. Regular training and scoring still use E.

```sh
python -m cda_selfplay.diagnostic --plan docs/stage2_plan.json --run "$E" --out "$OUT" --window 20 --urgency-window 20 --relative-window 20 --gap-quotes
python scripts/diagnostic_summary.py "$OUT"
python -m cda_selfplay.frozen_panels --plan docs/stage2_plan.json --run "$E" --out "$OUT/panels.csv" --gap-window 20
```

## 12. Option F, registered before training on 2026-12-19

One counted arm from scratch on seeds 0–7 with section 1's plan digest, PPO,
curriculum and six criteria, each requiring seven of eight seeds. Apply section
11's quote rule in training and evaluation over the last 20 steps through the
deadline. Retain E's relative actions, D's urgency observation, B's inventory
reference and the 0.05 deadline charge. C stays disabled. Market orders are
unchanged. No forced targeting or synthetic liquidity. Compare the trained
policies with E and all previous runs. The frozen E replay is a separate
diagnostic. Setting gap_quote_window to zero restores E.

### Result on 2026-12-19

**Stage 2 failed.** F met both advancement conditions at 19 of 160
evaluations, but no seed sustained three successes in a row. Every seed
stalled in phase a after 1,000 iterations. The six criteria score 0/8 because
the phase c judge was never reached. Retail-fee performance remains unknown.

| Phase a measure | PR #450 | B | C | D | E | F |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mean completion at iteration 1,000 | 19.1% | 49.4% | 49.3% | 72.7% | 81.2% | 85.0% |
| Mean completion across evaluations | 19.1% | 40.4% | 42.4% | 65.6% | 75.6% | 80.5% |
| Best single evaluation | 33.7% | 55.9% | 55.4% | 84.7% | 91.0% | 96.1% |
| Mean final slippage (tick-lots) | 2,336 | 2,443 | 2,506 | 2,553 | 2,899 | 3,291 |
| Trade floor met in all 16 markets (out of 160) | 131 | 139 | 140 | 137 | 139 | 142 |
| Both advancement conditions met (out of 160) | 0 | 0 | 0 | 0 | 3 | 19 |
| Longest streak | 0 | 0 | 0 | 0 | 1 | 2 |

F improved final completion on six of eight seeds versus E. Seven seeds
reached 90% at least once. All 19 evaluations reaching 90% also met the
trade floor. Seeds 1 and 4 each succeeded twice in a row, then scored 81%
and 89% respectively with the floor still met. Removing the floor alone
would have advanced no seeds.

The RTX 4060 ran training commit `1d8e638` in 67 minutes 29 seconds in one
attempt. The [six-run comparison](stage2_comparison.csv) was checked against
all 960 evaluation rows and saved seed histories. Each run logged the same
section 1 plan hash. See [F's verdict](stage2_option_f_results.json) and the
[ledger](stage2_arms.json).

### Did retraining help beyond the quote rule?

These comparisons use only the eight final batches, 507 target seats in total.
The middle column replays E's original weights with F's quote rule (section 11).

| Measure | E | Frozen E with F quotes | Trained F |
| --- | ---: | ---: | ---: |
| Mean completion | 81.2% | 88.1% | 85.0% |
| Exact hits | 88 | 193 | 226 |
| Overshoots | 207 | 204 | 156 |
| Mean absolute error (lots) | 8.92 | 6.98 | 7.08 |
| Mean taker lots per target seat | 753 | 756 | 852 |
| Mean slippage per taker lot (ticks) | 3.848 | 3.860 | 3.857 |

Retraining increased exact hits and reduced overshoot, but left more seats
short than the frozen intervention. The completion score caps overshoots
at 100%. The 13.5% slippage increase over E accompanied 13.3% higher taker
volume. These are means of seed-level quantities, including all episode steps.

**Replay caveat.** The [execution details](stage2_trained_f_execution.csv)
come from a batched JAX evaluation of the saved policies that matched the
logged completion, slippage and floor on every seed. Separate replay attempts
on seed 3 produced 83.76% versus the saved 85.71%. The cause remains unresolved.
The verdict and training statistics above always use the original logs.

**Next diagnostic.** Compare trained F with frozen E plus F quotes across the
same 160 evaluation batches, checking shortfalls, exact matches and turnover.
Investigate seed 0's 66.7% endpoint and the seed 3 discrepancy before deciding
on another training change. Keep the acceptance criteria fixed.

## 13. Trained F versus frozen E with F quotes (2026-12-19)

**Retain F as the reference.** The full comparison reverses section 12's
endpoint impression. F won 89 of 160 pairs and improved five of eight seed
means. Gains varied from −2.15 percentage points on seed 2 to +3.41 on
seed 1. The extra trading cost warrants attention.

Both final checkpoints stayed fixed on each seed's 20 original evaluation keys
(16 markets per key). The [seed summary](stage2_matched_execution.csv) uses
equal batch weights for means and pooled counts for the 10,246 paired target
seats. Completion and cost reproduced all 160 archived E-with-F rows and all
eight archived F endpoints. The intervening F training evaluations used
different weights and are excluded from this comparison.

| Measure | Frozen E with F quotes | Trained F |
| --- | ---: | ---: |
| Mean completion | 85.87% | 86.65% |
| Batches ≥90% | 31 | 46 |
| All 16 markets met trade floor | 145 | 149 |
| Both checks | 30 | 46 |
| Exact / overshot / short | 3,769 / 3,897 / 2,580 | 4,628 / 3,324 / 2,294 |
| Mean absolute error (lots) | 7.06 | 6.61 |
| Shortfall / excess per seat (lots) | 4.07 / 2.99 | 3.93 / 2.68 |
| Episode taker lots per seat | 700 | 825 |
| Episode slippage per seat | 2,677 | 3,182 |
| Ticks per taker lot | 3.824 | 3.852 |
| Final 20 steps aiming at target | 14.14% | 23.47% |
| Final 20 steps round-tripped market lots per seat | 10.36 | 12.61 |

Round trips count the smaller of buy and sell fills. F's 18.9% higher
slippage accompanied 17.9% higher volume. **Stage 2 remains failed.**
Frozen F produced streaks of four and three on seeds 1 and 4 respectively,
while frozen E produced none. Replay streaks cannot advance a training run.
The actual F training history had 19 qualifying batches and no advances.

### Seed 0 and the final markets

Crossing all eight trained F policies with all eight final market batches
gave the same ranking at the bottom for every policy. Seed 0's markets
averaged 74.13%, versus 85.15–90.83% for the other batches. The seed 0 policy
scored 66.68% there, compared with 75.20% for the other policies on that
batch. It averaged 86.58% on the other seven batches, where the other
policies averaged 88.20%. Both the market draw and the policy mattered.

Of its 61 target seats, 11 finished flat or on the wrong side. In market 7
(zero-based), targets of +10, −40, +10, +40 and +40 ended at 0, −10, −5,
−10 and −8. While short in the last 20 steps, seats across this batch
requested 107.2 lots toward the target on average, filled 11.5 of those,
and requested 71.1 lots away. Requested volume includes repeated attempts.

### What changed the outcome?

These exploratory probes cover only the eight matched **final** batches.
All retain F quotes. Direct sets desired inventory to the target during the
last 20 steps. Guaranteed fills supply missing market lots off-book. The
preference adds one to the target bin's score before greedy selection.

| F probe | Seed 0 | Mean | ≥90% | Both checks |
| --- | ---: | ---: | ---: | ---: |
| Unchanged | 66.68% | 85.02% | 2 | 2 |
| Preference | 67.50% | 85.00% | 1 | 1 |
| Guaranteed fills | 78.28% | 86.87% | 2 | 2 |
| Direct | 91.24% | 94.83% | 8 | 7 |
| Direct with guaranteed fills | 100% | 100% | 8 | 7 |

Direct also reduced mean slippage from 3,291 to 3,101 on the existing book.
Seed 0 still missed the trade floor in one market. Guaranteed fills show
remaining liquidity constraints even when the direction is right. These
interventions change subsequent market states, so their effects need not add.

### Seed 3 repeatability

The original 85.71% and 2,680.47 slippage reproduced in the standard GPU
evaluation and in the traced replay. Three further fresh GPU processes
produced identical actions. Switching GPU matrix precision to `highest`
gave 84.04% and 2,703.79. CPU actions matched that higher-precision run.
The first difference occurred at step index 2, market 8, seat 4. With identical
observations, ask bins 3 and 4 scored 0.714336 and 0.713902 by default, then
0.714372 and 0.714711 at higher precision. The ordering flipped, and 25,958
individual action components differed across the episode. This demonstrates
numerical sensitivity. The earlier 83.76% remains unexplained. Keep the
logged verdict and record device, JAX versions and precision in future runs.

### Next experiment

Test a training-only auxiliary loss on the inventory head for active target
seats in the last 20 steps. Use the assigned target bin as the label, with a
small predeclared weight on its cross-entropy alongside PPO. Leave greedy
evaluation free to choose any legal inventory. This tests whether learning to
aim directly closes the gap seen in the probes. The fixed preference alone
did little. Retain B, the 0.05 charge, D, E, F and the registered gates.
Track exact hits, overshoots, taker volume, slippage and the trade floor.
Check reproducibility on the same device before comparing a new arm.

From the package root, set RUNS to the parent of the two training directories
and OUT to a fresh output directory. The paired CSV and aligned seat arrays
come from the first command. The second produces the endpoint probes.
Repeat the trace with `--highest` or `JAX_PLATFORMS=cpu` and distinct filenames.

```sh
python -m cda_selfplay.matched_execution --plan docs/stage2_plan.json --runs "$RUNS" --out "$OUT"
python -m cda_selfplay.matched_execution --plan docs/stage2_plan.json --runs "$RUNS" --out "$OUT" --endpoints
python -m cda_selfplay.decision_trace --plan docs/stage2_plan.json --run "$RUNS/stage2-option-f/out" --out "$OUT/default.npz"
```

## 14. Option G, registered before training on 2026-12-20

One counted run from scratch on seeds 0–7 with section 1's unchanged plan,
curriculum, advancement and six final criteria. Keep B, D, E, F and the 0.05
deadline charge with C disabled. Add 0.01 times the mean cross-entropy of the
assigned target bin in the inventory head over active controlled target seats
with 1–20 steps remaining, zero for empty minibatches. The coefficient matches
the entropy coefficient as a starting scale. Only training changes. Set
target_aux_coef to zero for F. Compare phase-a outcomes with F through B
and PR #450, reporting later phases separately if reached.

### Result on 2026-12-20

**Stage 2 failed.** The RTX 4060 ran commit `7c1af3e` from 07:34:10 to
09:24:22 local time (1 h 50 min 12 s, one attempt, JAX and jaxlib 0.12.1,
default matrix precision). All 13,000 training iterations and 260 scheduled
evaluations finished. The plan digest matched section 1. The 960 earlier
evaluations and G's log matched the saved histories. Recomputing the judge
from all eight seed results reproduced the [verdict](stage2_option_g_results.json).
See the [ledger](stage2_arms.json).

### Phase A comparison

**Six of eight seeds advanced.** No earlier arm advanced any seed. Across
the first 300 iterations, G gained 11.50 percentage points over F on the
same 48 evaluation batches. At iteration 300, mean slippage fell from 5,071
to 3,812 tick-lots. The 300-iteration comparison ends at the earliest
observed phase transition, when every seed was still evaluated in A.

| Arm | Mean through 300 | At 300 | Mean through phase A exit | At exit | Both checks | Advanced |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PR #450 | 21.79% | 17.64% | 19.09% | 19.06% | 0/160 | 0/8 |
| B | 38.70% | 35.78% | 40.40% | 49.39% | 0/160 | 0/8 |
| C | 39.56% | 34.15% | 42.45% | 49.28% | 0/160 | 0/8 |
| D | 57.49% | 62.77% | 65.64% | 72.71% | 0/160 | 0/8 |
| E | 66.30% | 74.29% | 75.55% | 81.20% | 3/160 | 0/8 |
| F | 71.53% | 81.66% | 80.48% | 85.02% | 19/160 | 0/8 |
| G | 83.03% | 89.89% | 86.63% | 91.77% | 39/103 | 6/8 |

Through-phase means weight each evaluation equally. Exit means weight each
seed's last phase A evaluation equally. Earlier runs all exited at iteration
1,000. G stopped A at 600, 300, 700, 300, 350, 1,000, 1,000 and 900 in
seed order. Successful streaks trigger exit, so exit scores favor runs
that advance. Over G's same 103 seed and iteration pairs, F averaged 77.99%
and qualified 7 times. G met the trade floor 97 times. Seeds 5 and 6 met
the floor every time but never sustained 90% completion three times running.

The [seven-run table](stage2_comparison.csv) records phase A, one row per
seed. The [phase breakdown](stage2_option_g_phases.csv) includes later phases.
Each iteration collects 128 steps in 64 markets, each with eight traders
sharing one policy and two random traders. An episode spans 512 steps.
PPO uses four epochs of eight minibatches per iteration. Every 50 iterations
there are 16 evaluation episodes. Phase C runs for 2,000 iterations before
the separate 64-episode test with random orders off. The snapshot league
is planned for Stage 4. The checkpoints here support resuming training.

### Where progress stopped

| Phase | Entered | Cleared | Stalled or failed | Evaluations |
| --- | ---: | ---: | --- | ---: |
| A | 8 | 6 | 5, 6 | 103 |
| B | 6 | 1 | 0, 2, 3, 4, 7 | 117 |
| C and final test | 1 | 0 | 1 | 40 plus final test |

B averaged 90.30% completion across evaluations. Of 117 evaluations, 65
reached 90%, 24 met the trade floor across all 16 markets and 18 met both.
Seed 7 ended at 97.00% completion but never sustained two joint successes.
Only seed 1 met both conditions three times running.

In C, seed 1 met the all-market floor in only 1 of 40 evaluations with
random orders enabled. Its last training evaluation scored 93.49%. On 64
fresh episodes without random orders it scored 72.33% against 95% required.
Median fills per active learning seat per 50 steps were 0.214 against 1
required. No market had a qualifying maker. Bounce and price response to
order flow missed their bands. Need-driven cost rose from 365.89 to 460.94
between the first and last C evaluations. Inventory stayed within the cap.
Only inventory passed for one seed. Each other criterion passed for zero.
Each required seven, with stalled seeds counted as failures.

**Next diagnostic.** Keep G as the reference. Replay fixed B checkpoints
on matched markets crossing fees (zero or half) with signal mix (A or B).
For seed 1, also toggle random orders on the same C evaluation keys.
Measure two-sided quoting, passive fills, spread capture net of fees, role
presence and completion. Different market draws and simultaneous changes
to fees and signal quality prevent attribution from these results alone.
Check whether different traits elicit different behavior before testing
independent networks. No change to the judge or policy architecture here.

## 15. Frozen G diagnostics (2026-12-20)

The [matched replays](stage2_g_diagnostic.md) isolate order flow, fees,
signals, policy mixing and quote economics. G remains the reference.
Stage 2 is still open. The proposed joint quote action has not been trained.

## 16. Option H, registered before training on 2026-12-20

One counted arm, from scratch on seeds 0–7, with the same section 1 plan,
gates, fees, training budget and final judge. Use `scripts/stage2.py --option-h`.
Keep B, D, E, F, G and the 0.05 deadline penalty. C remains disabled.
Add a single optional proposal to quote both sides at 16 ticks in all phases.
All traders retain all 25 ordinary combinations including abstention.
The new logit competes with the normalized product of the original bid and
ask distributions. Subtract log(25) from the paired score so equal raw
scores give each proposal 1/26 probability. Sample and score the resulting
26 outcomes directly. Greedy evaluation selects the most likely proposal.
Inventory choices remain separate. Existing caps, cancellation, matching,
fees and F apply after proposal selection. Archive each phase exit and
compare common phase A evaluations and advancement against G through PR #450.

### Result on 2026-12-20

**Stage 2 failed.** H advanced all eight seeds through A on the first
three checks. Five advanced through B and none passed the final test.
Training commit `82ec74b` ran on the local RTX 4060 from 09:48:55 to
12:13:37 (2 h 24 min 42 s, one attempt, JAX and jaxlib 0.12.1, default
matrix precision). The original plan hash and judge were unchanged.
The 16,900 iterations produced 338 scheduled evaluations. The saved
histories agree with the logs, and recomputing the judge matched the
[official result](stage2_option_h_results.json). See the [ledger](stage2_arms.json),
[phase A comparison](stage2_comparison.csv) and [phase history](stage2_option_h_phases.csv).

The common window covers 24 matched phase A evaluations per arm at
iterations 50, 100 and 150. Exit scores weight seeds equally and can
favor arms that stop on a qualifying streak. H's mean slippage at
iteration 150 was 16,102 tick-lots per target seat versus 2,788 for G.

| Arm | Mean through 150 | At A exit | Reached B | Reached C |
| --- | ---: | ---: | ---: | ---: |
| PR #450 | 24.25% | 19.06% | 0 | 0 |
| B | 40.61% | 49.39% | 0 | 0 |
| C | 42.93% | 49.28% | 0 | 0 |
| D | 53.74% | 72.71% | 0 | 0 |
| E | 59.12% | 81.20% | 0 | 0 |
| F | 63.77% | 85.02% | 0 | 0 |
| G | 77.04% | 91.77% | 6 | 1 |
| H | 98.34% | 98.54% | 8 | 5 |

B produced 44 joint successes in 114 checks versus G's 18 in 117.
Seeds 0, 4 and 6 stalled in B. Seeds 1, 2, 3, 5 and 7 completed C.
The final test required seven of eight seeds per criterion. Inventory
passed on five, falling cost on three and stylized facts on two.
Completion, activity and the census each passed on zero. No qualifying
maker appeared in 320 final markets. On seed 1, the only common final
seed, H scored 54.60% completion versus G's 72.33%.

### Did traders keep using the paired quote?

[Matched replays](stage2_option_h_execution.csv) use 64 markets per seed,
the final evaluation keys and frozen weights saved at each phase exit.
Sample proposals every 16 steps before caps and F limits. Each row below
averages seeds in their own phase conditions. Rate averages the per-seed
median fills per active learning seat per 50 steps.

| Exit | Seeds | Random orders | Paired proposals | Completion | Rate | Maker presence |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| A | 8 | Off | 61.38% | 86.04% | 7.726 | 71.68% |
| B | 8 | Off | 6.86% | 69.90% | 0.423 | 1.95% |
| C | 5 | Off | 0.89% | 57.96% | 0.194 | 0% |
| C | 5 | On | 3.70% | 91.22% | 3.536 | 0% |

The C controls reproduced all five official completion, cost, activity
and mean learner P&L results. With random orders off, high-signal B
traders proposed paired quotes 23.48% of the time versus 0.59% without
signals. Total passive volume per 64 markets fell from 220,491 lots in
A to 15,978 in B. Mean realized passive spread net of maker fees in C
was positive at 6.37 ticks per lot, but sparse fills did not sustain makers.

Holding the B markets fixed without random orders, A weights chose paired
quotes 45.57% of the time and lost 9,659 ticks per learner. B weights
chose them 6.86% of the time and lost 186 ticks. Removing fees from B
weights with the same signal mix left usage at 6.65%. The withdrawal
persisted in learned behavior. Replay alone cannot isolate the training
cause or assign the losses specifically to paired quotes.

**Next diagnostic.** Keep G as the reference and H as a comparison.
Before retraining, replay identical A and B checkpoints with one trader's
market orders suppressed while leaving its quotes available. Measure
inventory risk, fee-adjusted passive returns, taker costs and counterparty
losses. Determine whether frequent aggressive rebalancing makes voluntary
liquidity provision uneconomic. Keep the official judge unchanged.

To reproduce the 90 replay rows, set RUN to H's checkpoint directory.

```sh
python -m cda_selfplay.h_execution --plan docs/stage2_plan.json --run "$RUN" --out usage.csv
```

