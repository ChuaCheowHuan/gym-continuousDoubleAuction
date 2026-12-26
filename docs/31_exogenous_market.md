# 31. Outside traders and a hidden value

When agents trade only with each other, there is nothing to discover: the price means only what they make of it. The `exogenous` setting adds a hidden true value and traders that do not learn. It is off by default, and then nothing changes. The code is [`exogenous.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exogenous.py).

```mermaid
flowchart LR
    V["Hidden value"] -->|"late and noisy"| I["Informed traders"]
    V -->|"pays positions at the end"| A["Learning agents"]
    I -->|"market orders"| B[("Order book")]
    N["Noise traders"] -->|"random market orders"| B
    M["Market makers"] <-->|"quotes that move<br/>with their inventory"| B
    R["Replay trader"] -->|"a recorded book"| B
    A <-->|"see only the book"| B
```

Informed traders push the makers' inventory, the makers move their quotes, and so the price drifts toward the hidden value.

## 1. The hidden value

`fundamental.process` chooses how it moves:

| Value | Behavior |
| --- | --- |
| `ou_jump` (default) | starts at the opening price; each step is a random move (`volatility_ticks` 0.5), a slight pull back (`mean_reversion` 0.002) and, with probability `jump_prob` 0.01, a jump (`jump_ticks` 4); never below one tick |
| `replay` | the recorded midpoint (§4) |

Agents never observe it. It is in every agent's `info` as `fundamental`, for logs and probes.

### 1.1 Settlement

With `terminal_valuation: "settlement"`, an open position is paid at the hidden value on the last step, like a future that expires. There is no fee, and no account moves; only the last reward changes. Pushing the price away from the true value then gains nothing. This choice is refused if `exogenous` is off.

## 2. The traders

They have ordinary accounts, numbered after the agents, so cash checks, fees, liquidation and the exact money check cover them too. Only agents get observations and rewards.

| Group | Each step | Settings and defaults |
| --- | --- | --- |
| `market_makers` | cancel all, then quote both sides around a center that falls as they buy and rises as they sell | `count` 1, `cash` 100 million, `levels` 3, `half_spread_ticks` 1, `level_size` 20, `inventory_skew_ticks` 0.05 |
| `informed_traders` | estimate the final value from a late, noisy look; buy or sell when it beats the quote by enough | `count` 1, `cash` 10 million, `lag_steps` 0, `signal_noise_ticks` 0.5, `threshold_ticks` 1, `max_size` 50, `max_position` 5,000, `size_mode` |
| `noise_traders` | sometimes send a market order of random side and size | `count` 2, `cash` 10 million, `arrival_prob` 0.5, `max_size` 10 |
| `replay` | cancel all, then post the recorded book | §4 |

```mermaid
sequenceDiagram
    participant A as Agents
    participant M as Makers, replay
    participant B as Book
    participant T as Informed, noise
    A->>A: Decide from the last observation
    M->>B: New quotes first
    Note over A,T: Then all other orders, in random order
    A->>B: Orders
    T->>B: Market orders
```

**`size_mode`.** With `max` (the default) an informed trader always asks for its largest size, so the size of a trade gives it away. `uniform` draws a random size and hides it.

All random draws come from the episode's key and do not depend on the agents. The same key gives the same hidden value whatever they do.

### 2.1 What the defaults produce

Measured on the RLlib version, which this one reproduces, with agents that do nothing (512 steps, 24 seeds):

| Measure | Result |
| --- | --- |
| Correlation of the midpoint with the hidden value | 0.83 |
| Informed trader | +919 per episode |
| Market maker | +3,450 |
| Each noise trader | about -2,000 |

`max_size` 50 matters. With two agents sending random orders, the correlation was 0.74 at 50 and 0.2 at 10.

## 3. Turning it on

```json
"exogenous": {"enabled": true, "noise_traders": {"count": 4}},
"terminal_valuation": "settlement"
```

Name only what you change. Misspelled and impossible values are refused. Values in ticks scale with `tick_size`.

`--market-preset realistic` turns it on with higher prices and settlement ([18](18_configuration.md) §4.3).

## 4. Replaying a recorded book

`replay.path` names a CSV file with one row per step:

| Columns | Content |
| --- | --- |
| `bid_px_1`, `bid_sz_1`, `bid_px_2`, ... | bid prices and sizes, best first |
| `ask_px_1`, `ask_sz_1`, ... | the same for asks |

An empty cell is a missing level and other columns are ignored.

| Key of `replay` | Default | Meaning |
| --- | --- | --- |
| `price_scale`, `size_scale` | 1, 1 | multiply prices and sizes; prices are then rounded to a tick, away from the market |
| `levels` | 10 | most levels to post on each side |
| `start` | `random` | begin at a random row that leaves enough data, or at the `first` |
| `cash` | 1 billion | the replay trader's cash |

The opening price becomes the recorded midpoint. The book is posted afresh every step, so what an agent takes is back one step later. Use replay to test on unseen data, not to measure the effect of large orders.

## 5. Limits

- Market makers do not know the hidden value. They learn of it only through their inventory.
- Informed traders know how the value moves and when the episode ends. They are a scripted yardstick, not a model of a person.
- With their default cash, these traders never come close to liquidation.
- To evaluate a checkpoint in the market it trained in, give `train.evaluate` an environment with the same settings.
