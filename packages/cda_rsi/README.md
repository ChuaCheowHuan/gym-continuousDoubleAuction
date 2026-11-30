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

Install and tests: [docs/development.md](docs/development.md).
