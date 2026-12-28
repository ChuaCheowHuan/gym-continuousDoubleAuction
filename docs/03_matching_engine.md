# 3. Matching engine

How orders rest, match, change and clear. The code is [`orderbook.py`](../gym_continuousDoubleAuction_jax/envs/orderbook/orderbook.py) (the book) and [`trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py) (what a trader may send, and how its fills settle). What fills do to cash is in [04](04_accounting.md).

## 1. The book as arrays

| Field | Shape | Meaning |
| --- | --- | --- |
| `price` | `int32 [2, C]` | price in ticks; row 0 is bids, row 1 is asks |
| `qty` | `int32 [2, C]` | contracts still resting; 0 is an empty slot |
| `time` | `int32 [2, C]` | time stamp, which decides priority at one price |
| `owner`, `oid` | `int32 [2, C]` | the trader and the order number |
| `clock`, `next_oid` | scalars | the book's time and the last order number used |
| `overflow` | scalar | limit orders dropped because their side was full |
| `batch_sign` | scalar | direction of the last batch price move |

`C` is `jax_exchange.book_capacity`, 64 by default. Under random play the most orders seen on one side were 13 with 4 agents, 19 with 8 and 27 with 16. Trained agents rest far more: eight of them filled 192 slots. `max_resting_orders` ([04](04_accounting.md) §7) bounds it. A capacity below 4 per agent plus the background quotes is refused. A larger one slows every step, because each operation reads the whole side.

Priority is computed from `price` and `time` whenever the book is read. Prices, quantities and money are all integers, so nothing drifts.

## 2. Order processing

### 2.1 Limit and market orders

A **limit** order fills every opposite order it crosses, best price first and oldest first at one price. What is left rests behind the others at its price. A **market** order fills the same way without a limit, and what is left is dropped. An order that is partly filled keeps its place.

So **a resting book is never crossed**: a two-sided book always has a spread of at least one tick, which the observation relies on ([05](05_observation_space.md)).

With `matching_rule: "pro_rata"`, a price that is only partly taken is shared by size: each order gets `floor(taken x its size / level size)`, and the contracts left over go one each to the oldest. The rule is fixed for a run, or drawn per episode by `market_variety` ([18](18_configuration.md) §3.5).

### 2.2 How an order reaches the book

```mermaid
flowchart TD
    A["Trader's order"] --> MM{"Modify or cancel with<br/>no own order on that side?"}
    MM -->|yes| UM["Counted as unmatched;<br/>nothing happens"]
    MM -->|no| C{"Passes the cash check?<br/>(a cancel always does)"}
    C -->|no| REJ["Counted as rejected;<br/>nothing happens"]
    C -->|yes| SMP["Own orders it would trade with<br/>are cancelled first"]
    SMP --> E{"Type"}
    E -->|market| M["Sweep the other side"]
    E -->|limit| L{"Own order already<br/>at this price?"}
    L -->|no| LP["Cross, then rest"]
    L -->|yes| MOD
    E -->|modify| MOD["Release the old escrow,<br/>change the order"]
    E -->|cancel| CX["Remove one order, or all<br/>on that side; release escrow"]
    M --> F["Settle both sides<br/>of every fill"]
    LP --> F
    MOD --> F
    F --> R["Put aside cash for<br/>whatever still rests"]
```

By default a trader has at most one order per side and price, so a second limit there replaces the first. `allow_multiple_orders_per_level: true` lets both rest.

The cash check is in [04](04_accounting.md) §3. In batch mode the same checks run, and market and limit orders then wait in a queue (section 5).

### 2.3 Queue position

| Change | Place in the queue |
| --- | --- |
| Smaller quantity, same price | **kept** |
| Larger quantity, or another price | **lost**: the order is removed and enters again under the same number, so it may trade |

This is the real exchange rule, and the detail that matters most to a market maker.

### 2.4 Fills

Each operation returns its fills: quantity, price, the other trader, its order number and what it still holds. That identifies both sides, so both accounts settle and passive fills can be told from aggressive ones. The fills also go on the tape, which feeds the mark price and the trade-flow features.

### 2.5 Order numbers and the clock

Every new order takes a new number; a modified order keeps its own. The clock moves by one on every operation, even a cancel that finds nothing.

### 2.6 What is not modelled

| Missing | Consequence |
| --- | --- |
| Other order types | no IOC, FOK, post-only, stop or hidden orders |
| Latency | arrival order is random each step |
| Circuit breakers | an order that sweeps a thin book can move the price any distance |

## 3. Changing an order

A change releases the old order's cash, runs through the matching engine, then settles any fills and puts cash aside for what rests.

```mermaid
flowchart TD
    A["Modify: new price, new size"] --> B{"Same price and<br/>not larger?"}
    B -->|yes| IP["Changed in place;<br/>keeps its priority"]
    B -->|no| RE["Removed, then entered<br/>again as a limit order"]
    RE --> D{"Does it cross?"}
    D -->|yes| F["Trades at once;<br/>the rest waits at the back"]
    D -->|no| G["Waits at the back<br/>of its new price"]
```

Example: a trader has $10,000, no position, and a bid for 10 at 90, so $9,100 is free and $900 is on hold. Another trader offers 10 at 100. Fees are left out.

| Change to | What happens | Free | On hold | Position |
| --- | --- | --- | --- | --- |
| 10 at 110 | crosses: buys 10 at 100 | $9,000 | $0 | +10 |
| 10 at 95 | rests at 95 | $9,050 | $950 | 0 |
| 15 at 90 | rests, priority lost | $8,650 | $1,350 | 0 |
| 5 at 90 | shrinks in place, priority kept | $9,550 | $450 | 0 |
| 15 at 110 | buys 10 at 100, rests 5 at 110 | $8,450 | $550 | +10 |
| 5 at 110 | buys 5 at 100 | $9,500 | $0 | +5 |

A modify or cancel names the order by `order_slot`: 0 is the trader's oldest on that side (for a cancel, all of them), and `k` is the k-th from the best price ([06](06_action_space.md)).

## 4. What always holds

The tests check these; a change to this layer must keep them.

1. The best bid is below the best ask, also after a modification.
2. A side never holds more than `C` orders, and a dropped one is counted.
3. Order numbers are unique and increase; the clock advances on every operation.
4. A market order against an empty book fills nothing.
5. A quantity of 0 or less changes nothing except the clock.

## 5. Batch clearing

With `step_clearing: "batch"`, the step's market and limit orders are collected and then clear together at **one price**.

```mermaid
flowchart TD
    Q["Queue the step's orders"] --> P["Choose the price"]
    P --> A{"Can every buyer and<br/>seller pay at it?"}
    A -->|no| X["Leave those orders out"] --> P
    A -->|yes| F["Fill every order<br/>better than the price"]
    F --> S["Share what is left at the price:<br/>resting orders first"]
    S --> R["Unfilled limits rest;<br/>unfilled market orders lapse"]
```

The price is the one that trades the most volume, then leaves the smallest imbalance, then lies nearest the reference price, then is the lowest. It can fall on half a tick; the code works in half ticks, so this is exact. An order that finds the queue full is dropped and counted.
