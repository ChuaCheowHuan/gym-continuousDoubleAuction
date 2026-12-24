# 2. Architecture

How gym-CDA is built: the layers, the package tree, the state a market carries, one step from the
actions to the next observation, how a batch of markets runs, and how a training iteration uses it.
Paths are inside [`gym_continuousDoubleAuction_jax/`](../gym_continuousDoubleAuction_jax/README.md).

The RLlib implementation's architecture (its mixin chain, the RLlib env runners, callbacks and
connectors) is in [deprecated/docs/02_architecture.md](../deprecated/docs/02_architecture.md). Each
place where the two differ is an entry of the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md).

---

## 2.1 The system at a glance

Two ideas shape the code.

1. **State is arrays, a step is a function.** Nothing in the environment holds mutable Python
   objects. A market is an `EnvState`, a tree of arrays (the book, the accounts, the liquidation
   state, the tape, the observation history, the counters), and `step(cfg, state, action, ...)`
   returns a new one. So `jax.jit` compiles a step into one device program, and `jax.vmap` runs a
   batch of independent markets in lockstep.
2. **Every random draw is an argument.** A step takes a key, and splits it for the arrival order,
   the background traders and the research layer. The same key and the same state give the same
   step, on any device.

```mermaid
flowchart LR
    CFG["config/*.json"] --> XC["ExchgConfig<br/>(static: shapes, modes)"]
    XC --> ENV["continuousDoubleAuctionEnv<br/>reset · step · step_batch"]
    K["PRNG key"] --> ENV
    ENV <--> ST["EnvState<br/>book · accs · liq · tape · obs · counters"]
    ENV --> OUT["StepOut<br/>obs · reward · terminated · info"]
    OUT --> RO["train/rollout.py<br/>a batch of markets"]
    RO --> UP["train/update.py · ppo.py · gae.py<br/>PPO in JAX"]
    UP --> LG["train/callbk/league.py<br/>champions · matchmaking · gate"]
    LG -->|"opponents (arrays)"| RO

    classDef cfg fill:#49515F,stroke:#2F353F,color:#fff
    classDef env fill:#0E6F58,stroke:#0A5242,color:#fff
    classDef learn fill:#2E4986,stroke:#1F3366,color:#fff
    class CFG,XC,K cfg
    class ENV,ST,OUT env
    class RO,UP,LG learn
```

`ExchgConfig` is read from `config/` once and is static: it fixes every array shape (the number of
agents and background traders, the book's capacity, the observation width) and every mode (the
clearing mode, the terminal valuation). Changing it means compiling again. What varies between
episodes (the price anchor, the horizon, a drawn matching rule and fees under `market_variety`) is
in the state, so it is traced and costs no recompilation.

## 2.2 The package tree

```text
gym_continuousDoubleAuction_jax/
├── CDA_rand.py                    random agents, no learning; --envs N runs a batch
├── config_loader.py               reads the root config/ (through the deprecated package's loader, for now)
├── envs/
│   ├── continuousDoubleAuction_env.py   the environment: reset, step, step_auto, step_batch, rollout
│   ├── layout_version.py          the observation and action layout stamp a checkpoint carries
│   ├── orderbook/orderbook.py     the book as arrays: matching, cancel, modify, batch clearing
│   ├── account/                   Accounts (arrays, one entry per trader), integer money (money.py)
│   ├── agent/trader.py            order approval, escrow, self-match prevention, settling fills
│   ├── exchg/
│   │   ├── exchg_helper.py        ExchgConfig, EnvState, reset, step_core: the step itself
│   │   ├── action_helper.py       decoding the five heads, the arrival order, the action mask
│   │   ├── state_helper.py        the observation: grid snapshot, market scalars, stacking, private block
│   │   ├── reward_helper.py       the six-term reward
│   │   ├── done_helper.py         bankruptcy and the horizon
│   │   ├── liquidation_helper.py  margin, book close-out, ADL, gradual liquidation
│   │   ├── terminal_value.py      the terminal valuation (liquidation or settlement)
│   │   ├── info_helper.py         the info record
│   │   ├── exogenous.py           the background market (31)
│   │   └── tape.py                the recent trades, as a fixed buffer
│   └── research/                  the optional research overlays, off by default
├── train/
│   ├── cli.py, train.py           the run driver: build, restore, iterate, checkpoint
│   ├── trainer.py                 one iteration: collect, then update every trainable module
│   ├── rollout.py                 a batch of markets played by trainable, frozen and random modules
│   ├── gae.py, ppo.py, update.py  advantages, the PPO loss, minibatches and Adam (optax)
│   ├── model/                     the mlp policy, the action distribution and mask, the obs layout
│   ├── callbk/                    the league, its gate and Elo, activity, NAV audit, capacity counters
│   ├── checkpoint.py, episode_record.py, progress.py, evaluate.py
│   └── probe/                     the reward-free probe (23)
├── visualize/                     the charts (the episode charts copied from the deprecated package)
├── bench/                         steps per second, and where a step spends its time
└── test/                          969 tests (10)
```

