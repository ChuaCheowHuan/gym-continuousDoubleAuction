# Phase 1a: the order book, sequential engine (2026-12-21)

Phase 1 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md), first half. Marks: (measured) = from a run on 2026-12-21.

## What exists

`envs/orderbook/orderbook.py`, the counterpart of gym-CDA's `envs/orderbook/orderbook.py`, as pure functions on a fixed-size array book:

| gym-CDA | JAX |
| --- | --- |
| `process_order` (limit and market), `process_order_list`, `allocate` | `process_order`: best price first and oldest first, FIFO or pro rata, a market remainder lapses, a limit remainder rests behind the orders at its price |
| `cancel_order` | `cancel_order`: the clock advances whether or not the order exists |
| `modify_order` | `modify_order`: in place (same price, size not raised, queue place and time stamp kept) or removed and reprocessed as a limit order under the same id |
| the trees' best-price-first order, used by `order_slot` | `own_priority`: an owner's resting orders, best price first, oldest first |
| `time`, `next_order_id`, the trade records | `clock`, `next_oid`, `Fills` (price, quantity, counter party and its order id, its remaining size, the priority rank) |

Not in this half: batch clearing (`clear_batch`, Phase 1b), the tape (Phase 3), and the multiple-orders-per-level flag, which is the trader's (Phase 2). Differences are in [parity_divergences.md](parity_divergences.md), entries 8 to 13.

## How it is checked

- **Against the live oracle.** 4 seeds x 2 rules, 500 operations each, a mix of limit and market orders, cancels (live and stale ids) and modifies (new price or same price): after every operation the fills, the remaining sizes, the init party, the time stamp, what rests, the book's clock and last order id equal gym-CDA's, and the resting books are equal at the end.
- **Against stored streams.** 4 streams of 150 operations (`test/golden/orderbook_streams.json`, generated from gym-CDA), replayed through the JAX book without gym-CDA, and each stream regenerated and compared in the other direction. The streams contain trades from limit, market and modify operations, resting modifies and live cancels.
- **Specific rules**, each against gym-CDA: a market remainder lapses; a modify that lowers the size keeps its place and time stamp; one that raises it goes to the back; one across the spread trades and keeps its id and takes no new one; a cancel or modify of a missing order still advances the clock; a full side drops and counts; the own-order ranking equals gym-CDA's tree order; the book runs under `jit` and `vmap`.
- **The tests can fail.** Planting a bug in the book, one at a time, each made the random-stream test fail: an in-place modify treated as a reprocess, an in-place modify that resets its time stamp, a cancel that does not advance the clock, a modify of a missing order that does not, and a reprocessed modify that takes a new id (measured, 5 of 5).

448 tests in the package now, all passing.
