# Phase 1b: simulator calibration

Plan §7.1.2 (RQ9). Phase 1's background traders run on gym-CDA's default parameters, and
Phase 2's regime generator mutates around those defaults without knowing which settings look like
a real market. Phase 1b fits them to recorded books, so training happens in a market whose
statistics are close to the real one's.

Status: built and smoke-tested on the bundled Hyperliquid sample. No fit on real recordings has
run yet (they are on Huan's machine), and gate (b) needs two arms of training.

## The loop

```
recordings (validation data only)        gym-CDA, background traders only
        │ live/book.py parsers                    │ series.simulate
        ▼                                         ▼
   Series per UTC day  ──── stats.compute ────  Series per seeded episode
        │                                         │
        ▼                                         ▼
   Target (centre, scale per statistic) ◄── distance ──  CMA-ES over regimes.KEYS
                                                          │
                       fit.json: regime, residuals, spread ┘
                       check.json: gate (a) on held-out days
                       panel_regime.json: a proposed validation regime (a person adds it)
```

- **Series** (`calibrate/series.py`). A book sampled once per step: the top 10 levels a side
  and the trades since the last sample, prices in ticks and sizes in contracts.
  `InstrumentMap` (`live/adapter.py`) sets the units: one simulator tick is
  `real_tick × ticks_per_sim_tick`, one contract is `size_per_contract`. `--interval` sets how
  many seconds of recording one step stands for. A recording's gaps (a disconnect, a sequence
  gap) start a new segment, and no statistic spans two segments. Replay CSVs work too, one per
  day, but they hold no trades, so the trade statistics drop out of their target.
- **Statistics** (`calibrate/stats.py`, 29 of them). Spread (mean, 90th percentile); depth at
  levels 1 to 5; the gap between levels; size added and cancelled per step at levels 1 to 3 (a
  cancel is a fall in size that trades at that price do not explain); trade rate, volume and
  size; the mid's change over 1, 10 and 60 steps (standard deviation, excess kurtosis);
  autocorrelation of absolute changes at lags 1 and 10 (volatility clustering) and of changes
  at lag 1 (bid-ask bounce); and the correlation of the touch's order-flow imbalance with this
  step's and the next step's mid change. These are the stylized facts LOB-Bench and Vyetrenko
  et al. measure, cut to what an L2 feed with trades defines.
- **Distance** (`calibrate/distance.py`). The target is the fit days' statistics: per
  statistic, the mean over days (the centre) and the standard deviation across days (the scale),
  floored at 10% of the centre. A point's distance is the RMS of its z-scores, each softly capped
  at 10 (`10 × tanh(|z| / 10)`) so one statistic the simulator cannot reach does not drown the
  rest. A statistic the simulation leaves undefined (the kurtosis of a mid that never moves)
  costs the full cap, so a degenerate market never wins by leaving statistics undefined.
- **Search** (`calibrate/fit.py`). CMA-ES (the `cma` package) over every key a regime may set,
  each scaled to [0, 1] by its bounds, starting at gym-CDA's defaults. The keys are Phase 2's
  `SPACE` (fundamental, informed and noise traders, maker spread and skew) plus `EXTRA`, the
  depth and flow keys only calibration moves: `market_makers.levels`, `market_makers.level_size`,
  `noise_traders.count`, `informed_traders.threshold_ticks`, `informed_traders.max_size`. Every
  point plays the same seeds (common random numbers). Defaults: 300 evaluations, population 12,
  2 episodes of 2,000 steps each.
- **Data rule** (plan §11.1). Only validation data is used: every registered live window that has
  not been scored yet (`live/registry/`) is cut out of the recording, on every feed, as if it
  were a gap.

## Outputs

| File | What it holds |
|---|---|
| `stats.json` | each day's statistics, sample counts, the instrument map, the windows cut |
| `fit.json` | the calibrated regime, its statistics and per-statistic residuals, the default market's on the same seeds, `spread` (the search's final standard deviation per key), the history of the search |
| `check.json` | gate (a): calibrated vs default on the held-out days, on seeds the fit never used |
| `panel_regime.json` | a proposed validation regime for the evaluator; the evaluator is frozen, so adding it is a person's step (CLAUDE.md rule 1) |
| `gate_b.json` | gate (b): the two arms' replay scores and the acceptance test |
| `calibration.md` | the report |

