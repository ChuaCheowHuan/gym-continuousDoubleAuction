# Phase 2: the L1 curriculum

Plan §7 P2: a PSRO-style league (a best response to a meta-Nash mixture of a population) and a
regime generator (POET / MAESTRO: markets that are neither solved nor impossible). The gate is
RQ1 and RQ2: does today's fixed league improve, plateau or cycle against the held-out panel, and
does an open-ended curriculum beat it on held-out markets?

Status, 2026-11-30: **built and smoke-tested; the comparison has not been run.** This page
describes the machinery and how to run it. Results will be added as a new section.

## What runs

Three arms train the same PPO league (gym-CDA's trainer, 4 agents, 2 trainable, 512-step
episodes) for the same number of iterations, in gym-CDA's exogenous market with settlement. Each
run is cut into generations (default 6 × 5 iterations = the standard tier's 30), each restoring
the last; between generations the curriculum updates its state.

| Arm | Opponent seats | Market |
|---|---|---|
| `fixed` | gym-CDA's own league pool (random baselines, champions) | the base exogenous market |
| `psro` | drawn per episode from the Nash mixture over a population of past generations, plus `league` | the base exogenous market |
| `curriculum` | as `psro` | drawn per episode from a buffer of generated regimes, base kept at 25% |

The base market is gym-CDA's exogenous defaults, the same market as the evaluator's
`exo_settlement` validation regime. All three arms run with the same extension enabled, so the
code path is the same; in `fixed` its state never changes.

```mermaid
flowchart LR
    subgraph GEN["one generation (gym-CDA trainer, restored)"]
        TR["train 5 iterations"]
    end
    subgraph CUR["between generations (cda_rsi.phase2)"]
        POP["population += this generation's modules"]
        PAY["play the new rows of the payoff matrix"]
        NASH["Nash mixture (+10% uniform)"]
        REG["mutate regimes; keep 0 < regret, oracle edge > 0"]
    end
    ST[("curriculum_state.json")]
    WR["rsi_curriculum env wrapper<br/>(in every env runner)"]
    TR --> POP --> PAY --> NASH --> ST
    TR --> REG --> ST
    ST --> WR --> TR
```

## The pieces (`cda_rsi/curriculum/`)

- **`extension.py`: the `rsi_curriculum` gym-CDA extension** (gym-CDA docs/30, entry point
  `gym_cda.extensions`). An env wrapper: at each reset it reads the state file (when it has
  changed), draws the episode's regime by weight and plays it in an env built from the run's own
  config plus the regime's overrides, and draws a member of the opponent mix for every
  non-trainable seat. A module member's action replaces the league's in that seat, so the
  trainable modules play the member while RLlib trains only them. `league` leaves the seat to
  gym-CDA's pool. No gym-CDA change was needed. Since 0.2.0 (2026-12-07) a member may also be
  an external seat (`llm_bot`, `llm_step`, `llm_stance`; [llm_agents.md](llm_agents.md)), kept
  with its child process for the run and closed with the wrapper. Since 0.3.0 (2026-12-08) a
  regime may carry its own `opponent_mix`, played in that market instead of the state's (L0 arm
  D9 seats the panel's bots only in the markets without a fundamental).
- **`meta.py`: PSRO's meta-game.** New members are played against every member in the base
  market, seats alternating and swapped on odd episodes as the evaluator's cross-play does. The
  mixture is the evaluator's own max-entropy Nash (`crossplay.nash_average`), blended with 10%
  uniform so a pure equilibrium does not shut the rest out. The population is capped at 12:
  the oldest members with no Nash weight go first.
- **`regimes.py`: the regime space.** Eleven settings of the exogenous market: the
  fundamental's volatility, jumps and mean reversion; how many informed traders there are, how
  late and how noisily they see the fundamental; noise-trader flow; maker spread and skew. A
  mutation moves two of them by a normal step of a quarter of their range. It never changes the
  matching rule, fees, horizon or observation, so every module plays in every regime. A regime
  may also carry the depth and flow keys of `EXTRA` (maker levels and size, noise-trader count,
  informed threshold and size), which Phase 1b's calibration fits and mutation never moves.
- **`learnability.py`: neither solved nor impossible.** In each market, seat 0 plays the agent
  (the generation's `policy_0`), then an oracle (Phase 1's informed script, which reads the
  hidden fundamental), on the same seeds against random seats. A regime is kept if the oracle
  makes money (an edge exists) and the agent makes less than it (regret > 0); the buffer keeps
  the four with the most regret (PAIRED's score; MAESTRO and PLR rank the same way), weighted by
  rank.
- **`state.py`**: the state file, written atomically between generations.

`cda_rsi/phase2.py` is the loop and its command line:

```bash
python -m cda_rsi.phase2 run --arms fixed psro curriculum --seeds 0 1 2 3 --out runs/p2 \
    --parallel 4 --workers 1
python -m cda_rsi.phase2 score --out runs/p2 --workers 4            # final generation
python -m cda_rsi.phase2 score --out runs/p2 --workers 4 --generations 2   # RQ1 curve
python -m cda_rsi.phase2 report --out runs/p2
python -m cda_rsi.phase2 report --out runs/p2 --regimes exo_replay_btc
```

`run` and `score` resume where they stopped. Every knob is a `--set KEY=VALUE` (`phase2.DEFAULTS`).
`--set centre=runs/cal/fit.json` roots every arm in a calibrated market instead of gym-CDA's
defaults, with the calibration's spread as the mutation step ([phase1b.md](phase1b.md)).
A fourth arm, `feedback` (Phase 6b), adds regimes made from closed live shadow windows, capped at
`feedback_cap` of the episodes, with `curriculum` as its control: `--arms curriculum feedback
--set feedback=PATH` ([phase6b.md](phase6b.md)). It is not in the default `--arms`.
The report pairs arms by seed, applies the evaluator's acceptance test with a Holm-style
correction for two comparisons, breaks the final score down by panel regime, and prints the
score by generation.

## What the report can and cannot say yet

- **The noise floor comes from a report file.** `report --noise-floor <noise_floor.json>` quotes
  that report's σ and recommended seeds. Without it the report uses Phase 0's (σ = 2.1 points per
  seed, closed market, liquidation training) and labels it provisional at the top. The floor is
  taken from the seeds of the L0 arm carried forward (issue #30, option C1):
  `python -m cda_rsi.noise_floor from-curve <arm>/curve --out <dir>` turns that arm's learning
  curve (each seed's last checkpoint, already scored by the frozen evaluator) into a
  `noise_floor.json`. No arm is accepted on this report alone.
- **Held-out markets.** Every arm trains in the base exogenous market, which is the
  `exo_settlement` validation regime. `exo_replay_btc` (a replayed BTC book) and the closed-market
  regimes are markets no arm trains in; `exo_jumpy_lagged` is in the sealed test split and is
  touched once, at the gate (`score --unseal-test REASON`). The curriculum's generator never
  reads the panel, but its space contains the test regime's settings; `report` should be read
  with the regimes it visited (`curriculum_state.json`, `history`).
- **Compute is equal in env steps, not in wall-clock.** The `psro` and `curriculum` arms also
  play meta-game and learnability episodes between generations; each generation's `overhead_s`
  is recorded in the state's history.

## Smoke run (2026-11-30)

One `curriculum` run at the screen tier, 2 generations of 2 iterations, short meta and
learnability episodes, in this cloud container (4 cores):

- Both generations trained; the second restored the first with the extension on. Training took
  33 s and 44 s per generation (most of it start-up); the curriculum step 8 s and 12 s.
- The meta-game had no invariant hit. The Nash mixture put its weight on `gen0:policy_0`.
- The generator proposed 3 regimes per generation and kept 2: one with no informed traders
  (oracle +0.058%, agent +0.008%) and one with informed traders 3 steps late; it refused one the
  agent already beat the oracle in.
- Scoring both final modules through the frozen evaluator (validation split, 4 workers) took
  66 s, about 2 core-minutes per module.

These numbers check the pipeline, nothing else.

## Compute for the comparison

Measured on this container: a standard-tier generation (5 iterations) trained in 69 to 89 s,
and the curriculum step took 18 to 25 s with 4 workers (it grows with the population).

| | Per run | 3 arms × 16 seeds, 4 cores |
|---|---|---|
| Train, 6 × 5 iterations | about 8 to 9 min | about 2 to 2.5 h |
| Curriculum overhead (psro, curriculum) | 2 to 4 min | included above |
| Score both final modules | about 4 core-min | about 50 min |

Scoring every second generation for the RQ1 curve triples the last line. Plan §10 puts Phase 2 on local CPU; more cores shorten both lines in proportion.

## Limits

- **Warm-started best responses.** Each generation continues training the same modules instead
  of training a fresh best response, as most practical PSRO variants do. The population is the
  modules' own history.
- **Overridden seats still sample.** RLlib computes an action for an overridden seat from the
  league's module and the wrapper discards it; those seats are not trained, so only time is lost.
- **Learnability is noisy.** Four 256-step episodes per policy per regime; the regret gaps the
  smoke run saw were a few hundredths of a percent, near the episode noise. The buffer's ranking
  is a heuristic, not a test.
- **The oracle is the informed script** of Phase 1. In a regime without informed traders it can
  still trade on the fundamental, so "edge" means an edge for someone who sees it, not for an
  agent that reads only the book.

## Comparison run, partial (2026-12-01)

The full comparison (`phase2 run --arms fixed psro curriculum --seeds 0 ... 15 --parallel 5
--workers 1`, settings in [results/phase2/phase2_meta.json](results/phase2/phase2_meta.json): 6 generations of 5 iterations, `base_seed`
20261201) ran on Huan's PC from 16:09 to 19:08 UTC and stopped with 45 of 48 runs finished:

| Arm | Runs done | Generations done |
|---|---|---|
| fixed | 16 / 16 | 96 / 96 |
| curriculum | 16 / 16 | 96 / 96 |
| psro | 13 / 16 | 86 / 96 (missing: seed 1 gens 3-5, seed 6 gens 0-5, seed 8 gen 5) |

The three failures are Ray start-up crashes on Windows (raylet `CreateFileMapping()` error 1450,
`ERROR_NO_SYSTEM_RESOURCES`), before that generation's training began; the checkpoints end at
the last finished generation, so a resume trains only the 10 missing generations. The likely
cause, not proven, is five Ray instances each reserving about 6 GB of object store; capping it
(`RAY_DEFAULT_OBJECT_STORE_MAX_MEMORY_BYTES`) is the proposed fix and waits on Huan. Nothing is
scored yet, and the arms are not compared until all 48 runs are done: psro would otherwise have
13 seeds against 16. Timings on that PC: a generation trains in about 65-95 s and its curriculum
step takes 50-330 s. Checkpoints (3.5 GB) stay on the PC.

## Comparison run, final (2026-12-02)

The three missing psro runs were resumed on 2026-12-02, with Ray's object store capped at 2 GB
(`RAY_DEFAULT_OBJECT_STORE_MAX_MEMORY_BYTES=2000000000`), which stopped the error 1450 crashes.
All 48 runs finished and were scored on evaluator digest 7aae8b36. The report is
[results/phase2/phase2.md](results/phase2/phase2.md) ([json](results/phase2/phase2.json)).

| Arm | Seeds | Final score (mean) | SD across seeds |
|---|---|---|---|
| curriculum | 16 | -2.545% | 0.653% |
| fixed | 16 | -2.692% | 0.931% |
| psro | 16 | -3.113% | 1.791% |

Neither comparison is accepted: psro-fixed -0.421% (7/16 wins, p 0.413), curriculum-fixed
+0.148% (8/16 wins, p 0.607). By regime, curriculum is ahead in `exo_settlement` (-1.30% against
fixed's -2.33%), and the arms are close elsewhere. Two modules were rejected at scoring (fixed
seed 13 gen 5 policy_0, psro seed 7 gen 5 policy_0). The report still uses the placeholder
noise floor σ 2.1%; the floor re-measured in [phase1.md](phase1.md) (about 1.0 to 1.4 points)
would not change the verdict, since no p-value is near the threshold.

## Noise floor of the D arms (2026-12-07, issue #30)

Measured with `noise_floor from-curve` on each arm's learning curve (3 seeds, each seed's last
checkpoint, evaluator digest 25f2d3f7, scored at liquidation value). D6's report is
[results/noise_floor_D6/noise_floor.md](results/noise_floor_D6/noise_floor.md)
([json](results/noise_floor_D6/noise_floor.json), [scores](results/noise_floor_D6/scores.json)).

| Arm | Run score (mean) | SD across seeds | Evaluation sem of one checkpoint | Smallest gap, 3 seeds / 10 seeds |
|---|---|---|---|---|
| D4 | not kept | 0.0071% | about 0.015% | not kept |
| D5 | not kept | 0.0154% | about 0.015% | not kept |
| D6 | -0.1622% | 0.1198% | 0.0306% | 0.274% / 0.150% |

D6's spread is about ten times D4's and D5's: one of its six modules (seed 1, policy_1) ends at
-0.45%, and its run score is the overall score, not the edge half (D6 failed look 1 with an edge
of +0.008%). The small-order D arms vary by hundredths of a point between seeds, against Phase
0's placeholder of 2.1 points and the 1.0 to 1.4 points re-measured in Phase 1 for large-order
agents. For an arm like D5, pass `--noise-floor` a report from that arm's own curve.
