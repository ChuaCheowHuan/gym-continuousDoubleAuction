# 3. Matching Engine

Order book mechanics: the book as arrays, how an order reaches it, priority, modification,
batch clearing, and what the engine guarantees.

Related: [02_architecture.md](02_architecture.md) §2.3 (where the book sits in the state),
[04_accounting.md](04_accounting.md) (what happens to cash when a fill occurs),
[10_testing.md](10_testing.md) (the tests that pin this behaviour down). The RLlib implementation's
version, built from `dyn4mik3/OrderBook`'s sorted trees and linked lists, is
[deprecated/docs/03_matching_engine.md](../deprecated/docs/03_matching_engine.md).

The code is [`envs/orderbook/orderbook.py`](../gym_continuousDoubleAuction_jax/envs/orderbook/orderbook.py)
(the book) and [`envs/agent/trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py)
(what a trader may send, and settling its fills). The JAX book reproduces the RLlib book operation
by operation; `test_orderbook.py` plays random streams of all four operations through both and
compares them. Every difference is an entry of the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) (entries 8 to 28).

---

## 1. The book as arrays

| Field | Shape | Meaning |
|---|---|---|
| `price` | `int32 [2, C]` | the order's price in integer ticks; row 0 is the bids, row 1 the asks |
| `qty` | `int32 [2, C]` | contracts still resting; 0 is an empty slot |
| `time` | `int32 [2, C]` | the time stamp that decides priority within a price |
| `owner`, `oid` | `int32 [2, C]` | the trader, and the order id |
| `clock`, `next_oid` | scalars | the book's time, and the last order id taken |
| `overflow` | scalar | limit remainders dropped because their side was full |
| `batch_sign` | scalar | the direction of the last batch price move, for the tick rule |

`C` is `jax_exchange.book_capacity` (64 by default). Measured under random play over 1,024 markets
and 256 steps, the most orders resting on one side were 13 with 4 agents, 19 with 8 and 27 with 16,
and none was dropped at 64. The exchange refuses a capacity below 4 per agent plus the quotes the
background traders hold. A bigger capacity makes every step dearer, because every operation reads
the whole side.

Priority is not a pointer chain: it is computed from `price` and `time` when the book is read.
Every function returns a new book, so the engine runs under `jit` and `vmap`.

**Exact arithmetic.** Prices are integer ticks and quantities integer contracts, and money is
integer units of 10^-8 ([04](04_accounting.md)). Nothing drifts, so NAV conservation holds to the
unit.

## 2. Order processing

### 2.1 Limit and market orders

`process_order` advances the clock by one and takes a new order id. A **limit** order fills every
resting opposite order it crosses, best price first and oldest first within a price; what is left
rests behind the others at its price. A **market** order fills the same way with no limit, and what
is left lapses. A resting order keeps its place and its time stamp when it is partly filled.

A consequence other parts of the system rely on: **a resting book is never locked or crossed.** A
bid at or above the best ask fills on arrival, so a two-sided book always has
`best_ask - best_bid >= 1` tick. The `log1p_spread_ticks` observation feature relies on this
([05](05_observation_space.md)).

Under `matching_rule: "pro_rata"`, a price level that an order only partly takes is shared in
proportion to size: `floor(remaining x size / level size)` each, with the leftover contracts one
each to the oldest orders at that level. The rule can be fixed, or drawn per episode under
`market_variety` ([18](18_configuration.md) §3.5).

### 2.2 How an order reaches the book

```mermaid
flowchart TD
    A["place_order(me, type, side, size, price, slot)"] --> MM{"modify or cancel with no own<br/>order on that side?"}
    MM -->|"yes"| UM["unmatched += 1, nothing else"]
    MM -->|"no"| C{"order_approved?<br/>(a cancel is never cash-checked)"}
    C -->|"NAV <= 0, frozen by a liquidation,<br/>or the opening part exceeds free cash"| REJ["rejected += 1, nothing else"]
    C -->|"yes"| SMP["prevent_self_match:<br/>cancel own orders the new one would cross"]
    SMP --> E{"type"}

    E -->|"market"| M["process_order:<br/>sweep the opposite side"]
    E -->|"limit"| L{"already resting<br/>at this price?<br/>(allow_multiple_orders_per_level false)"}
    E -->|"modify"| MO["the own order order_slot names<br/>(0 = oldest, k = k-th from the touch)"]
    E -->|"cancel"| CA{"order_slot"}

    L -->|"no"| LP["process_order (limit):<br/>cross, then rest the remainder"]
    L -->|"yes"| MOD
    MO --> MOD["release the old order's escrow,<br/>modify_order"]
    CA -->|"0"| CXA["cancel every own order on that side,<br/>release their escrow"]
    CA -->|"k"| CX["cancel the k-th own order from the touch,<br/>release its escrow"]

    M --> F["fills"]
    LP --> F
    MOD --> F
    F --> P["book both parties of every fill"]
    P --> R["escrow whatever still rests"]
```

Each box is a pure function, and each branch is chosen with `jnp.where` or `jax.lax.cond`, so a
trader that is rejected or unmatched still runs through the same compiled program. Under
`step_clearing: "batch"` the market and limit orders are queued instead (`place_order_batched`, the
same checks), and clear together at one price after every trader has acted (§5). Cancels and the
cash check run as above.

### 2.3 Queue position

| Amendment | Queue priority |
|---|---|
| Quantity **decreases** at the same price | **Kept**: changed in place, the time stamp unchanged |
| Quantity **increases**, or the price moves | **Lost**: the order is removed and processed again as a limit order under the same id, so it may trade, and what is left rests at the back of its level |

This is the real exchange rule, and the most important microstructure detail for a market-making
strategy. `test_orderbook.py` pins both halves.

### 2.4 Fills

Every operation returns its fills against the opposite side, slot by slot: the quantity, the
resting order's price, the counter party, its order id, and what it still holds. With the trader
who sent the order, that is both parties of every trade, which is what lets the accounting debit
both sides and tell aggressive from passive execution ([04](04_accounting.md),
[07](07_reward_function.md)). The step's fills go onto the tape
([`tape.py`](../gym_continuousDoubleAuction_jax/envs/exchg/tape.py)), a fixed buffer read by the
mark, the last price and the trade-flow features.

### 2.5 Order ids and the clock

Every `process_order` takes a new order id. A modify keeps its id. The clock advances by one on
every operation, a cancel of a missing order included, as in the RLlib book, so time stamps agree
between the two.

### 2.6 What is not modelled

| Missing | Consequence |
|---|---|
| **Time in force, other order types** | No IOC, FOK, post-only, stop or hidden orders |
| **A latency model** | The arrival order is a uniform random permutation each step ([02](02_architecture.md) §2.4) |
| **Circuit breakers, halts** | None. A sweep of a thin book can move the price arbitrarily far |
| **Several orders at one price** | By default a trader holds one resting order per (side, price), and a second limit there replaces the first. `allow_multiple_orders_per_level: true` lets it rest beside the first |

Self-match prevention is in: an order first cancels its sender's own resting orders that it would
cross ([`trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py) `prevent_self_match`).

