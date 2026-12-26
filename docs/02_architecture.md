# 2. Architecture

How the code is put together: the package, the state of one market, one step, many markets at once, and one training iteration. Paths are inside [`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/).

## 2.1 The system at a glance

Two ideas shape the code.

1. **State is arrays and a step is a function.** A market is an `EnvState`, a tree of arrays. A step takes one and returns a new one. So `jax.jit` can compile the step and `jax.vmap` can run many markets together.
2. **Every random draw is an argument.** A step takes a key and splits it for the arrival order and the background traders. The same state, actions and key always give the same step.

```mermaid
flowchart LR
    CFG["config/*.json"] --> XC["ExchgConfig<br/>shapes and modes"]
    XC --> ENV["Environment<br/>reset, step, step_batch"]
    ENV <--> ST["EnvState<br/>the market as arrays"]
    ENV --> RO["Rollout<br/>many markets"]
    RO --> UP["PPO update"]
    UP --> LG["League<br/>champions and opponents"]
    LG -->|"opponents for the next rollout"| RO
```

`ExchgConfig` is read once. It fixes every array shape (agents, book capacity, observation width) and every mode (such as the clearing mode), so changing it compiles the step again. What differs between episodes, such as the opening price, the horizon, or fees drawn by `market_variety`, is in the state and costs no compilation.

## 2.2 The package tree

```text
gym_continuousDoubleAuction_jax/
├── CDA_rand.py                  random agents, no learning
├── config_loader.py             finds and reads the config folder
├── envs/
│   ├── continuousDoubleAuction_env.py   reset, step, step_auto, step_batch, rollout
│   ├── layout_version.py        the layout stamp a checkpoint carries
│   ├── orderbook/orderbook.py   matching, cancel, modify, batch clearing
│   ├── account/                 the accounts, and money as integers
│   ├── agent/trader.py          cash check, escrow, self-match prevention, settling
│   └── exchg/
│       ├── exchg_helper.py      ExchgConfig, EnvState, reset and the step itself
│       ├── action_helper.py     decoding actions, the arrival order, the action mask
│       ├── state_helper.py      the observation
│       ├── reward_helper.py     the reward
│       ├── done_helper.py       bankruptcy and the horizon
│       ├── liquidation_helper.py    margin, close-out, auto-deleveraging
│       ├── terminal_value.py    what an open position is worth at the end
│       ├── info_helper.py       the info record
│       ├── exogenous.py         the background market
│       └── tape.py              recent trades, in a fixed buffer
├── train/
│   ├── cli.py, train.py         the command and the run loop
│   ├── trainer.py, rollout.py   one iteration; playing a batch of markets
│   ├── gae.py, ppo.py, update.py    advantages, the loss, minibatches
│   ├── model/, policy/          the network, the action distribution, who plays which seat
│   ├── callbk/                  the league, its gate and ratings, activity, the NAV audit
│   ├── checkpoint.py, episode_record.py, progress.py, evaluate.py
│   └── probe/                   what has a network learned about the market?
├── visualize/                   charts
├── bench/                       speed measurements
└── test/                        the JAX tests
```

The config folder is `$CDA_CONFIG_DIR` if set, else the repository's `config/`, else the copy packed with an installed package. A folder counts only if it holds `train_config.json`.

## 2.3 The state of one market

```mermaid
classDiagram
    class EnvState {
        book, accs, liq, tape
        obs: observation history
        exo: background market
        market: drawn rule and fees
        last_price, t_step, horizon
        done, drawdown
        step_nav, has_step_nav
    }
    class Book {
        price, qty, owner, oid, time
        clock, next_oid
        overflow, batch_sign
    }
    class Accounts {
        cash, cash_on_hold
        position_val, cost_basis
        net_position, entry_vwap
        nav, prev_nav, max_nav, init_nav
        fees_paid, realised_pnl
        maker_rate, taker_rate
    }
    class Liq {
        steps_left
        step counters
    }
    class Tape {
        last print
        trades since the last frame
    }
    EnvState --> Book
    EnvState --> Accounts
    EnvState --> Liq
    EnvState --> Tape
```

- **Book.** Each side is a row of slots. A slot holds a price in ticks, a quantity in contracts, an owner, an order number and a time stamp; quantity 0 means empty. Sorting by price, then stamp, gives the matching order ([03](03_matching_engine.md)).
- **Accounts.** One entry per trader, agents first and background traders after them. Money is `int64` in units of 10^-8, so conservation is exact ([04](04_accounting.md)).
- **Tape.** The step's trades, read by the mark price and the trade-flow features, then cleared.
- **Market.** Present only under `market_variety`: the matching rule and fees drawn at reset.

## 2.4 One step

`step_core` in [`exchg_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exchg_helper.py) does this, in this order:

