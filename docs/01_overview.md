# 1. Overview: what this repository is

## 1.1 Purpose

`gym-continuousDoubleAuction` is a **simulated exchange used as a multi-agent reinforcement learning environment**. It is not a backtester or a trading bot, and it reads no live market. In the default setup every order, every price and every profit comes from the learning agents.

It is written in JAX. State is arrays and a step is a pure function, so the step is compiled and thousands of independent markets run side by side on one device. There are four layers, all in [`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/):

```mermaid
flowchart TB
    T["Training: PPO, the league, checkpoints<br/>train/"] --> E["Environment: reset, step, step_batch<br/>envs/continuousDoubleAuction_env.py, envs/exchg/"]
    E --> A["Accounts: cash, escrow, positions, NAV<br/>envs/account/, envs/agent/"]
    A --> B["Order book: matching and priority<br/>envs/orderbook/"]
```

## 1.2 The market

A continuous double auction is how most electronic exchanges work. Buyers and sellers quote at any time, orders rest in a book, and an order that crosses the other side trades at once.

- **Price first, then time.** The best price trades first and, at one price, the oldest order. `matching_rule: "pro_rata"` shares a fill by size instead.
- **A larger order loses its place.** Raising a resting order's quantity sends it to the back of its price; lowering it does not.
- **The book has a fixed size.** A side holds `jax_exchange.book_capacity` orders (64). An order that finds it full is dropped and counted ([33](33_divergence_register.md), entries 9 and 47).
- **Every fill names both sides**, so the accounts of both are settled.

The details are in [03](03_matching_engine.md).

## 1.3 The question it asks

**What trading behavior emerges when learning agents are the only source of liquidity in a closed, zero-sum market?**

- The opening price is one random draw. Every later price comes from the agents.
- The only participants that do not learn are random baselines, and they are members of the league.
- Each episode is checked for **NAV conservation**: the traders' NAVs plus the fees paid must equal the cash they started with, to the unit.
- Agents train against past versions of themselves, the usual tool when strategies beat each other in circles.

**The limit of this setup.** Classic models of spreads and price discovery need someone who knows something. In a closed market with no outside value, profit only moves between agents. It is a valid game, but it is not a model of a real market ([13](13_perspective_financial_trader.md) §1).

The `exogenous` option, off by default, adds what is missing: a hidden fundamental value, noise traders, informed traders, market makers and a replayed order book ([31](31_exogenous_market.md)). `--market-preset realistic` turns it on together with a finer tick.

## 1.4 An episode

| Aspect | Training default | Where it is set |
| --- | --- | --- |
| Agents | 8: 2 that train and 6 league opponents | `environment.num_agents`, `num_trained_agents` |
| Length | 4,096 steps, or drawn at reset | `max_step`, `episode_length_mode` |
| Starting cash | 1,000,000 each | `init_cash` |
| Opening price | uniform, 10 to 100 | `initial_price_min`, `initial_price_max` |
| Tick | 1.0 | `tick_size` |
| Instrument | one contract, no expiry | |
| Observation | 233 numbers: 4 frames of 48 for the shared market, and 41 private ones ([05](05_observation_space.md)) | `observation_layout` |
| Action | five parts: category, order slot, price, price offset, size ([06](06_action_space.md)) | `action_space` |

These are the values in [`train_config.json`](../config/train_config.json). An environment built with no settings reads [`env_defaults.json`](../config/env_defaults.json), which differs ([18](18_configuration.md) §3).

```mermaid
flowchart TD
    R["reset: draw the opening price<br/>and the horizon, empty the book,<br/>give every account its cash"] --> S1
    S1["Every live agent acts on what it sees"] --> S2["Background traders act,<br/>if they are switched on"]
    S2 --> S3["Orders reach the book<br/>in a random order"]
    S3 --> S4["Fills settle on both sides"]
    S4 --> S5["Positions are marked to market;<br/>accounts below margin are liquidated"]
    S5 --> S6["Next observation, reward and info"]
    S6 --> Q{"Horizon reached, or<br/>every agent bankrupt?"}
    Q -->|no| S1
    Q -->|yes| E["Episode ends;<br/>the NAV check runs"]
```

- **Everybody has the same delay.** No agent sees the new book until all orders of the step are in, and the order in which they arrive is random. This replaces a model of latency.
- **The horizon is a true end.** The last step values open positions (`terminal_valuation`), and nothing is estimated beyond it.
- **A bankrupt agent leaves alone.** When its NAV reaches zero its orders are pulled and it stops acting; the others go on.

## 1.5 History

The project began in 2020. Version 2 was built on Ray RLlib, gained its reward, observation, action and league design there, and then its config files, checkpoints and records. In December 2026 it was rewritten in JAX and compared with the RLlib version part by part ([34](34_port_build_record.md)); the RLlib version was then deleted (tag `rllib-final`). The full story is in the [changelog](17_changelog.md).

## 1.6 Commands

| Command | Purpose |
| --- | --- |
| `python -m gym_continuousDoubleAuction_jax.train.cli` | train ([26](26_runbook.md)) |
| `python gym_continuousDoubleAuction_jax/CDA_rand.py --envs 64` | random agents, no learning |
| `python -m pytest gym_continuousDoubleAuction_jax/test -q` | the JAX tests ([10](10_testing.md)) |
| `python -m gym_continuousDoubleAuction_jax.visualize.run_all` | every chart ([11](11_logging_and_observability.md)) |
| `python -m gym_continuousDoubleAuction_jax.train.probe` | test what a network has learned about the market ([23](23_probe_harness.md)) |
| `python gym_continuousDoubleAuction_jax/bench/env.py --envs 1 64 4096` | steps per second |