## 3. Order modification

A modification goes back through the matching engine, and the trader's balances follow from the
result, so a modified order can never leave the book crossed and a fill during a modification is
settled like any other.

```mermaid
flowchart TD
    A["modify_order(side, oid, price, qty)"] --> B{"same price and<br/>size not raised?"}
    B -->|"yes"| IP["change in place<br/>priority KEPT"]
    B -->|"no"| RE["remove, process again as a limit<br/>under the same id"]
    RE --> D{"does the new price cross<br/>the opposite side?"}
    D -->|"yes"| F["fills at once, the remainder rests<br/>priority LOST"]
    D -->|"no"| G["rests at the back of the new level<br/>priority LOST"]
```

The trader's side is undo, process, resolve: release the escrow of the old order, run
`modify_order`, then book the fills and escrow what rests. Starting from $10,000 cash, no position,
a bid of 10 @ 90 ($9,100 cash, $900 on hold) and a resting ask at 100:

| # | Modification | Handling | Result |
|---|---|---|---|
| 1 | 10 @ 110: the price crosses | Again as a limit | Release $900, buy 10 @ 100 for $1,000. **$9,000 cash, $0 hold, +10 position** |
| 2 | 10 @ 95: the price moves, no cross | Again as a limit | Release $900, post 10 @ 95, $950 on hold. **$9,050 cash, $950 hold, 0 position** |
| 3 | 15 @ 90: the size rises | Again as a limit | Release $900, post 15 @ 90, $1,350 on hold. **$8,650 cash, $1,350 hold, 0 position** |
| 4 | 5 @ 90: the size falls, same price | **In place** | Move $450 from hold to cash. **$9,550 cash, $450 hold, 0 position**, priority kept |
| 5 | 15 @ 110: cross and a larger size | Again as a limit | Release $900, buy 10 @ 100 for $1,000, rest 5 @ 110, $550 on hold. **$8,450 cash, $550 hold, +10 position** |
| 6 | 5 @ 110: cross and a smaller size | Again as a limit | Release $900, buy 5 @ 100 for $500, nothing rests. **$9,500 cash, $0 hold, +5 position** |

(Fees are left out to keep the numbers round. The walkthrough is the RLlib implementation's
`test_modify_order.py`; `test_place_order.py` plays random streams that reach every one of these
paths, refusals, missed modifies, cancels and modifies that rest, through the JAX trader and the
RLlib one, and compares them.)

**Which order an action addresses.** `modify` and `cancel` name an own order by `order_slot`: 0 is
the oldest on that side (for a cancel, every order on it), and `k` the k-th from the touch. A
`limit` at a price where the trader already rests replaces that order, unless
`allow_multiple_orders_per_level` is true ([06](06_action_space.md)).

## 4. Known invariants

Asserted by the test suite; a change to this layer keeps them:

1. `best_bid < best_ask` for any two-sided resting book, after a modification too.
2. A side never holds more than `C` orders; a remainder with no free slot is counted in
   `overflow`, and the exchange's capacity counters report it ([11](11_logging_and_observability.md)).
3. Order ids are unique and increasing; the clock advances on every operation.
4. A market order against an empty book fills nothing.
5. A quantity of 0 or less changes nothing (a modify still advances the clock). The RLlib book
   raises a `ValueError` here; a jitted function cannot raise, so the exchange masks a zero-size
   order before it reaches the book (register entry 8).

## 5. Batch clearing

Under `step_clearing: "batch"`, the step's market and limit orders are queued
(`queue_order`, `queue_modify` into a `Batch` of fixed capacity), then `clear_batch` clears them
against the book at **one uniform price**:

1. The price maximises the executable volume, then minimises the leftover imbalance, then lies
   nearest the reference price, then is the lowest.
2. Every order strictly better than that price fills in full. The marginal level is rationed,
   resting orders first, under the matching rule.
3. An order whose owner cannot pay at the clearing price sits out, and the auction runs again
   without it.
4. A leftover limit order rests at its own limit; a leftover market order lapses.

A midpoint can be half a tick, so a batch prices its auction and trades in half-ticks (`price2`,
twice the tick count), and money multiplies by half the unit, exactly (register entry 14). An order
that finds the queue full is dropped and counted in `Batch.dropped` (entry 16).
`test_orderbook_batch.py` compares 240 scenarios against the RLlib book, 10 of which clear at a half
tick.
