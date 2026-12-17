# Phase 6: shadow trading and the paper account

Plan §7 P6 and §11: test frozen agents on real order books. V0 replays recordings, V1 runs on
a live public feed with simulated fills, and V2 checks the order path on the IBKR paper account.
Live data is a test set, never a training signal (§11.1).

Status, 2026-11-30: **built and unit-tested against fakes.** No window has been registered or
run. The cloud cannot reach exchange APIs or IB Gateway, so V1 and V2 run on Huan's machine.
Results will be added as new sections.

## Pieces (`cda_rsi/live/`)

| File | Job (plan §11.3) |
|---|---|
| `book.py` | An L2 book, and parsers from the recorder's raw messages (Binance, Coinbase, Kraken) to book, trade and gap events. A Binance sequence gap or a disconnect yields a gap; the book is unknown until the next snapshot |
| `shadow.py` | The shadow broker: cash, position, resting orders, fees, and the §11.4 fill models. Conservative: a resting order fills on a print through its price, or at its price after the visible size ahead of it has traded; marketable orders walk the book and pay the taker fee; every order arrives `latency_ms` after the decision. Optimistic: no queue. It logs conduct events and every fill with its mid |
| `adapter.py` | Real book to gym-CDA observation, and action to order intent. A one-agent gym-CDA env in replay mode (no background traders) holds the real book as its only frame, so the public features come from gym-CDA's own code. The private block is recomputed from the shadow broker; `time_left` is held at a constant. `InstrumentMap` maps the real tick and contract size to the simulator's |
| `strategies.py` | The agent (a policy function on the adapter's observation) and the §11.1 baselines: do nothing, Avellaneda-Stoikov, order-flow imbalance, TWAP |
| `risk.py` | Limits on position, notional, order size, order rate, daily loss and a price band, plus a kill switch (a file, or a daily-loss breach) that survives a restart. `log` mode (V1) records breaches; `enforce` mode (V2, P7) refuses the order. Cancels always pass |
| `metrics.py` | Daily P&L, Sharpe, Sortino, max drawdown, markouts at 1, 10 and 60 s, the deflated Sharpe (Bailey and López de Prado), and Spearman's rank correlation for RQ7 |
| `registry.py` | Pre-registration: a window's candidates (with module hashes), thresholds, length and fill settings, written once to `cda_rsi/live/registry/<window>.json`. A window is scored once; a rescore needs a stated reason, which is logged. Changed checkpoints are refused |
| `shadow_run.py` | V0 and V1: every candidate and baseline under both fill models, each in its own lane with its own broker and risk manager, all on one event stream. The report judges each candidate by its margin over the best baseline under conservative fills, the deflated Sharpe over the number of candidates, conduct (`cda_rsi/conduct.py`) and the kill switch, and flags one that wins only under optimistic fills |
| `broker.py` | The order-path interface, a rate limiter, order reconciliation, and `FakeBroker` for tests |
| `ibkr.py` | The IBKR connector over `ib_async`: refuses any account that is not a paper account (`DU...`), reconnects with backoff, rate-limits, maps order status |
| `paper_check.py` | V2: connect, check the account is paper, place a far-from-market order, see it acknowledged, cancel it, reconnect and reconcile, trip the kill switch, disconnect. Each step is reported |

## Running it (on Huan's machine)

```bash
pip install -e '.[live,ibkr]'
# V0 on recordings
python -m cda_rsi.live.shadow_run register --window v0-btc-1 --stage V0 --feed binance:BTCUSDT \
  --tick 0.01 --size-per-contract 0.0001 --baseline-qty 0.001 --max-position 0.01 \
  --hours 24 --start-utc 2026-12-01T00:00:00Z \
  --candidate a=CK:policy_0:0.004
python -m cda_rsi.live.shadow_run run --window v0-btc-1 --replay data/recordings --out runs/p6
# V1 on the live feed (same command with --live, after registering a V1 window)
# V2 on the paper account, IB Gateway running on port 4002
python -m cda_rsi.live.paper_check --contract '{"secType":"FUT","symbol":"MES","exchange":"CME","lastTradeDateOrContractMonth":"202603"}' --price 5000
```

Commit the registry file before the window starts: that commit is the pre-registration.

## The Phase 5c overlay

`shadow_run register --overlay NAME=phi.json` runs candidate NAME with the Phase 5c risk and
execution overlay (`cda_rsi/execution/overlay.py`, [phase5c.md](phase5c.md)): its action passes
through φ before the adapter decodes it, as in the evaluator's seat. φ is written into the
window's registration, so it is fixed with the candidate.

## Market states and live feedback (Phase 6b)

The report splits every lane's return by market state (quiet or volatile, tight or wide,
reverting or trending; `live/states.py`, blocks of `--state-block-s` seconds, 300 by default) and
keeps each state's time intervals. After a V1 window is scored, Phase 6b turns the states where
live falls short of simulation into training regimes for Phase 2 ([phase6b.md](phase6b.md)).
Registration refuses a candidate trained on a window's feedback in that window, or in one that
overlaps it on the same feed.

## Known limits

- The adapter holds `time_left` constant; agents trained with long episodes see a mid-episode
  value. Training with randomised episode lengths would remove the gap.
- The conservative fill model assumes the whole visible size ahead of an order was there when it
  was placed, and cancellations ahead never help it. It is pessimistic by design.
- Latency is a setting until V2 measures it.
