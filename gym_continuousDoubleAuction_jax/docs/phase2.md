# Phase 2a: the account ledger (2026-12-21)

Phase 2 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md), first half. Marks: (measured) = from a run on 2026-12-21.

## What exists

`envs/account/` mirrors gym-CDA's three files, on arrays with one entry per account and every money field in `int64` units ([money.py](../envs/account/money.py)):

| gym-CDA | JAX |
| --- | --- |
| `account.py`: `process_acc` and the position transitions | `account.py`: `book_trade`, which opens, adds to, reduces, closes or flips a position, and charges the fee |
| `account.py`: `order_in_book_passive_party`, `cancel_cash_transfer` (in `cash_processor.py`) | `escrow`, `release` |
| `cash_processor.py` | `cash_processor.py`: the escrow, release, size-increase, size-decrease and size-zero transfers |
| `calculate.py`: `cal_nav`, `mark_to_mkt`, `update_peak` | `calculate.py` and `mark_to_mkt`, `update_peak` |
| `reset_acc`, `clear_step_counters` | `reset`, `clear_step_counters` |
| `validate_fee_rates` | `money.validate_fee_rates`, called at config load |

Not in 2a: the trader (order approval, self-match prevention, batch settlement), which is 2b, and the liquidation counters (Phase 3). Differences are entries 18 to 20 of [parity_divergences.md](parity_divergences.md).

## How it is checked

- **Against gym-CDA's `Account`.** A real gym-CDA book produces the fills. For 15 seeded streams of 160 steps (2,400 steps) (limit and market orders, cancels, marks at a moving price, step ends), each fill, escrow, release and mark goes to a gym-CDA `Account` per owner and to the JAX `Accounts`, and after every step 15 fields are equal to the unit: cash, cash on hold, position value, cost basis, net position, fees paid, NAV, previous NAV, total profit, peak NAV, and the five per-step counters. `entry_vwap` and `realised_pnl` are held to a bound (entry 18). The streams include maker rebates and run under FIFO and pro rata.
- **Conservation.** With every account marked at one price, `sum(NAV) + sum(fees)` equals the starting cash and the positions sum to zero.
- **The half-tick fee** is pinned to round half to even, against gym-CDA's exact `Decimal` fee, over 9 price and rate pairs.
- **Fee schedules** are refused exactly when gym-CDA refuses them, over 16 cases.
- **The tests can fail.** A bug planted in the ledger, one at a time, failed the tests each time (10 of 10): a cover that pays nothing back, a flip that does not open the remainder, a resting party paid once not twice, a short valued like a long, maker and taker fees swapped, a partial close that keeps the basis, a fee not charged, an escrow not released, a peak never raised, and a fee rounded down.

The package has 535 tests, all passing.