The tree mirrors the RLlib package's file by file, so a reader of one finds the other. The JAX
package's [map](../gym_continuousDoubleAuction_jax/docs/map.md) has the correspondence.

## 2.3 The state of one market

```mermaid
classDiagram
    class EnvState {
        book: Book
        accs: Accounts
        liq: Liq
        tape: Tape
        obs: ObsState
        last_price
        t_step
        horizon
        done
        drawdown
        step_nav, has_step_nav
        exo: ExoState
        res: research state
        market: Market
    }
    class Book {
        price, qty, owner, oid, time [2, C]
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
    class Market {
        rule
        maker_bps, taker_bps
        maker_rate, taker_rate
    }
    EnvState --> Book
    EnvState --> Accounts
    EnvState --> Liq
    EnvState --> Market
```

- **The book** is two arrays of `C` slots (`jax_exchange.book_capacity`, 64 by default), one row
  per side. A slot holds a price in integer ticks, a quantity in integer contracts, its owner, an
  order id and a time stamp. An empty slot has quantity 0. Matching orders by price, then stamp,
  gives price-time priority ([03](03_matching_engine.md)).
- **The accounts** are one `Accounts` with an entry per trader: the agents first, then any
  background traders. Money is `int64` in units of 10^-8 (`envs/account/money.py`), so every
  credit has a matching debit and conservation is exact ([04](04_accounting.md)).
- **`overflow`** counts orders dropped because their side of the book was full, and `batch_sign`
  is the tick rule's state for batch clearing.
- **The tape** is a fixed buffer of the step's prints, read by the mark, the last price and the
  trade-flow features, then consumed.
- **`market`** is present only under `market_variety`: the matching rule and fees drawn at reset.
  Otherwise it is `None` and the configured values are used.

## 2.4 One step

`step_core` in [`exchg_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exchg_helper.py)
runs six phases. Each is a function of arrays. The loop over orders is a `jax.lax.fori_loop`,
and every branch that depends on data is a `jnp.where` or a `jax.lax.cond`.

```mermaid
flowchart TD
    A["1 · Decode<br/>each agent's five heads against the book as it stands:<br/>order type, side, size, price, slot (action_helper.decode)"] --> B
    B["2 · Background traders<br/>the fundamental moves, the makers requote,<br/>the takers decide (exogenous, if on)"] --> C
    C["3 · Orders reach the book<br/>in a random permutation of the acting traders (exec_sequence):<br/>sequential: match each at once · batch: queue, then clear at one price"] --> D
    D["4 · Mark, liquidate<br/>mark every account, close out any below maintenance margin,<br/>record the NAV peak"] --> E
    E["5 · Next frame<br/>the grid snapshot and market scalars, pushed onto the history"] --> F
    F["6 · Per agent<br/>observation, reward, bankruptcy (orders pulled), info;<br/>terminal valuation on the horizon step"]

    classDef p fill:#2E4986,stroke:#1F3366,color:#fff
    class A,B,C,D,E,F p
```

The order of phases matters, and matches the RLlib implementation:

- Actions are decoded against the book **before** any order of the step reaches it. Every agent
  sees the same snapshot, so nobody reacts within the step to another's order.
- The arrival order is a permutation drawn from the step's key, over the traders that act this
  step. It stands in for latency: who gets there first is random.
- Marking happens once, after every order. Liquidation reads the marked accounts, and a close-out
  re-marks them.
- The reward reads the accounts after liquidation, and the terminal valuation replaces the NAV on
  the horizon step ([07](07_reward_function.md)).
- After every step the exchange computes `nav_residual`: the sum of NAVs, plus fees, minus the
  starting cash, in integer units. It is 0 when money is conserved, and the trainer's audit stops
  a run on any other value.

## 2.5 Episode end

An agent whose NAV reaches 0 is terminated on that step: its resting orders are pulled and it stops
acting. The episode ends when every agent is bankrupt, or on the horizon step, where every agent
still in the episode is terminated (#506). The horizon is `max_step`, or a length drawn at reset
when `episode_length_mode` is `random`. Nothing is truncated by the environment
([`done_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/done_helper.py)).

