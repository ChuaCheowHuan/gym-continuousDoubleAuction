# 4. Accounting

Cash, positions and net asset value (NAV). The code is [`envs/account/`](../gym_continuousDoubleAuction_jax/envs/account/) (the ledger), [`trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py) (the cash check and settling) and [`liquidation_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/liquidation_helper.py).

## 1. What is tracked

`Accounts` holds one entry per trader, agents first and background traders after them.

| Field | Meaning |
| --- | --- |
| `cash` | free cash |
| `cash_on_hold` | cash put aside (escrow) for resting orders |
| `position_val` | what the open position is worth to its holder |
| `net_position` | contracts held; negative is short |
| `cost_basis` | the exact sum of the trade values that built the position |
| `entry_vwap` | average price paid for the open position |
| `realised_pnl`, `fees_paid` | profit from closing trades, and fees paid |
| `nav` | `cash + cash_on_hold + position_val` |
| `prev_nav`, `init_nav`, `max_nav` | NAV at the previous mark, at the start, and its peak |

**Money is integers**: `int64` counts of 10^-8 of a tick-contract ([`money.py`](../gym_continuousDoubleAuction_jax/envs/account/money.py)). Prices are whole ticks and quantities whole contracts, so a trade value and a fee are integer products with no rounding. Rewards are floats, because they are a learning signal and not money.

So one identity holds to the unit after every step:

```text
nav_residual = sum(nav) + sum(fees_paid) - sum(init_cash) = 0
```

Training stops on any other value ([`nav_audit.py`](../gym_continuousDoubleAuction_jax/train/callbk/nav_audit.py)). There is no tolerance to tune: a residual is a bug.

## 2. Escrow

```mermaid
flowchart LR
    CASH["cash"] -->|"an order rests"| HOLD["cash_on_hold"]
    HOLD -->|"it is cancelled"| CASH
    HOLD -->|"it is filled"| POS["position_val"]
    CASH -->|"an order trades at once"| POS
    POS -->|"the position closes"| CASH
```

NAV is the sum of the three boxes. No arrow changes it: placing and cancelling only move money.

Sells put cash aside just as buys do, so a short is backed by cash. At the default `initial_margin` of 1.0 every position is fully paid and nobody has leverage. Below 1.0 the exchange lends the rest (section 8.1).

Example: A bids 2 at 100, and B sells 1 at 100.

| Stage | A's cash | On hold | Position value | NAV change |
| --- | --- | --- | --- | --- |
| Bid placed | -200 | +200 | 0 | 0 |
| 1 filled | -200 | +100 | +100 | 0 |

## 3. The cash check

`order_approved` decides whether an order may enter.

```mermaid
flowchart TD
    A["Order"] --> B{"NAV above 0, and not<br/>being liquidated?"}
    B -->|no| X["Rejected"]
    B -->|yes| C{"A cancel, or does it<br/>only close a position?"}
    C -->|"a cancel, or closes<br/>without a loss to pay"| OK["Accepted"]
    C -->|no| D["Needed: value of the opening part,<br/>its largest possible fee,<br/>and any loss realised by covering a short"]
    D --> E{"Cash available covers it?"}
    E -->|yes| OK
    E -->|no| X
```

**Only the part that adds risk needs cash.** With a position of +10, selling 20 closes 10 and opens 10 short, so only 10 need backing. Closing never needs capital, except as below.

**Cash available** is free cash, plus:

- the escrow of an order that this one replaces;
- the escrow of resting orders that could only close the position, up to its size. Free cash may therefore go below zero by that amount while both rest, but `cash + cash_on_hold` never does.

minus what is already promised: the maker fees that resting orders will owe, and the loss that a resting bid would realise by covering a short.

**A market order is priced level by level.** It is charged the price of each level it would reach, skipping the trader's own orders. If the other side is empty, the last trade price is used.

**Covering a losing short can cost cash.** A short is worth `2 x cost_basis - |position| x price`, which is negative once the price has more than doubled. Closing it then takes cash, so the order must have it. A trader who cannot pay is closed out by liquidation instead.

In batch mode the check runs when the order is queued and again at the clearing price.

