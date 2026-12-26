# 7. Reward function

What an agent is paid each step. The code is [`reward_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/reward_helper.py); the six weights are config keys ([18](18_configuration.md) §3.2).

## 1. In one sentence

The reward is the change in the agent's net asset value (NAV), as a fraction of its starting cash, with five small adjustments that teach habits.

| Aim | Term |
| --- | --- |
| Make money | `nav_term` |
| Do not send orders without a reason | `order_penalty` |
| Do not trade without a reason | `trade_penalty` |
| Do not fall far below the best NAV so far | `drawdown_penalty` |
| Offer prices for others to trade on | `passive_bonus` |
| Do not modify or cancel orders that do not exist | `dead_action_penalty`, off by default |

## 2. The formula

```mermaid
flowchart LR
    NAV["NAV change"] --> D1["divide by starting NAV"] --> T1["nav_term"]
    O["Order sent: 0 or 1"] --> T2["- order_penalty"]
    F["Number of fills"] --> T3["- trade_penalty"]
    DD["Change in distance<br/>from the peak NAV"] --> D2["divide by starting NAV"] --> T4["- drawdown_penalty"]
    PF["Passive fills"] --> T5["+ passive_bonus"]
    X["Missed modify or cancel"] --> T6["- dead_action_penalty"]
    T1 --> R(("reward"))
    T2 --> R
    T3 --> R
    T4 --> R
    T5 --> R
    T6 --> R
```

```python
nav_change = (nav - prev_nav) / init_nav
nav_term   = nav_change * (loss_multiplier if nav_change < 0 else 1.0)

drawdown        = max(0, max_nav - nav)
drawdown_change = (drawdown - previous_drawdown) / init_nav

reward = (
    nav_term
    - order_penalty       * order_step_placed        # 0.00001
    - trade_penalty       * num_trades_step          # 0.00002
    - drawdown_penalty    * drawdown_change          # 0.2
    + passive_bonus       * num_passive_fills_step   # 0.00002
    - dead_action_penalty * num_unmatched_step       # 0
)
```

The six terms are added from left to right and also returned one by one, so what is logged is exactly what was paid.

### 2.1 Why it has this shape

- **Fractions, not dollars.** Dividing by the starting NAV keeps rewards near 0.001 and returns near 1. With dollar amounts the network that estimates values could not learn at all.
- **The drawdown term charges the change, not the level.** Over an episode the charges add up to `drawdown_penalty x final drawdown`, whatever the path. Falling and recovering costs nothing. Charging the level would bill one early loss on every later step.
- **The change is signed.** If only falls were charged and recoveries not refunded, every losing step would be counted twice.
- **`loss_multiplier` is 1.0.** NAV only moves between agents, so `nav_term` adds up to zero over all of them. A multiplier above 1 makes the total negative, and then doing nothing is the best strategy for everybody. The same is true of any `dead_action_penalty` above 0, which is why it is off; the agent sees its misses in the observation instead.

### 2.2 The last step

An episode ends with positions still open. `terminal_valuation` says what they are worth on that step.

| Value | An open position is worth |
| --- | --- |
| `mark` (environment default) | the mark price, as on every step |
| `liquidation` (training default) | what the final book would pay for it, after fees |
| `settlement` | the hidden fundamental value; needs the `exogenous` market ([31](31_exogenous_market.md)) |

With `liquidation`, holders on the same side share the book, as in one closing auction (`liquidation_sharing: "pro_rata"`), and contracts that the book cannot take lose `terminal_haircut` below the worst price reached. No trade happens and no account changes. An agent without a position loses nothing, so the term punishes only positions that could not have been sold.

### 2.3 Every step at the book's price

`step_valuation: "liquidation"` values the position at what the book would pay on **every** step. The total over an episode is the same. The cost of holding too much is then felt while the position is held, and not all at once at the end.

## 3. Where the inputs come from

```mermaid
sequenceDiagram
    participant O as Orders
    participant A as Accounts
    participant R as Reward
    participant I as Info
    O->>A: count orders, fills, passive fills, misses
    A->>A: mark, liquidate, raise the peak NAV
    A->>R: NAV change, drawdown, counters
    R->>I: reward, its six terms, the drawdown
    I->>A: clear the counters for the next step
```

- `order_step_placed` is set only by an accepted market or limit order. Modify and cancel are free, so managing risk costs nothing.
- The peak NAV rises once per step, after liquidations.
- The drawdown is carried from step to step. If it were lost, the term would charge the level again.

## 4. Measured behavior

With 4 random agents over 1,000 steps (measured on the RLlib version, whose formula is the same):

| Term | Sum over all agents | Share of all movement |
| --- | --- | --- |
| `nav_term` | 0.000000 | 81.9% |
| `drawdown_penalty` | -0.003909 | 16.3% |
| `trade_penalty` | -0.028560 | 0.9% |
| `order_penalty` | -0.017850 | 0.6% |
| `passive_bonus` | +0.014280 | 0.4% |

- `nav_term` adds up to exactly zero.
- `passive_bonus` is half of `trade_penalty`, because each trade has two sides and one of them was passive. A passive fill is therefore free and an aggressive one costs 0.2 basis points.
- The small terms are 0.5% to 1% of a typical NAV move (0.19% of starting cash), so an agent with any skill still gains by trading.
- Passing on every step scores exactly 0.

## 5. Two cautions

- The adjustments do not add up to zero, so returns of agents with different roles are not perfectly comparable.
- `trade_penalty` is a teaching signal, not a cost of trading. Real costs are the exchange fees ([04](04_accounting.md) §9), and with fees at 0 there is little economic reason to quote a spread.

## 6. Tuning

1. **Keep `loss_multiplier` at 1.0** unless changing the game is the point.
2. **`order_penalty` and `trade_penalty`** are in fractions of starting cash: 0.0001 is one basis point. Raise them if agents trade without direction, and compare them with a typical NAV move, not with 0.
3. **Keep `passive_bonus` at or below `trade_penalty`**, so that a fill never pays for itself.
4. **`drawdown_penalty`** of 0.2 means a fall from the peak costs 20% extra until it is recovered.
5. **Look at the split.** Each term is in the info record and in the episode record as `reward_term_<name>` ([11](11_logging_and_observability.md)). `nav_term` should dominate.
