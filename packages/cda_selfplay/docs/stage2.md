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
