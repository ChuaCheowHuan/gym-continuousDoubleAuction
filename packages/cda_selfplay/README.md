# cda_selfplay

A self-play order-book market in which pure-RL agents trade with one another, improved by RSI loops, and judged only against opponents they never met.

**Status (2026-12-18): Stage 0 written; Stage 1a profiled; Stage 1b complete: the core market in JAX, the instruments, and the core PPO loop, which passes the K1 check on 2 seeds.** The specifications below were written before any code, as Stage 0 requires. Stage 1a profiled gym-CDA ([docs/stage1a.md](docs/stage1a.md)), and a separate JAX version of the market was benchmarked against it ([docs/jax_benchmark.md](docs/jax_benchmark.md)). By decision 25 the core is built in JAX on the GPU, with gym-CDA preserved unchanged as the reference; Stage 1b part 1, the market and its checks, is in [docs/stage1b.md](docs/stage1b.md).

## Where the design and the build plan live

The design and the build plan are the owner's research documents. They are kept outside this repository:

- `Self-play RSI design.md`: principles P1 to P16, the core, levels and loops, L3 research, the judge;
- `Self-play RSI build plan.md`: Stages 0 to 6, the risks, and the decision record (decisions 1 to 24).

This package implements them. Where the specifications below cite "decision N" or "P*N*", the numbering is theirs.

## The core in one paragraph

The core market runs on gym-CDA with RLlib, extended for this market. It contains:

- **Agents:** a fixed number of PPO seats with one shared MLP, told their own settings.
- **Information:** central signals of sampled quality about a scripted hidden value.
- **Need:** per-agent need as simple reward terms.
- **Random agents:** a random share of the orders, sampled per episode.
- **Fees:** retail-like.
- **Action:** a target position plus bid and ask quote offsets.

The core's loops use PPO only:

| Level | Loops |
|---|---|
| L0 | PPO update |
| L1 | Fixed curriculum, snapshot pool, exploiter |
| L2 | Trying a candidate, gate search, population-based tuning of PPO's settings |
| L3 | Research and design by hand |
| Judge | Panel refresh |

Anything beyond the core enters only as an L3 research candidate, for a failure a probe has diagnosed. It needs the owner's approval and is written by Claude Code or Codex, as the owner chooses (P16, decision 24).

## Specifications (Stage 0)

| File | What it fixes before any code |
| --- | --- |
| [docs/judge.md](docs/judge.md) | Profit accounting, known-truth markets, the anchor set, the population split and cross-play scoring, the exploiter test, the pass bar, the sealed split, the panel refresh rule |
| [docs/instruments.md](docs/instruments.md) | The behaviour census and its cells, the probes, the plasticity monitors, the alarms, the stylized facts and their bands, the trade floor |
| [docs/loops.md](docs/loops.md) | The rules of every core loop, the budgets per stage, and who approves what |
| [docs/statistics.md](docs/statistics.md) | Each stage's primary test, the seed plan, the counting rules, the e-value pacing rule, and the provisional power calculation |
| [docs/research.md](docs/research.md) | The research question for each probe failure, and the record every L3 candidate keeps |
| [docs/stage0.md](docs/stage0.md) | The Stage 0 checklist: what is written, and what Stage 1b or Stage 2 must measure before a number is frozen |
| [docs/stage1a.md](docs/stage1a.md) | Stage 1a: where a gym-CDA run spends its time, the recommended run settings, the projected hours per stage, and decision 22's JAX trigger (not fired). Script: `scripts/profile_env.py`, removed with the RLlib package it timed (#549), in the git history at [`efc4c53`](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/efc4c53/packages/cda_selfplay/scripts/profile_env.py); numbers: [docs/stage1a_results.json](docs/stage1a_results.json) |
| [docs/jax_benchmark.md](docs/jax_benchmark.md) | A separate JAX version of the market (an order book checked equal to gym-CDA's, an 8-agent market, PPO matched to gym-CDA's settings) and its speed against gym-CDA. Code: [jax_bench/](jax_bench/); tests: [tests/](tests/) |
| [docs/stage1b.md](docs/stage1b.md) | Stage 1b part 1: the core market in JAX (`cda_selfplay/market.py`, its config `cda_selfplay/config/core_market.json`), the market checks and its speed |
| [docs/parity_plan.md](docs/parity_plan.md) | A proposed plan for a JAX version with gym-CDA's behavior and file structure: the layout, seven phases, how equality is tested, the risks, the divergence register, and the owner's four decisions. Not started |

## What this package reuses

It calls these pieces rather than copying them (P13):

- from gym-CDA: the order book, the matching rules, fees, the encoder registry, and NAV conservation;
- from cda_rsi: the arms ledger (`cda_rsi/ledger.py`), the seed plan (`cda_rsi/seedplan.py`), the statistics helpers, the sealed-split access log, the PC runner and watchdog, the code guard (`cda_rsi/evolve/guard.py`), and the calibration statistics (`cda_rsi/calibrate/stats.py`).

cda_rsi's frozen evaluator is not used here and is not changed.
