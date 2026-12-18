# Statistics

Stage 0 specification, written 2026-12-18. These rules make every claim of an edge countable, and keep the number of tries from turning luck into a result (P9).

Marks: (read), (inferred), (provisional) as in [judge.md](judge.md); (gk) = from general knowledge, not a page read here.

## 1. Units and scores

- **Unit of analysis.** One training seed of the candidate, scored on one held-out population, gives one edge ([judge.md](judge.md) section 5).
- **Seeds.** A candidate's seeds are numbered in a fixed order and run in that order.
- **Pairing.** Every comparison is paired: same evaluation market seeds, same population, same seat.
- **Score.** Edge is after-fee return in percent of starting NAV, minus passive's, averaged over the evaluation market seeds, at random share 0 to 2%.

## 2. Each stage's primary test

Each stage has one primary test, written here and frozen in a `plan.json` with its sha-256 digest before the stage runs, as cda_rsi's Stage 1 did (read). Everything else a stage reports is secondary.

| Stage | Primary test |
| --- | --- |
| 1b | Every market check holds: conservation; K1 told value earns most; K2 ranks planted signals correctly; a random agent loses about the fees; the training loop reproduces the told-value seat's earnings. A conjunction of checks, not a hypothesis test |
| 2 | In phase c of the curriculum, on all 8 population seeds: target completion ≥ 95%; inventories inside the cap; trade floor met; the five stylized facts inside their bands; the census passes. Each criterion must hold on at least 7 of 8 seeds |
| 3 | The candidate passes the bar ([judge.md](judge.md) section 6) on the held-out populations. The floor is tested with the seed plan (section 3); the share is a point estimate against E_inf. The plan's "5 of 6 seeds" becomes: at least 5 of 6 seeds with a positive edge, and the seed plan passes |
| 4 | Paired by seed against the no-league control: the league candidate's edge is higher, by the seed plan. It must also keep 70% of its edge against a fresh exploiter, and the market must stay inside its bands with the census passing |
| 5 | Paired by seed against the best earlier candidate: higher by the pre-registered margin ([loops.md](loops.md), L2.0), by the seed plan |
| 6 | One look, on the sealed split: the Stage 3 bar. No second look |

## 3. The seed plan

Stages 3 to 5 use cda_rsi's seed plan unchanged (read: `cda_rsi/seedplan.py`, `docs/seed_plan.md`):

- looks at 3, 5 and 8 seeds;
- look 1 can only stop for a fail;
- looks 2 and 3 pass at one-sided α 0.025 each, so the family-wise error stays at or below 0.05;
- every look also reports a Wilcoxon signed-rank p and a bootstrap p, to show when a result rests on one seed.

Its "gate passed" input is replaced by the refined gate of this package.

## 4. Counting: the ledger

Every counted arm is one entry in the arms ledger, using cda_rsi's `ledger.py` (read). A **counted arm** is any of these:

- each L3 candidate tried through L2.0;
- the L2.1 gate search, once, whatever its variants;
- the L2.2 tuning run, once;
- each refreshed panel version.

Two rules follow from the ledger:

- **Replication.** Before the sealed test, a passing arm must replicate on fresh seeds at alpha 0.05 / k, where k is the number of counted arms for the current panel version (Bonferroni across arms, as cda_rsi does).
- **No silent re-runs.** An arm re-run with a changed setting is a new arm.

## 5. The e-value pacing rule

Loops that select by the judge (L2.0's keep decision, L2.2's exploit step, J.1's adoption) may act only when the evidence is strong enough. The evidence is an **e-value**, which stays valid however often it is checked (gk: betting e-processes, Waudby-Smith and Ramdas).

For a variant against the incumbent, on paired differences d_1, d_2, … (one per evaluation market seed, clipped to [-B, B]), the e-value after n pairs is:

    E_n = product over i of (1 + λ · d_i / B)

- B is a bound on one paired difference, set in Stage 2 from the measured spread.
- λ = 0.5 (provisional).

**Acting.** The loop acts once E_n ≥ 1 / α_k, with α_k the ledger's current alpha. Until then it keeps the incumbent and says "not yet". When the stage's budget runs out without crossing, the variant is dropped.

For L1 loops this rule is not needed: they use learning signals and claim no edge (decision 14).

## 6. The power calculation (provisional)

The spread of the edge across seeds in the new market is unknown until Stage 2 measures it. Until then, the plan uses cda_rsi's measured spreads as the range (read):

- about 0.02 percentage points across seeds for small-order arms (A1, 2026-12-05);
- about 0.12 percentage points for the D6 noise floor (overall score).

This market caps size, so the small-order figure is the more relevant one, but the wider one is kept as a warning.

Seeds needed to detect a mean edge g at power 0.8, one-sided, normal approximation: n = ((z₁₋α + z₀.₈) · sd / g)²

| sd (pt) | g = 0.02 | g = 0.05 | g = 0.10 |
| --- | --- | --- | --- |
| **α = 0.025** (multiplier 2.80) | | | |
| 0.02 | 8 | 2 | 1 |
| 0.05 | 50 | 8 | 2 |
| 0.12 | 283 | 46 | 12 |
| **α = 0.005, k = 5 arms** (multiplier 3.42) | | | |
| 0.02 | 12 | 2 | 1 |
| 0.05 | 73 | 12 | 3 |
| 0.12 | 421 | 68 | 17 |

**What this sets.**

- **When the bar is far above the spread, 8 seeds are enough.** The fee-to-edge rule ([judge.md](judge.md) section 2) exists to keep it that way.
- **When the bar is close to the spread, no affordable number of seeds resolves it.** For example, a bar of 0.02 with an sd of 0.12 needs 283 seeds. Such a stage is redesigned before it runs, never run and hoped for.

**The rule.** At the end of Stage 2, measure sd on 8 seeds of the best-informed agents and of passive. Then fix three things in the Stage 3 `plan.json`, before Stage 3 trains:

- the share of E_inf in the bar;
- B;
- the seed count.

These are not changed afterwards.
