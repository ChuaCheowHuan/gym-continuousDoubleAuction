# Phase 1: the order book (2026-12-21)

Phase 1 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md): 1a, the sequential engine, then 1b, batch clearing (below). Marks: (measured) = from a run on 2026-12-21.

## What exists

`envs/orderbook/orderbook.py`, the counterpart of gym-CDA's `envs/orderbook/orderbook.py`, as pure functions on a fixed-size array book:

| gym-CDA | JAX |
| --- | --- |
| `process_order` (limit and market), `process_order_list`, `allocate` | `process_order`: best price first and oldest first, FIFO or pro rata, a market remainder lapses, a limit remainder rests behind the orders at its price |
| `cancel_order` | `cancel_order`: the clock advances whether or not the order exists |
| `modify_order` | `modify_order`: in place (same price, size not raised, queue place and time stamp kept) or removed and reprocessed as a limit order under the same id |
| the trees' best-price-first order, used by `order_slot` | `own_priority`: an owner's resting orders, best price first, oldest first |
| `time`, `next_order_id`, the trade records | `clock`, `next_oid`, `Fills` (price, quantity, counter party and its order id, its remaining size, the priority rank) |

Not in 1a: batch clearing (below), the tape (Phase 3), and the multiple-orders-per-level flag, which is the trader's (Phase 2). Differences are in [parity_divergences.md](parity_divergences.md), entries 8 to 17.

## How it is checked

- **Against the live oracle.** 4 seeds x 2 rules, 500 operations each, a mix of limit and market orders, cancels (live and stale ids) and modifies (new price or same price): after every operation the fills, the remaining sizes, the init party, the time stamp, what rests, the book's clock and last order id equal gym-CDA's, and the resting books are equal at the end.
- **Against stored streams.** 4 streams of 150 operations (`test/golden/orderbook_streams.json`, generated from gym-CDA), replayed through the JAX book without gym-CDA, and each stream regenerated and compared in the other direction. The streams contain trades from limit, market and modify operations, resting modifies and live cancels.
- **Specific rules**, each against gym-CDA: a market remainder lapses; a modify that lowers the size keeps its place and time stamp; one that raises it goes to the back; one across the spread trades and keeps its id and takes no new one; a cancel or modify of a missing order still advances the clock; a full side drops and counts; the own-order ranking equals gym-CDA's tree order; the book runs under `jit` and `vmap`.
- **The tests can fail.** Planting a bug in the book, one at a time, each made the random-stream test fail: an in-place modify treated as a reprocess, an in-place modify that resets its time stamp, a cancel that does not advance the clock, a modify of a missing order that does not, and a reprocessed modify that takes a new id (measured, 5 of 5).


## Phase 1b: batch clearing

`queue_order`, `queue_modify` and `clear_batch`, over a `Batch` queue, are gym-CDA's `begin_batch`, queued `process_order` and `modify_order`, and `clear_batch`:

- **Queueing.** A new order takes the clock and the next id as in the sequential book and waits. A modify that keeps the price and does not raise the size is applied in place; any other leaves the book and re-enters the queue under the same id.
- **The auction.** The price maximises executable volume, then minimises the leftover imbalance, then lies nearest the reference price, then is the lowest. Candidates are every resting price, every queued limit and the reference. Prices are half-ticks inside the auction, because the reference is a midpoint.
- **Affordability.** Once a price is chosen, every order that would trade at it is asked whether its owner can pay; one that cannot sits out and the auction runs again, until everyone left can (a `while_loop`). A queued order that sits out lapses; a resting one stays where it is.
- **Allocation.** Strictly better limits and market orders fill first, most aggressive first and oldest first; the marginal level is rationed, resting orders before queued ones, under FIFO or pro rata.
- **Trades.** The two fill lists are paired in order. A trade between a queued order and a resting one belongs to the queued one; between two queued orders the tick rule names the init party (the buyer if the price is above the reference, the seller if below, the last direction if equal).
- **Leftovers.** A queued limit order rests at its limit, in queue order; after anyone sat out, one that would now cross what rests lapses.

### How 1b is checked

- **Against the live oracle:** 4 settings (FIFO and pro rata, with and without an affordability rule) x 60 seeded batches each, 240 in all, each compared with a real gym-CDA `clear_batch`: every trade, what rests, who sat out, the clock, the last order id, the tick-rule state and the final book. 210 of them traded, 166 had a trade between two queued orders, 82 turned an order away, and 10 cleared at a half tick (measured).
- **Against stored auctions:** 40 scenarios (`test/golden/batch_scenarios.json`, 94 trades) replayed through the JAX book without gym-CDA, and regenerated and compared in the other direction.
- **The tests can fail.** A bug planted in the auction, one at a time, failed the oracle test each time (8 of 8): resting asks never sitting out, no reference tie-break, queued orders allocated before resting ones at the margin, pro rata ignored at the margin, no crossed-book check after a sit-out, the tick rule inverted, no clock tick on a trade, and strict fills ordered by time only.

The package has 494 tests, all passing.
