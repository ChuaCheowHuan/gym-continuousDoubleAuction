# 6. Action space

What an agent can do each step, and how its choice becomes an order. The code is [`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py); the sizes are in `action_space` of [`tunable_constants.json`](../config/tunable_constants.json) ([18](18_configuration.md) §4.2).

## 1. The five parts

| Part | Values | Meaning |
| --- | --- | --- |
| `category` | 9 | what to do, and on which side |
| `order_slot` | 5 | which of its own orders a modify or cancel means |
| `price` | 10 | distance from the reference price |
| `price_offset` | 3 | one tick further away, none, or one tick closer |
| `size` | 0 to 1 | how much |

An agent sends one action per step. Each part has its own output of the network.

```mermaid
flowchart TD
    A["Network output"] --> C{"category"}
    C -->|pass| P["Nothing is sent"]
    C -->|cancel| CX["Cancel by order_slot"]
    C -->|market| M["Side and size<br/>price is ignored"]
    C -->|"limit or modify"| L["Side and size"]
    L --> PR["price: ticks from<br/>the reference price"]
    PR --> OF["price_offset:<br/>one tick either way"]
    OF --> CL["Never below one tick"]
    M --> Q["Random arrival order"]
    CX --> Q
    CL --> Q
    Q --> B["Order book"]
```

### 1.1 `category`

| Value | Buy side | Value | Sell side |
| --- | --- | --- | --- |
| 1 | market | 5 | market |
| 2 | limit | 6 | limit |
| 3 | modify | 7 | modify |
| 4 | cancel | 8 | cancel |

0 is pass. It costs nothing.

### 1.2 `size`

```text
quantity = round(size x multiplier) + 1
```

The multiplier is 49.5 for market orders and 499.5 for limit orders. So the largest market order is 51 contracts and the largest limit order 501, about half of the configured `mkt_max_size` (100) and `limit_max_size` (1,000). `env.mkt_order_max` and `env.limit_order_max` give the true largest values. The environment adds nothing random: the network's choice is the size.

### 1.3 `price` and `price_offset`

In the default `grid` mode, with `R` the midpoint rounded to a tick ([05](05_observation_space.md) §1.4):

```text
bid price = R - price x tick          ask price = R + price x tick
```

| `price_offset` | Bid | Ask |
| --- | --- | --- |
| 0, passive | one tick lower | one tick higher |
| 1, join | no change | no change |
| 2, aggressive | one tick higher | one tick lower |

In `levels` mode `price` picks the k-th occupied price of the book. If there is no such level, the price is `k + 1` ticks away from the last trade price instead, so a choice still means "near" or "far" when the book is empty.

A market order ignores both.

### 1.4 `order_slot`

| Value | Cancel | Modify |
| --- | --- | --- |
| 0 | all of its orders on that side | its oldest order on that side |
| k | its k-th order from the best price | the same order |

A number larger than the orders it has means the deepest one. So a modify or cancel only misses when the agent has no order on that side. A miss changes nothing, is counted, and shows in the next observation.

A **limit** order at a price where the agent already rests replaces that order, unless `allow_multiple_orders_per_level` is true.

## 2. Why prices are relative

The agent never has to learn what a price of 10,000 means. "Two ticks below the market" means the same at every price level and in an empty book, so what it learns carries over. In `levels` mode the third level may be 3 or 20 ticks away, which is why the grid is the default.

The reference price starts at the random opening price. After that it is the midpoint, or the last trade when one side is empty.

## 3. How the size is learned

The network has a Beta distribution for the size, on a logarithmic scale, so small sizes get as much room as large ones. The other four parts are categorical. The probability of the whole action is the product, and it is exactly what PPO scores.

## 4. All agents act at once

Every agent acts on the same book, and then a random permutation decides who arrives first. No agent is ever faster than another. The permutation comes from the step's key, so the same key repeats the same step.

## 5. Sending too much

An order that fails the cash check, or `position_limit` or `max_resting_orders` when one is set, is refused and counted ([04](04_accounting.md) §3 and §7). The mask below prevents choices that are impossible. It does not prevent a size that is too large.

## 6. What an agent cannot do

- Send more than one order per step.
- Quote further than 11 ticks from the market.
- Use any order type beyond market and limit ([03](03_matching_engine.md) §2.6).
- See or react to an order of the same step before its own is in.

## 7. The action mask

Without a mask, almost a third of random actions did nothing. So the last nine numbers of the private block say which categories are possible now.

| Category | Possible when |
| --- | --- |
| pass | always |
| modify, cancel | the agent has an order on that side |
| market | the smallest order would pass the cash check at the best opposite price |
| sell limit | the smallest order would pass at the reference price |
| buy limit | the smallest order would pass at the **cheapest** price the agent can name, because a deep bid may be affordable when a near one is not |

An account being liquidated can only pass.

The network adds a very large negative number to impossible categories in every forward pass, in play and in training, so they are never drawn and the probabilities stay correct. The random baseline picks among possible categories. `action_mask: false` makes the environment report everything as possible, for comparison.

Measured under random play, 20 episodes of 400 steps ([16](16_verification_log.md) §16.25, on the RLlib version):

| Settings | Missed modify or cancel | Refused for cash | Pass |
| --- | --- | --- | --- |
| Default, no mask | 29.6% | 0.0% | 11.0% |
| Default, mask | **0.2%** | 0.0% | 15.5% |
| Little cash, no mask | 25.4% | 33.9% | 11.0% |
| Little cash, mask | **0.2%** | 33.2% | 18.4% |

The remaining 0.2% are orders that another agent filled earlier in the same step. Refusals stay, because they come from the size.

The mask states the rules of the market, not opinions about trading. Cancelling a good quote is allowed and must be learned.

## 8. Matching regimes

Two settings change how orders meet. Both keep money exact, and neither changes the observation or the action.

### 8.1 `matching_rule`: who is filled at one price

- `fifo` (default): the oldest order first.
- `pro_rata`: in proportion to size, which rewards large orders. Some futures markets work this way.

### 8.2 `step_clearing`: orders within one step

- `sequential` (default): orders match one after another in the random order.
- `batch`: market orders, limit orders and changed orders are collected and clear together at one price ([03](03_matching_engine.md) §5). Cancels run as usual.

```mermaid
flowchart LR
    subgraph S["sequential"]
        direction TB
        S1["order 1 matches"] --> S2["order 2 matches"] --> S3["..."]
    end
    subgraph B["batch"]
        direction TB
        B1["all orders queue"] --> B2["one price for all"]
    end
```

In a batch the price is not known when an order is queued, so every order that would trade is checked again at the clearing price. One that cannot pay is left out, and counted as refused if it was new, and the price is worked out again. A leftover limit order that would then cross the book lapses.

How often a new order fills, by its place in the arrival order (random play, 8 agents, [16](16_verification_log.md) §16.26, on the RLlib version):

| Place | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sequential | 0.581 | 0.573 | 0.546 | 0.539 | 0.529 | 0.509 | 0.497 | 0.491 |
| batch | 0.577 | 0.558 | 0.558 | 0.553 | 0.560 | 0.564 | 0.564 | 0.571 |

One after another, the first to arrive fills 18% more often than the last. A batch removes that luck, but trades less: 43 contracts a step instead of 51.

`market_variety` can draw a new matching rule and new fees each episode ([18](18_configuration.md) §3.5). The clearing mode is fixed for a run, because it changes the compiled step.