**A refused order costs nothing and is counted** (`num_rejected_step`). So is a modify or cancel that names no order (`num_unmatched_step`); the agent sees that one in its next observation ([05](05_observation_space.md) §1). Both are reported per training iteration ([11](11_logging_and_observability.md)).

## 4. How a fill changes a position

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Flat
    Flat --> Long: buy
    Flat --> Short: sell
    Long --> Long: buy more, or sell part
    Long --> Flat: sell all
    Long --> Short: sell more than held (flip)
    Short --> Short: sell more, or buy back part
    Short --> Flat: buy back all
    Short --> Long: buy more than owed (flip)
```

| Change | What is booked |
| --- | --- |
| Open or increase | the trade value joins the position and its cost basis |
| Decrease | profit on the closed part is realised and its capital released |
| Close | everything is realised; position and value go to zero |
| Flip | the old position closes and a new one opens, in the same fill |

Selling 2 with a position of +1 is a flip: the first contract releases capital and the second uses it, and NAV does not move.

## 5. Mark to market

Once per step, after all orders, every account is valued at the mark price: the midpoint of a two-sided book, else the last trade, else the one quote there is. `mark_price_source: "last"` uses the last trade instead of the midpoint. If there is no price at all, the accounts stay as they were.

```python
mkt_val = abs(net_position) * mark
position_val = mkt_val  # long
position_val = 2 * cost_basis - mkt_val  # short
nav = cash + cash_on_hold + position_val
max_nav = max(max_nav, nav)  # after liquidations
```

A long of 1 at 100 gains 10 when the mark is 110; a short loses 10.

Two effects matter elsewhere:

- `max_nav` only rises during an episode, which shapes the drawdown term of the reward ([07](07_reward_function.md)).
- **A thin book moves the mark.** One small order can revalue everybody. Self-match prevention stops a trader from printing against itself, but two traders can still do it ([13](13_perspective_financial_trader.md) §3).

## 6. What the identity covers

Conservation holds through fills, flips, fees, liquidations, the terminal valuation and leverage, because every credit is a debit of the same integer. Background traders are accounts too, so it holds with them switched on.

## 7. Risk controls

| Present | Absent |
| --- | --- |
| No new orders once NAV is 0 or less | A limit on total exposure across traders |
| Cash check on the part of an order that adds risk | Borrow limits and borrow costs for shorts |
| Full collateral by default | Funding costs on positions |
| `position_limit` and `max_resting_orders`, off by default (below) | |
| Maintenance margin and liquidation | Loss limits, and a check on odd order sizes |

**Position limit.** With `position_limit` above 0, an order is refused when it and everything the trader already has resting on that side could take the position past the limit. A cancel is always allowed. The check is made when an order is placed. Forced deleveraging can later shrink a position while larger orders rest on the other side, and those can carry it past the limit; the next order then has to fit again.

**Order limit.** With `max_resting_orders` above 0, a trader that has that many orders resting on one side cannot add another there. A new limit order is refused even if it would trade in full. Replacing the order at the same price, modifying, cancelling and market orders still work. The background traders are not covered. It keeps the fixed-size book from filling: 8 agents with 7 orders each need 56 of the 64 slots a side.

A bankrupt agent is terminated on that step and its orders are pulled.

## 8. Maintenance margin and liquidation

Set by `liquidation`, `maintenance_margin` and `liquidation_horizon` ([18](18_configuration.md) §3.0.3).

Without it, a bankrupt trader's short would stay open and keep losing, and other agents would book gains that nobody can pay. So a position is closed while its collateral still covers the cost.

### 8.1 The trigger

After every mark, a trader is liquidated when

```text
nav <= maintenance_margin x |net_position| x mark
```

With full collateral only a short can get there: at the default margin of 0.3, after the price rises 54% from the entry of an all-in short.

**Leverage.** With `initial_margin` of `k` below 1.0, a trader posts `k` of a position's value and borrows the rest. A long can then be liquidated too, after a fall of about `k - maintenance_margin`: 5% when `k` is 0.1 and the margin 0.05. Fees are still charged on the full value.

### 8.2 The close-out

```mermaid
flowchart TD
    A["Accounts marked"] --> B{"Anybody at or below<br/>the margin?"}
    B -->|no| Z["Done"]
    B -->|yes| W["Take the most distressed"]
    W --> MC["Cancel all of its resting orders"]
    MC --> G{"Mode"}
    G -->|market_adl| BK["Trade the whole position in the book,<br/>no worse than the bankruptcy price"]
    G -->|gradual_adl| FR["Freeze the account; trade one slice<br/>now and one on each later step"]
    BK --> R{"Anything left?"}
    R -->|yes| ADL["Auto-deleveraging: hand it to traders<br/>on the other side, at the mark"]
    R -->|no| RM["Mark again"]
    ADL --> RM
    FR --> RM
    RM --> B
