# 1. Overview — What This Repository Is

For how it is built, see [02_architecture.md](02_architecture.md). For what is still open, see
[15_findings_and_recommendations.md](15_findings_and_recommendations.md); for what was wrong and
how it was fixed, [29_fixed_issues.md](29_fixed_issues.md). For how it got here, see
[17_changelog.md](17_changelog.md). The RLlib implementation's version of this page is
`deprecated/docs/01_overview.md` (tag `rllib-final`).

---

## 1.1 Core purpose

`gym-continuousDoubleAuction` is a **simulated financial exchange used as a multi-agent
reinforcement learning environment**. It is not a backtester, not a trading bot, and not
connected to any real market data feed. It is a synthetic market in which *all* liquidity, all
price formation, and all P&L come from the learning agents themselves.

It is written in JAX, in the package
[`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/README.md). State is arrays
and a step is a pure function, so `jit` compiles it and `vmap` runs a batch of independent markets
on one device. The concrete artefact is four layers (paths inside the package):

1. A **continuous double auction (CDA) matching engine**: a price/time-priority limit order book
   with market, limit, modify and cancel orders, sequential or batch clearing, held in a fixed
   number of slots a side ([`envs/orderbook/`](../gym_continuousDoubleAuction_jax/envs/orderbook/)).
2. A **broker/clearing layer** tracking per-trader cash, cash on hold, inventory, VWAP,
   mark-to-market P&L and NAV in integer money units of 10^-8
   ([`envs/account/`](../gym_continuousDoubleAuction_jax/envs/account/),
   [`envs/agent/`](../gym_continuousDoubleAuction_jax/envs/agent/)).
3. An **environment** turning "N traders acting at once into one order book" into `reset` and
   `step` over arrays with one row per agent, and `step_batch` over many markets
   ([`continuousDoubleAuction_env.py`](../gym_continuousDoubleAuction_jax/envs/continuousDoubleAuction_env.py),
   [`envs/exchg/`](../gym_continuousDoubleAuction_jax/envs/exchg/)).
4. A **league-based self-play training stack**: PPO in JAX, champion snapshotting, weighted
   opponent matchmaking and a head-to-head gate before a promotion
   ([`train/`](../gym_continuousDoubleAuction_jax/train/)).

This is version 2 of a 2020 project. Version 2 was first built on Gymnasium and Ray RLlib. That
implementation is deprecated and kept in [`deprecated/` (tag `rllib-final`)](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/c12f7a0df6e09b19ff9fd0f2f069b1512174b3cb/docs/history/rllib/MOVED.md), because the JAX
tests compare against it step by step. Every way the JAX implementation differs from it is a
numbered entry, with the reason, in the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md).

---

## 1.2 The domain: continuous double auction

A continuous double auction is the mechanism behind essentially every modern electronic equity,
futures and crypto exchange. Both sides quote continuously; orders rest in a book sorted by
price, then by arrival time within a price; an incoming order that crosses the opposite side
executes immediately against the resting orders in priority sequence.

This repository implements exactly that, over arrays
([`orderbook.py`](../gym_continuousDoubleAuction_jax/envs/orderbook/orderbook.py)):

- **Price priority, then time priority.** Each side is a fixed array of order slots with a price,
  a quantity, an owner and an arrival stamp. Matching walks them best price first and, within a
  price, oldest first. With `matching_rule: "pro_rata"` a fill at a price is shared in proportion
  to size instead.
- **Priority loss on size increase.** Increasing a resting order's quantity gives it a new arrival
  stamp, so it goes to the back of its level; decreasing it keeps its place. This is the real
  exchange rule.
- **A fixed capacity.** A side holds `jax_exchange.book_capacity` orders (64 by default). An order
  that finds its side full is dropped and counted, never silently lost
  ([register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md) entries 9 and 47).
- **A tape.** Every fill is returned with both parties, the price and the size, so the accounting
  layer can debit both sides and tell aggressive from passive execution.

Full mechanics in [03_matching_engine.md](03_matching_engine.md).

---

## 1.3 The research question the code is built to ask

The design choices point at one specific question: **what trading behaviour emerges when a
population of RL agents is the only source of liquidity in a closed, zero-sum market?**

Evidence for that framing in the code:

- There is **no exogenous price process**. The initial price is a single random integer anchor
  drawn per episode
  ([`exchg_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exchg_helper.py) `reset`);
  everything after that is endogenous.
