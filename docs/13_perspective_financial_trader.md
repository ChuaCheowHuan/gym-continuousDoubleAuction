# 13. A trader's view

How close is this to a real market, and which strategies can exist in it?

**In short.** Matching and accounting are right: price-time priority, exact money, cash checked before an order enters. The market around them is simplified. By default nobody knows anything the others do not, trading is free, and there is only one instrument.

## 1. What kind of market

| Property | Here |
| --- | --- |
| Venue | one continuous double auction, one contract |
| Participants | only the agents by default |
| Prices | made entirely by the agents, from a random start |
| Visible depth | 10 ticks each side of the reference price |
| Fees | maker and taker, 0 by default |
| Short selling | allowed, fully backed by cash, no borrow cost |
| Leverage | none by default; `initial_margin` below 1.0 allows it |
| Halts, opening and closing auctions | none |
| Sum of profits | exactly zero, less fees |

Think of **a closed poker table with an order book**. One agent's profit is another's loss. There is no trend, no risk premium and no news, so an agent can only profit by being better than the others.

```mermaid
flowchart LR
    subgraph C["Closed market (default)"]
        A1["Agent"] <-->|"profit = loss"| A2["Agent"]
    end
    subgraph X["exogenous: enabled"]
        V["Hidden value"] --> I["Informed traders"]
        I --> K["Order book"]
        N["Noise traders"] --> K
        MM["Market makers"] <--> K
        K <--> AG["Agents"]
        V -.->|"pays positions at the end<br/>(settlement)"| AG
    end
```

Classic models of spreads and price discovery need someone who knows more. The `exogenous` option adds that ([31](31_exogenous_market.md)), and then the book has something to discover.

## 2. What is right

- **Price, then time.** Raising an order's size loses its place; lowering it does not. This is the most important rule for a market maker.
- **Large orders walk the book**, partial fills included, and a resting book is never crossed.
- **Money is exact**, so the check that no money appears or vanishes has no tolerance.
- **Buying power is checked properly.** Only the part of an order that adds risk needs cash, a market order is priced at every level it would reach, and closing is always possible.
- **Quoting does not change wealth.** Cash for a resting order is set aside, not spent.
- **A flip from long to short** in one trade is booked correctly.

## 3. What is missing in execution

| Missing | Consequence |
| --- | --- |
| Latency | arrival order is random, so speed is worth nothing |
| Post-only, IOC and other order types | a maker cannot make sure to stay passive |
| Several orders at one price | off by default (`allow_multiple_orders_per_level`) |
| Lasting market impact | only the visible book reacts |
| Circuit breakers | one large order can move a thin book any distance |

Two forms of manipulation are closed: a trader cannot trade with itself, and accounts are marked at the midpoint, so one small trade no longer revalues everybody. Two agents working together could still move a thin book.

## 4. Costs

Fees exist and are 0 by default ([04](04_accounting.md) §9). In a free market there is no reason to be patient and little reason to quote a spread, so **set the fees in any study of market making**. The reward's small trading penalty is a teaching signal, not a cost.

There is no borrow cost and no funding.

## 5. Risk

| Exists | Missing |
| --- | --- |
| No new orders at or below zero NAV; a position limit, off by default ([04](04_accounting.md) §7) | A limit on exposure across traders |
| Cash check on added risk | Limits on shorts beyond cash |
| Maintenance margin, liquidation, auto-deleveraging | Loss limits during the episode |
| Drawdown charged in the reward | A hard drawdown limit |

## 6. Market data

Agents see depth on a fixed grid of ticks, four frames deep, with the price level, the spread, the midpoint's move and the signed volume of each step ([05](05_observation_space.md)). `trade_history` adds the latest trades one by one.

A trader would also want: order flow over a longer window, recent volatility, a size-weighted fair price, and the place of an own order in its queue.

## 7. Performance measures

Every step records NAV, position, entry price, realised and unrealised profit, drawdown, fills, passive fills, refusals and the best prices ([11](11_logging_and_observability.md) §1.1). Training reports the mean return, trades and refusals per module, and the champions' ratings.

Not computed for you, but possible from an episode record: Sharpe ratio, largest drawdown, hit rate, turnover, average win and loss, time at the best price, and what a fill was worth some steps later.

**A trap.** Exactly one side of every trade is passive, so the passive share over **all** agents is always one half. Only an individual agent's share means anything.

## 8. Which strategies can exist

| Strategy | Possible? | What limits it |
| --- | --- | --- |
| Market making | partly | no post-only; no rebate unless configured |
| Earning the spread | with fees on | costs are 0 by default |
| Managing inventory | yes | |
| Momentum, mean reversion | partly | no volatility or longer flow; nothing drives prices in the closed market |
| Trading on information | with `exogenous` | |
| Self-trading to move the mark | no | prevented |
| Being faster | no | arrival is random |

## 9. Does the reward match the aim?

Yes, in the main. Profit dominates, and every other term is on the same scale ([07](07_reward_function.md)). The weak point is earning a spread, which needs fees to mean anything.

## 10. What is left

Post-only and IOC orders. They were considered and are not planned for now ([15](15_findings_and_recommendations.md#decided-not-planned)).