The calibrated market feeds the rest of the plan:

- **Phase 2's generator** starts from it: `python -m cda_rsi.phase2 run ... --set
  centre=runs/cal/fit.json`. Every arm's root market becomes the calibrated regime (kept at
  `base_weight`), and the generator mutates with the fitted `spread` as each key's step. `EXTRA`
  keys are carried by every child and never mutated, so Phase 2's draws over `SPACE` are what they
  were before. Without `centre`, nothing changes. (The PSRO meta-game's payoff episodes still
  play gym-CDA's base market.)
- **Training in it** for gate (b): `python -m cda_rsi.calibrate train-args --out runs/cal` prints
  the `--set` lines for `noise_floor train` (`exogenous=...`, `terminal_valuation=settlement`).

## Gate (RQ9)

- **(a)** On held-out days, the calibrated market is closer than gym-CDA's defaults: its distance
  is lower, and at least half of the statistics are closer (|z| no larger). The statistics that
  got worse are listed, since a closer total can hide one that matters.
- **(b)** Agents trained in the calibrated market score higher on replayed real books than agents
  trained in the default market at equal compute. Each seed's candidate is scored with
  `phase5 transfer --replay`; `calibrate gate-b` takes the mean over the `replay_*` regimes per
  seed and applies the evaluator's `stats.accept` (better, and separated at α = 0.05). (b) is
  the one that matters.

## Commands

```bash
# statistics per UTC day of a recording (or --replay CSV, one per day)
python -m cda_rsi.calibrate stats --recording data/raw --feed binance.BTCUSDT \
    --real-tick 0.01 --size-per-contract 0.001 --interval 1 --out runs/cal/stats.json
# fit on all but the last two days; gate (a) on those two; report
python -m cda_rsi.calibrate fit --stats runs/cal/stats.json --holdout-last 2 --workers 4 --out runs/cal
# gate (b)
python -m cda_rsi.calibrate train-args --out runs/cal
python -m cda_rsi.calibrate gate-b --calibrated 'runs/b_cal/*/transfer.json' \
    --default 'runs/b_def/*/transfer.json' --out runs/cal
```

`fit` takes `--keys` (fit a subset), `--exclude-stat` (leave a statistic out of the target),
`--evals`, `--popsize`, `--sigma0`, `--episodes`, `--steps`, `--levels` and `--seed`.

## Compute

One evaluation is `episodes × steps` env steps at about 2.5 ms a step on one CPU core: 2 × 2,000
steps is about 10 s, so the default 300 evaluations take about 50 core-minutes (plan estimate: 1
to 3 core-hours per instrument). Gate (b) is two arms of standard-tier training on 4 to 8 seeds.

## Smoke run (2026-12-01)

The bundled Hyperliquid BTC sample (64 five-minute bars, no trades) split into two "days" of 32
rows, one held out, 25 evaluations of one 300-step episode (6 s). It only shows the pipeline
runs end to end: five-minute bars are not the one-second steps a real fit uses. What it does show
is the kind of residual a real fit will report. The sample's spread is one tick, and gym-CDA's
makers cannot quote tighter than two (`half_spread_ticks` is at least 1, and a centre between
ticks rounds the bid down and the ask up, which gives three): `spread_mean` stays at z ≈ +19
whatever the fit does. The plan's answer to such a residual is a gym-CDA parameter, off by
default; this one is the first candidate, once a real recording confirms it.

## Tests

`tests/test_calibrate.py`: a two-day Binance recording rebuilt into one series per UTC day
(units, which update and trade each sample holds, a disconnect), unscored live windows cut like
gaps and scored ones kept, replay CSVs without trades and a non-replay CSV refused; the
statistics on books with known answers (spread, depth, gaps, return deviation and bounce, OFI,
adds and cancels net of trades), no statistic across a gap; the simulator repeating under a
seed; the target's scales and floor, the soft cap, an undefined statistic costing the most;
gate (a)'s rule; encoding in bounds with integers kept, every decoded point a valid gym-CDA
market; `EXTRA` keys carried and never mutated, the fitted spread as the mutation step; the
centre rooting Phase 2's generator; a fit moving toward a market with known parameters; the
day split; the command line end to end on the bundled sample, `train-args` and `gate-b`.
