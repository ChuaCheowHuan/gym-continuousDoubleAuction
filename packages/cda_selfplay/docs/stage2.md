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