- There are **no non-learning market participants** beyond the random baselines, which are
  themselves league members ([`league.py`](../gym_continuousDoubleAuction_jax/train/callbk/league.py)).
- The run driver **audits NAV conservation** on every episode-ending step: the traders' NAVs plus
  the fees paid to the exchange must equal the cash they started with
  ([`nav_audit.py`](../gym_continuousDoubleAuction_jax/train/callbk/nav_audit.py)). Money is
  integer units, so conserved means a residual of exactly 0, with no tolerance. That check only
  makes sense for a closed zero-sum system.
- Training is **league-based self-play** with champion snapshots, the standard tool for
  non-transitive competitive games (AlphaStar-style). You only reach for that when the opponent
  distribution *is* the environment.

So: this is a **market-microstructure emergence study**, not a trading-strategy optimiser. The
agents cannot "predict the market" because there is no market to predict — they can only exploit
each other.

**The caveat that follows from this.** The classic microstructure setups this evokes (Kyle,
Glosten–Milgrom) all require informational asymmetry to generate meaningful price discovery,
spreads, and adverse selection. Without a fundamental value, informed traders, news, or
exogenous liquidity demand, "profit" is purely redistribution among agents reacting to each
other. The environment is a valid *game*; framing it as a market simulator overreaches. See
[13_perspective_financial_trader.md](13_perspective_financial_trader.md) §1.

That describes the default market. The `exogenous` key, off by default, adds what it lacks: a
hidden fundamental value, noise and informed traders, inventory-skewed market makers and a
replayed recorded book, with `terminal_valuation: "settlement"` paying open positions at the
fundamental ([31](31_exogenous_market.md)). With it on, the market is no longer closed: the
background traders are accounts too, so NAV is still conserved, but the agents can now profit
from the outside flow rather than only from each other.

---

## 1.4 What an episode looks like

| Aspect | Value | Source |
|---|---|---|
| Agents | 8 by default (2 trainable + 6 league opponents) | `environment.num_agents` / `num_trained_agents`, [`train_config.json`](../config/train_config.json) |
| Episode length | 4,096 env steps, or a length drawn at reset when `episode_length_mode` is `random` | `environment.max_step`, [`train_config.json`](../config/train_config.json) |
| Initial cash | 1,000,000 per agent | `environment.init_cash`, [`train_config.json`](../config/train_config.json) |
| Initial price anchor | uniform over `[initial_price_min, initial_price_max]` (10 to 100), per episode, from the reset key | `reset` in [`exchg_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exchg_helper.py) |
| Tick | 1.0, from the `tick_size` key; prices are integer ticks | `environment.tick_size`, [`train_config.json`](../config/train_config.json) |
| Instrument | a single unnamed contract, no expiry, no carry | [`account.py`](../gym_continuousDoubleAuction_jax/envs/account/account.py) |
| Observation | 233 floats: 4 stacked 48-float grid snapshots of the shared book (including its 6 market scalars), plus a 41-float per-agent private block (9 account fields, the agent's own resting size at each of the 10 levels per side, its 2 order counts, the dead-action flag, and the 9 `can_*` action-mask entries) | `observation_layout`, [`tunable_constants.json`](../config/tunable_constants.json) |
| Action | five heads: `category` 9, `order_slot` 5, `price` 10, `price_offset` 3, and a size | `action_space`, [`tunable_constants.json`](../config/tunable_constants.json) |
| Termination | when *every* agent is bankrupt, or at the horizon (every agent still in the episode; #506) | [`done_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/done_helper.py) |

A bare `continuousDoubleAuctionEnv({})` reads the env's own defaults from
[`env_defaults.json`](../config/env_defaults.json), which differ from what training passes. The full
table is in [18_configuration.md](18_configuration.md) §3.