```mermaid
flowchart TD
    A["1. Decode<br/>every action, against the book before any order"] --> B
    B["2. Background traders<br/>value moves, makers requote, takers decide<br/>(only if switched on)"] --> C{"3. Clearing mode"}
    C -->|sequential| C1["Orders match one by one,<br/>in a random order"]
    C -->|batch| C2["Orders queue, then<br/>all clear at one price"]
    C1 --> D
    C2 --> D["4. Mark and liquidate<br/>mark all accounts, close out those below margin,<br/>mark again, record NAV peaks"]
    D --> E["5. Next frame<br/>snapshot of the book joins the history"]
    E --> F["6. Results<br/>reward, observation, bankruptcy, info"]
```

- **Nobody reacts within a step.** All actions are decoded against the same book, before the first order.
- **The arrival order stands in for latency.** It is a fresh random permutation of the traders that act.
- **The reward comes after liquidation.** On the last step the terminal valuation replaces the NAV ([07](07_reward_function.md)).
- **Money is checked.** Each step reports `nav_residual`: all NAVs plus fees minus the starting cash. It must be 0.

## 2.5 The end of an episode

An agent whose NAV reaches 0 is terminated on that step, its orders are pulled, and the others continue. The episode ends when all agents are bankrupt or at the horizon, where every remaining agent is terminated. The environment never truncates.

## 2.6 Many markets at once

```mermaid
flowchart LR
    S["B states"] --> SB["step_batch"]
    A["B sets of actions"] --> SB
    SB --> O["B sets of observations,<br/>rewards and info"]
    SB --> Q{"Ended?"}
    Q -->|no| S
    Q -->|"yes: reset at once"| S
```

`step_auto` steps one market and resets it if it ended; `step_batch` applies that to a batch, so no market waits for another. Training starts the markets at different points of their episodes, so that they do not all end together.

Speed grows with the batch and falls with the book's capacity; the figures are in [34](34_port_build_record.md#speed).

## 2.7 One training iteration

```mermaid
sequenceDiagram
    participant D as Run loop (train.py)
    participant T as Trainer
    participant E as Markets
    participant L as League
    D->>T: networks, opponents, market states
    T->>E: play train_batch_size steps
    E-->>T: what each seat saw, did and earned
    T->>T: advantages, then PPO epochs per trainable network
    T-->>D: new networks, returns, checks
    D->>L: is a network good enough to freeze?
    L-->>D: opponents for the next iteration
    D->>D: log, check money, save a checkpoint
```

Every seat is played by a **module**: a network in training, a frozen champion, or a random baseline. The league runs in plain Python between iterations, but it only changes arrays, so a promotion compiles nothing ([08](08_self_play_league.md)).

The network is an `mlp` actor and critic. It has one categorical output for each of the four discrete action parts, with impossible categories masked, and a Beta distribution for the size.

## 2.8 Where values come from

Every value is in `config/` and read by `config_loader`: the environment's defaults in `env_defaults.json`, the training run's in `train_config.json`, and layouts, network and JAX settings in `tunable_constants.json` ([18](18_configuration.md)).

## 2.9 Main dependencies

| Piece | What |
| --- | --- |
| Arrays and compilation | `jax==0.12.1`, 64-bit mode on |
| Optimiser | `optax==0.2.9` (Adam) |
| Charts and records | matplotlib, pandas, pyarrow (optional) |
| Tests | pytest |
