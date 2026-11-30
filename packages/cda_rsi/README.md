# cda_rsi

Research on recursive self-improvement (RSI) for order-book trading agents, built on
[gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction) and
its extensions ([cda_jepa](https://github.com/ChuaCheowHuan/cda_jepa),
[cda_disco_rl](https://github.com/ChuaCheowHuan/cda_disco_rl),
[cda_cbp](https://github.com/ChuaCheowHuan/cda_cbp)).

Start with the plan: [docs/RSI_RESEARCH_PLAN.md](docs/RSI_RESEARCH_PLAN.md).

## Phase 0 (foundations)

- **Frozen evaluator** ([docs/evaluator.md](docs/evaluator.md)): scores a checkpoint against a
  panel of scripted opponents and held-out market regimes, checks the ledger on every step, and
  refuses to run if its own files changed.
- **Seed noise floor** ([docs/phase0.md](docs/phase0.md)): how far apart PPO runs land when only
  the seed differs, and how many seeds it takes to tell two arms apart.
- **Live recorder** ([docs/recorder.md](docs/recorder.md)): records free public crypto
  order-book feeds for later replay and shadow tests. No orders, no API keys.

```bash
python -m cda_rsi.evaluator score --checkpoint RUN/chkpt/iter_00030 --module policy_0 --workers 4
python -m cda_rsi.noise_floor train --seeds 0 1 2 3 4 5 6 7 --out runs/noise --parallel 3
python -m cda_rsi.noise_floor score --out runs/noise --workers 4
python -m cda_rsi.live.recorder --out data/raw
```

## Phase 1 (an order book with something to say)

[docs/phase1.md](docs/phase1.md). gym-CDA's `exogenous` key adds a hidden fundamental, settlement
at it, and background traders that do not learn (noise, informed, market makers), plus replay of
a recorded book. Here: converters into the replay format (a free Hyperliquid BTC sample is
bundled; Binance recordings from the recorder) and the gate: the book predicts the fundamental
(R² 0.85, control −0.27), a scripted informed seat profits, NAV conservation holds.

```bash
python -m cda_rsi.phase1 --seeds 16 --steps 512 --out docs/results/phase1
python -m cda_rsi.market.convert imbalance BTC_sample_7d.csv btc_replay.csv --tick 1
```

Install and tests: [docs/development.md](docs/development.md).
