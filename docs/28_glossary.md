# 28. Glossary

What each term means **in this repository**, with the page that explains it.

```mermaid
flowchart TB
    AG["Agent"] -->|sends| O["Order"]
    O -->|rests in| B["Order book"]
    O -->|or trades: a| F["Fill"]
    F -->|changes| P["Position, cash"]
    B -->|midpoint gives| M["Mark price"]
    P --> N["NAV"]
    M --> N
    N -->|its change is the| R["Reward"]
    R -->|trains a| MO["Module"]
    MO -->|a frozen copy is a| C["Champion"]
```

## Market

| Term | Meaning | See |
| --- | --- | --- |
| **Continuous double auction** | buyers and sellers quote at any time, and orders that cross trade at once | [01](01_overview.md) |
| **Order book** | the resting orders, sorted by price and then time | [03](03_matching_engine.md) |
| **Bid, ask** | an offer to buy, an offer to sell | [03](03_matching_engine.md) |
| **Touch** | the best bid and best ask | [03](03_matching_engine.md) |
| **Midpoint (mid)** | halfway between the best bid and best ask | [05](05_observation_space.md) |
| **Spread** | best ask minus best bid | [05](05_observation_space.md) |
| **Tick** | the smallest price step, `tick_size` | [18](18_configuration.md) §6 |
| **Market, limit, modify, cancel** | trade now; trade at a price or wait; change an own order; withdraw one | [06](06_action_space.md) |
| **Fill** | one trade between two orders | [03](03_matching_engine.md) |
| **Maker, taker** | the owner of the resting order, and of the arriving one | [04](04_accounting.md) §9 |
| **Tape** | the list of trades | [03](03_matching_engine.md) |
| **Price-time priority** | best price first, then oldest; `matching_rule: fifo` | [03](03_matching_engine.md) |
| **Pro rata** | orders at one price share a fill by size | [03](03_matching_engine.md) |
| **Sequential, batch clearing** | orders match one by one, or all together at one price | [03](03_matching_engine.md) §5 |
| **Self-match prevention** | a trader's own opposite orders are cancelled before they could trade with each other | [04](04_accounting.md) |
| **Book capacity, overflow** | the number of order slots per side, and orders dropped because it was full | [11](11_logging_and_observability.md) §1.5 |
| **Exogenous market** | a hidden value and traders that do not learn | [31](31_exogenous_market.md) |
| **Fundamental** | that hidden value | [31](31_exogenous_market.md) §1 |

## Accounts

| Term | Meaning | See |
| --- | --- | --- |
| **Money unit** | 10^-8; all money is a whole number of these, so sums are exact | [04](04_accounting.md) |
| **Cash on hold, escrow** | cash set aside for resting orders | [04](04_accounting.md) §2 |
| **Position** | contracts held; negative means short | [04](04_accounting.md) |
| **Short** | having sold contracts one does not own, which gains when the price falls | [04](04_accounting.md) |
| **Cost basis, entry price** | what the position cost in total, and on average (`entry_vwap`) | [04](04_accounting.md) |
| **Mark price** | the price that values all positions: the midpoint, else the last trade | [04](04_accounting.md) §5 |
| **NAV** | net asset value: cash + cash on hold + value of the position | [04](04_accounting.md) |
| **`nav_residual`** | all NAV plus fees, minus all starting cash; always exactly 0 | [04](04_accounting.md) §6 |
| **Realised, unrealised profit** | from closed contracts, and from open ones at the mark price | [04](04_accounting.md) |
| **Maintenance margin** | the lowest NAV allowed, as a share of the position's value | [04](04_accounting.md) §8 |
| **Liquidation** | the forced closing of a position below that | [04](04_accounting.md) §8 |
| **Bankruptcy price** | the price at which the trader's NAV would be 0; no forced trade is worse | [04](04_accounting.md) §8 |
| **Auto-deleveraging (ADL)** | what the book cannot take is passed to traders on the other side | [04](04_accounting.md) §8 |
| **Basis point (bps)** | one hundredth of a percent | [04](04_accounting.md) §9 |