Within one env step, all N agents' orders are collected, **randomly permuted** with the step's key,
and then applied to the book one at a time
([`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py)). The
permutation is the simulator's answer to "who gets there first": it randomises latency and
queue-race outcomes rather than modelling them. The corresponding modelling assumption is that
**all traders share the same lag**: nobody sees a new book snapshot until every order in the step
has executed.

### The shape of an episode

```mermaid
flowchart TD
    R["reset(key)"] --> A["draw price anchor<br/>uniform 10 to 100,<br/>and the horizon if random"]
    A --> B["empty book, every account at init_cash"]
    B --> C["fill obs history with n_hist copies<br/>of the first snapshot"]
    C --> S

    S{"step t"} --> S1["every live agent acts on its own observation:<br/>the shared book + its private block"]
    S1 --> S2["permute arrival order with the step key"]
    S2 --> S3["apply orders to the book:<br/>one at a time (sequential)<br/>or at one price (batch)"]
    S3 --> S4["settle fills on both sides, in integer units"]
    S4 --> S5["mark to market:<br/>mid of a two-sided book, else last trade"]
    S5 --> S5b["liquidate any account below<br/>maintenance margin"]
    S5b --> S6["build the next snapshot, reward, info"]
    S6 --> B1{"agent NAV <= 0?"}
    B1 -->|"yes"| B2["that agent terminated,<br/>its orders pulled"]
    B1 -->|"no"| D
    B2 --> D{"episode over?"}

    D -->|"every agent bankrupt"| T["terminated"]
    D -->|"t + 1 >= episode horizon"| U["every live agent terminated"]
    D -->|"otherwise"| S

    T --> E["NAV audit: residual must be 0<br/>(train/callbk/nav_audit.py)"]
    U --> E
```

The horizon is the normal ending, and it is a termination: the terminal valuation is taken on that
step and no state follows, so every agent still in the episode is reported terminated and nothing
is bootstrapped past it (#506). A bankrupt agent is terminated on the step its NAV reaches zero and
stops acting; the episode as a whole terminates only when every agent is bankrupt. In a batch of
environments, one that ends is reset at once while the others carry on.

---

## 1.5 Project maturity and trajectory

Reading `git log`, the project has five eras:

1. **Original environment** (through 2020-era commits): the LOB, accounting, and a first RLlib
   integration.
2. **Model/reward refinement**: the reward function, visualisation, the redesigned action space,
   observation normalization and stacking, and a probabilistic self-play league.
3. **The Ray 2.56.1 / new-API-stack migration**, followed by fixes to genuine
   distributed-training defects and integration tests for them.
4. **The operability era**: `config/` as the only place values live
   ([18](18_configuration.md)), recoverable checkpointing, a logging framework, the per-step
   record, custom metrics and reproducible episodes.
5. **The JAX port** (December 2026): the exchange, the ledger, the policy, PPO and the league
   rewritten as pure functions, phase by phase against the RLlib implementation as the reference
   ([the phases](../gym_continuousDoubleAuction_jax/README.md)). It then became gym-CDA, and the
   RLlib implementation was deprecated ([17](17_changelog.md) from section 217).

What is still open is in [15](15_findings_and_recommendations.md).

---

## 1.6 Entry points

All run from the repository root.

| Command | Purpose |
|---|---|
| `python -m gym_continuousDoubleAuction_jax.train.cli --iters 4 --agents 4` | League self-play training (PPO) |
| `python -m gym_continuousDoubleAuction_jax.train.cli --help` | Full CLI |
| `python gym_continuousDoubleAuction_jax/CDA_rand.py --envs 64` | Random-agent smoke run, no learning; `--envs` runs a batch |
| `python -m pytest gym_continuousDoubleAuction_jax/test -q` | The JAX suite ([10](10_testing.md)) |
| `python -m gym_continuousDoubleAuction_jax.visualize.run_all` | Every chart, from an episode record and `progress.jsonl` |
| `python -m gym_continuousDoubleAuction_jax.train.probe` | Score an encoder on microstructure targets without the reward ([23](23_probe_harness.md)) |
| `python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64 4096` | Environment steps per second |

Installation is in [00_getting_started.md](00_getting_started.md) §0.3. The deprecated RLlib
package's entry points are in `deprecated/docs/01_overview.md` (tag `rllib-final`).