```

- **The bankruptcy price** is the worst price at which NAV stays at or above zero after the taker fee. If NAV is already 0 or less, only the best opposite price is used and the rest goes to auto-deleveraging.
- **Auto-deleveraging (ADL)** gives the remaining contracts to traders with the opposite position, in proportion to their size. It happens at the mark, so nobody's NAV changes. It is a transfer, so it is not printed and pays no fee.
- **One liquidation can cause another**, because a forced trade moves the mark. The loop repeats until nobody is below the margin.
- Afterwards the trader is flat. With NAV above 0 it plays on; otherwise it is terminated. There is no insurance fund: a shortfall stays on the account as a negative NAV.

### 8.3 What the rest of the environment sees

- The cost is in the same step's reward. The penalty for trading does not count forced trades.
- The info record has `num_liquidations_step`, `liquidated_book_qty_step`, `liquidated_adl_qty_step`, and `adl_qty_step` for the traders that ADL used.
- `liquidation: "off"` turns all of this off.

### 8.4 Worked example

Four traders have 10,000 each. A is short 90 from 100. The best bid is 1 at 170 and the best offer is 50 at 180, so the mark is 175.

| | |
| --- | --- |
| A's NAV | 10,000 - 90 x 75 = **3,250** |
| Required | 0.3 x 90 x 175 = 4,725, so A is liquidated |
| Bankruptcy price | 175 + 3,250 / 90 = 211.1, so **211** |
| In the book | buys **50 at 180** |
| By ADL | the other **40**, from B at 175 |
| A afterwards | flat, NAV 3,250 - 50 x 5 = **3,000** |
| Sum of NAVs | 40,000, unchanged |

### 8.5 Gradual liquidation

`gradual_adl` spreads the close over at most `liquidation_horizon` steps (10), so the book can refill.

1. The orders are pulled and the account is frozen: it can only pass, and its action mask says so.
2. Each step closes `ceil(remaining / steps left)` in the book, within that step's bankruptcy price. What does not trade joins the later slices.
3. The last step hands whatever is left to ADL.
4. If NAV reaches zero on the way, everything left is closed at once.

A started liquidation always finishes. A horizon of 1 is the same as `market_adl`.

The trade-off, measured under random play on the RLlib version ([17](17_changelog.md) §57): the share closed by ADL fell from 88% to 48% with a horizon of 10 and to 13% with 30, but the trader's own loss between trigger and flat grew from 1.9 thousand to 40 and 56 thousand.

## 9. Exchange fees

`maker_fee_bps` and `taker_fee_bps` charge every fill in basis points of its value. Both are 0 by default ([18](18_configuration.md) §3.0.4).

- **Who pays.** The order that arrives is the taker; the one that was resting is the maker. A negative maker fee is a rebate. A batch has no true taker, so when two orders of one batch meet, the buyer is the taker if the clearing price is above the earlier midpoint, the seller if it is below, and otherwise the side it was last time.
- **How.** The fee comes out of `cash` when the fill is booked, so it reaches NAV and the reward like any other loss.
- **Where it goes.** To `fees_paid`, which the conservation identity counts.
- **What is free.** ADL transfers. A forced trade in the book does pay, and the bankruptcy price allows for it.
- **Limits.** The taker fee is 0 or more, and maker plus taker must be 0 or more, or two agents could create money by trading with each other. Each is at most 1,000 basis points either way. A bad pair is refused when the exchange is built, including any pair that `market_variety` could draw.

The trading penalty in the reward is separate. It teaches in reward units; a fee is real money in the ledger. Compare runs with and without fees before drawing conclusions.