## Learning

| Term | Meaning | See |
| --- | --- | --- |
| **Step** | every agent acts once, and the orders are matched | [02](02_architecture.md) §2.4 |
| **Episode** | one market from start to end, `max_step` steps | [02](02_architecture.md) §2.5 |
| **Horizon** | the last step of an episode | [18](18_configuration.md) §3.4 |
| **`EnvState`** | everything about one market, as arrays | [02](02_architecture.md) §2.3 |
| **`jit`, `vmap`** | JAX's tools to compile a function, and to run it over a batch | [02](02_architecture.md) §2.6 |
| **Observation** | what an agent sees: 233 numbers, or 305 in `levels` mode | [05](05_observation_space.md) |
| **Grid, levels** | the two ways to show the book, `book_mode` | [05](05_observation_space.md) §1.4 |
| **Reference price** | the midpoint rounded to a tick; the center of the grid and of the price choices | [05](05_observation_space.md) |
| **Private block** | the agent's own 41 numbers | [05](05_observation_space.md) §1 |
| **Action parts (heads)** | `category`, `size`, `price`, `price_offset`, `order_slot` | [06](06_action_space.md) §1 |
| **Pass** | category 0, do nothing | [06](06_action_space.md) |
| **Action mask** | marks the order types that are impossible now | [06](06_action_space.md) §7 |
| **Rejected** | an order refused for lack of cash or room | [11](11_logging_and_observability.md) |
| **Unmatched, dead action** | a modify or cancel that found no order | [06](06_action_space.md) |
| **Drawdown** | distance below the best NAV so far | [07](07_reward_function.md) |
| **Passive fill** | a trade in which the agent's order was resting | [07](07_reward_function.md) |

## Training

| Term | Meaning | See |
| --- | --- | --- |
| **PPO** | the learning algorithm: policy updates of limited size | [12](12_perspective_rl_researcher.md) |
| **Module** | one network: `policy_0`, or a frozen `champion_1` | [08](08_self_play_league.md) §2.3 |
| **Seat** | a place in a market, played by some module | [08](08_self_play_league.md) §1 |
| **Random baseline** | an opponent that picks possible actions at random | [08](08_self_play_league.md) §1 |
| **Champion** | a frozen copy of a network that did well | [08](08_self_play_league.md) §2 |
| **League** | training against random baselines and champions | [08](08_self_play_league.md) |
| **Head-to-head gate** | a candidate must beat the champions before it joins them | [08](08_self_play_league.md) §2.2 |
| **Payoff matrix, Elo** | results between champions, and a rating for each | [08](08_self_play_league.md) §4 |
| **Iteration** | collect steps, update the networks, check the league | [02](02_architecture.md) §2.7 |
| **Rollout** | the steps collected in an iteration | [02](02_architecture.md) §2.7 |
| **Explained variance** | how well the value network predicts returns: 1 is perfect, 0 is useless | [08](08_self_play_league.md) §6 |
| **Probe** | a simple model that tests what a network has learned about the market | [23](23_probe_harness.md) |
| **Episode record** | a Parquet file with one row per agent and step | [11](11_logging_and_observability.md) §1.7 |
| **Layout version** | a stamp in each checkpoint that says which observation and action layout it fits | [05](05_observation_space.md) §8 |

## Project

| Term | Meaning | See |
| --- | --- | --- |
| **S1 to S4** | how serious a finding is, from blocking to minor | [15](15_findings_and_recommendations.md) |
| **Finding ID (S1-1, R-3)** | a finding's permanent name, kept after it is fixed | [29](29_fixed_issues.md) |
| **Reference, RLlib version** | the implementation this one replaced, at the git tag `rllib-final` | [34](34_port_build_record.md) |
| **Golden fixtures** | its saved outputs, which tests compare against | [10](10_testing.md) §1 |
| **Divergence register** | every way this version differs from it, and why | [33](33_divergence_register.md) |