## 2.6 Many markets at once

```mermaid
flowchart LR
    K["keys [B]"] --> RB["reset_batch<br/>vmap(reset)"]
    RB --> S["states [B]"]
    S --> SB["step_batch<br/>vmap(step_auto)"]
    A["actions [B, agents]"] --> SB
    SB --> O["obs, reward, terminated, info [B, ...]"]
    SB -->|"an ended market resets at once"| S
```

`step_auto` steps one market and, if the episode ended, resets it with the next key, so a batch
never waits for its slowest member. `step_batch` is `vmap` of it. The trainer collects
`train_batch_size` steps over `num_envs` markets (`jax_train.num_envs`, 64 by default), and staggers
their clocks at the start of a run so their episodes do not all end on the same step (#503).

Measured on an RTX 4060: about 135,000 environment steps per second at 4,096 markets, against 1,815
for the RLlib implementation ([phase4](../gym_continuousDoubleAuction_jax/docs/phase4.md)). The
cost of a step grows with the book's capacity: at 4,096 markets it is 157 ms at 256 slots, 49 ms at
64 and 32 ms at 32.

## 2.7 A training iteration

```mermaid
sequenceDiagram
    participant D as train.py (host)
    participant T as trainer.iteration
    participant R as rollout (device)
    participant U as update (device)
    participant L as League (host)
    D->>T: params, opponents, states
    T->>R: play train_batch_size steps over num_envs markets
    R-->>T: trajectories per seat
    T->>U: GAE, standardised advantages, num_epochs of minibatches, Adam
    U-->>T: new parameters of each trainable module
    T-->>D: returns, activity, NAV residuals
    D->>L: assess: promote a candidate? (threshold, then the head-to-head gate)
    L-->>D: new opponent pool (arrays)
    D->>D: checkpoint every chkpt_freq iterations
```

Every agent seat is played by a module: a trainable network (the first `num_trained_agents` seats),
a frozen champion, or the uniform random baseline. The league is plain Python between iterations,
but what it changes in the rollout is arrays (a pool of parameter sets and an index per seat), so a
promotion recompiles nothing ([08](08_self_play_league.md)). The policy is an `mlp` actor and critic,
with a categorical head for each of the four discrete actions (the category masked to what is
possible) and a Beta size head
([`model_handler.py`](../gym_continuousDoubleAuction_jax/train/model/model_handler.py)).

## 2.8 Where values come from

Every value is read from `config/` by `config_loader` (AGENTS.md rule 1): the environment from
`env_defaults.json` and the `environment` group of `train_config.json`, the structure (observation
and action layout) from `tunable_constants.json`, and the JAX-only settings from its `jax_*` groups
(`jax_exchange`, `jax_train`, `jax_policy`, `jax_league`, `jax_market_presets`). Both
implementations read the same files, so a default cannot differ between them
([18](18_configuration.md)).

## 2.9 Tech stack

| Piece | What |
|---|---|
| Arrays, compilation, batching | `jax==0.12.1` (`jit`, `vmap`, `lax.fori_loop`, `lax.cond`), 64-bit mode on at import |
| Optimiser | `optax==0.2.9` (Adam, gradient clipping) |
| Money | `int64` units of 10^-8; prices in integer ticks, quantities in integer contracts |
| Config | the root `config/*.json`, read through the loader |
| Records | `progress.jsonl` per iteration, a checkpoint per `chkpt_freq` iterations, the per-step episode record |
| Charts | matplotlib, through `visualize/` |
| Tests | pytest, 969 tests, CPU; compared against the deprecated RLlib package step by step where both have the behaviour ([10](10_testing.md)) |
