# Plan: a JAX version with gym-CDA's behavior and file structure

Written 2026-12-21 by Claude Code at the owner's request. **Status: proposed, not started.** Nothing in this plan is built. The owner decided all four open questions on 2026-12-21 (section 9). Marks: (read) = read from the code and docs on 2026-12-21; (inferred) = reasoning, not measured.

The aim is a JAX implementation that behaves like gym-CDA and has the same folder and file layout, so that a reader who knows one can find their way in the other. The package this repository has today, `cda_selfplay`, is a different design: a market built for the research plan, with a hidden value, need traits and a three-head action. [stage1b.md](stage1b.md) sections 9 and 10 list the differences component by component.

## 1. What "the same" means

- **File structure.** The same folders and file names, the same responsibilities, the same config keys. Classes become pure functions on array state, because `jit` needs them. The class shapes are not the same.
- **Behavior.** Given the same config, seeds and random draws, a JAX step returns the same observation, reward, done flags and info as gym-CDA. Every random draw (arrival order, horizon, exogenous noise) is an explicit input to the step, which is what makes exact equality testable.
- **Training.** RLlib and JAX PPO cannot be bit-identical. "The same" there means the same loss, advantage and masking arithmetic on the same batch, within float tolerance, and comparable learning curves.

## 2. Target layout

A new top-level package, `gym_continuousDoubleAuction_jax/`, at the repository root beside `gym_continuousDoubleAuction/` (decided; the name is a working name), mirrors gym-CDA's tree (read: `envs/` 7,874 lines, `train/` about 15,000, 122 test files):

| gym-CDA | JAX mirror | What exists today in `cda_selfplay` |
| --- | --- | --- |
| `envs/orderbook/` (order, orderlist, ordertree, orderbook) | `envs/orderbook/`: an array book with modify, cancel, batch clearing | `book.py`, 171 lines: submit, cancel by id or owner, FIFO and pro-rata |
| `envs/account/` (account, cash_processor, calculate) | `envs/account/` | none: a `cash` and `pos` array pair inside `market.py` |
| `envs/agent/trader.py` | `envs/agent/trader.py`: approval, escrow, self-match prevention | none |
| `envs/exchg/` (action_helper, state_helper, reward_helper, liquidation_helper, done_helper, info_helper, exogenous, terminal_value, venue) | the same file names | inside `market.py` |
| `envs/continuousDoubleAuction_env.py`, `settings.py`, `layout_version.py` | the same | `market.py`, `config.py` |
| `config/*.json`, `config_loader.py` | reads the same root `config/*.json` through the same rule, with no copy, so the defaults cannot drift; a JAX-only setting is a new key in those files (AGENTS.md rule 1) | `config/core_market.json`, `config.py` |
| `train/` (algorithms, model and encoders, action_dist, action_mask, callbk league, checkpoint, evaluate, probe) | `train/` | `ppo.py`, `stage2.py` |
| `visualize/`, `CDA_rand.py` | the same, reading the shared episode record | none |
| `test/` | `test/`, one file for each gym-CDA file | `tests/` |

## 3. Phases

Each phase ends with its differential tests passing (section 4) before the next starts.

1. **Phase 0: scaffold.** The package, the config loader, the money representation (section 9, decision 2), and the test harness with golden fixtures generated once from gym-CDA. Money is `int64`, so the money arrays need JAX's 64-bit mode; measuring what that costs on the GPU is a Phase 0 task, and the divergence register (section 8) is created here.
2. **Phase 1: order book.** Extend the existing book with modify (cancel, then reprocess), cancel, the own-order ranking, FIFO and pro-rata (1a); then batch clearing (1b), which needs the trader's affordability callback. `test_jax_book.py` is the model. The multiple-orders-per-level flag belongs to the trader, not the book, so it moves to Phase 2.
3. **Phase 2: account and trader.** Escrow and cash on hold, cost basis, `entry_vwap`, realised P&L, maker and taker fees, order approval (`can_pay_at_clearing`), self-match prevention, and mark to market.
4. **Phase 3: exchange.** Arrival order, the five-head action decode, the observation (233 floats in `grid` mode, 305 in `levels`, history frames and the 41-float private block), the six reward terms, bankruptcy per trader, `market_adl` and `gradual_adl` liquidation, the `terminal_valuation` modes, the info dict, and the exogenous traders.
5. **Phase 4: env wrapper.** `reset`, `step`, auto-reset, `vmap` batching, the horizon draw, and a `CDA_rand` equivalent as the smoke run.
6. **Phase 5: training, a faithful port of the league.** PPO, the action distribution and mask, the encoders; then league self-play (trainable policies, frozen baselines, champion promotion with its guards and cooldown), checkpoints with the layout stamp, and the episode-record writer. RLlib-only features are not ported by default (section 8).
7. **Phase 6: tooling and docs.** `visualize` and the probes read the shared episode-record format; docs mirror gym-CDA's numbered documents.
8. **Phase 7: the research layer (decided).** The current `cda_selfplay` market is kept, and rebuilt as optional config layers over the new engine: the hidden value, signals, need traits, the three-head action, and the K1 and Stage 2 machinery. They are off by default, so the default behavior is gym-CDA's.

## 4. How "the same behavior" is verified

- **One-to-one differential tests.** Each JAX test file mirrors a gym-CDA one. It feeds seeded inputs and the same explicit random draws to both and asserts equal outputs. The book test and `test_accounting_vs_envs.py` already work this way; since #549 they read the RLlib reference's outputs from frozen fixtures ([tests/fixtures/](../tests/fixtures/README.md)) instead of running it.
- **Golden fixtures.** The oracle outputs are generated once from gym-CDA and stored, so the JAX tests do not need Ray at run time and Ray can be removed later without losing the oracle.
- **Money exactness.** Money is held in integer ticks with fees at a fixed integer scale, so gym-CDA's `Decimal` exactness becomes exact equality, not a tolerance. The `float32` residual of at most 0.5 ticks measured in [stage1b.md](stage1b.md) section 2 goes away.
- **Gates.** Order book on random streams; the ledger over random action streams; a 100-step env comparison across seeds; then loss, advantage and mask unit tests; then learning-curve comparison on a small config.

## 5. Risks

- **Fixed shapes.** Variable order counts, modify slots and the liquidation cascade need bounded loops and masks.
- **Speed.** [jax_benchmark.md](jax_benchmark.md) section 3 guessed a 2 to 5 times slowdown for a full port (inferred, unmeasured), which would still leave about 10 to 25 times gym-CDA's speed at the benchmark's settings.
- **Platform.** GPU JAX runs only under WSL2.
- **Two implementations to keep equal.** The golden fixtures and CI tests are what stop them drifting.
- **RLlib-only features** (callbacks, the connector pipeline, checkpoint formats) have no JAX equivalent and need design, not translation.
- **Evidence.** The Stage 1 and Stage 2 results rest on the current market. They are not affected while `cda_selfplay` stays, and they are not reproduced by the new package until Phase 7.

## 6. Progress

| Phase | State |
| --- | --- |
| 0. Scaffold | **Done 2026-12-21** ([phase0.md](../../../gym_continuousDoubleAuction_jax/docs/phase0.md)): the package, the money scale in config, integer fees equal to gym-CDA's, a golden-fixture harness, the divergence register, and the 64-bit cost |
| 1a. Order book, the sequential engine | **Done 2026-12-21** ([phase1.md](../../../gym_continuousDoubleAuction_jax/docs/phase1.md)): process, cancel, modify, FIFO and pro-rata, the own-order ranking, equal to gym-CDA on 4,000 seeded operations and 600 stored ones |
| 1b. Batch clearing | **Done 2026-12-21** ([phase1.md](../../../gym_continuousDoubleAuction_jax/docs/phase1.md)): the queue, the call auction with the affordability loop, the tick rule and the leftover rules, equal to gym-CDA on 240 seeded batches and 40 stored ones |
| 2a. The account ledger | **Done 2026-12-21** ([phase2.md](../../../gym_continuousDoubleAuction_jax/docs/phase2.md)): fills (open, add, reduce, close, flip), escrow and release, fees, marking and NAV, equal to gym-CDA to the unit on 2,400 seeded steps |
| 2b-i. The trader's decisions | **Done 2026-12-21** ([phase2.md](../../../gym_continuousDoubleAuction_jax/docs/phase2.md)): the order choice, every term of the cash check, `order_approved`, the batch affordability rule, self-match prevention and cancel-all, equal to gym-CDA on 5 seeded worlds and 2 built ones |
| 2b-ii. Placing an order end to end and settling a batch | **Done 2026-12-21** ([phase2.md](../../../gym_continuousDoubleAuction_jax/docs/phase2.md)): `place_order`, `place_order_batched` and `settle_batch`, equal to gym-CDA on 2,400 sequential orders and 252 batch rounds, with the accounts compared to the unit after every order |
| 3a. Action decoding | **Done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): the five heads decoded to side, type, size, price and slot, the action mask, the arrival order, in the grid book mode |
| 3b. The observation (`state_helper`, 1,162 lines), including the levels book mode | **3b-i and 3b-ii done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): the public observation (snapshot, frames, the stack), the private block, the trade tape and the bounds, in the grid mode; 3b-iii (the levels mode) not started |
| 3c. Reward, bankruptcy, terminal valuation | **Done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): the six-term reward, the bankruptcy status with its cancels, the book and settlement valuations |
| 3d. Liquidation | **Done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): the trigger, the bankruptcy price, the book close-out, pro rata ADL, the gradual mode, the cascade |
| 3e. The info dict, the exogenous traders | **Done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): the info record, the fundamental, makers, informed and noise takers, the replay trader |
| 3f. The step: mark price, marking, the order of work in a step | **Done 2026-12-21** ([phase3.md](../../../gym_continuousDoubleAuction_jax/docs/phase3.md)): `reset` and `step` with sequential and batch clearing, the background traders, liquidation, both valuations, the outputs agent by agent. Phase 3 is done except 3b-iii (the levels mode) |
| 4. Env wrapper | **Done 2026-12-21** ([phase4.md](../../../gym_continuousDoubleAuction_jax/docs/phase4.md)): `reset`, `step`, `step_auto`, `sample_action`, batching under `vmap`, a scanned rollout, the layout stamp, `CDA_rand` |
| 5a. The policy (`mlp` network, action distribution, mask) | **Done 2026-12-21** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md), which splits Phase 5 into 5a to 5f) |
| 5b. PPO (GAE, the loss, schedules, Adam) | **Done 2026-12-21** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md)) |
| 5c. Rollouts and the update loop | **Done 2026-12-22** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md)) |
| 5d. The league (promotion, eviction, sidecar, the opponent draw) | **Done 2026-12-22** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md)) |
| 5e. Checkpoints and the episode record | **Done 2026-12-22** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md)) |
| 5f. The run driver, evaluation, activity and NAV audit | **Done 2026-12-22** ([phase5.md](../../../gym_continuousDoubleAuction_jax/docs/phase5.md)) |
| 6a. `visualize/` | **Done 2026-12-22** ([phase6.md](../../../gym_continuousDoubleAuction_jax/docs/phase6.md)) |
| 6b. The probe harness | **Done 2026-12-22** ([phase6.md](../../../gym_continuousDoubleAuction_jax/docs/phase6.md)) |
| 6c. Docs | **Done 2026-12-22** ([map.md](../../../gym_continuousDoubleAuction_jax/docs/map.md)) |
| 7a. The hidden value (the research layer's first overlay) | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md), which splits Phase 7 into 7a to 7h) |
| 7b. Signals, and the overlay mechanism | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7c. Need traits | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7d. Settlement at the hidden value | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7e. The three-head action | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7f-i. Per-episode ranges and capital | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7f-ii. Per-episode fees, tiers and the matching draw | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7f-iii. Random seats and sitting out | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7g-i. The instruments that read arrays | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7g-ii. The exchange's record, the census over it, known truth | **Done 2026-12-22** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7h-i. The K1 training check | **Done 2026-12-23** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |
| 7h-ii. Stage 2 | **Done 2026-12-23** ([phase7.md](../../../gym_continuousDoubleAuction_jax/docs/phase7.md)) |

## 7. What the plan does not promise

- **Bit-identical training.** Two PPO implementations on two numerical stacks will not produce the same weights. Section 1 says what is promised instead.
- **Every RLlib feature.** See section 8.
- **The Stage 1 and Stage 2 results.** They stay with `cda_selfplay` until Phase 7 reproduces them.

## 8. Differences from gym-CDA: the divergence register

**RLlib-only features are not ported unless they are needed, or a JAX alternative is more efficient.** Callbacks become plain hooks around the training loop; the connector pipeline is not needed, because observation and action transforms are pure functions; env runners and remote workers become `vmap` batching; the checkpoint format is the package's own (the layout stamp and `league_state.json` content are kept, so a stamp refuses a mismatched layout by name). Anything else RLlib supplies is added only when a need appears.

**Every place the JAX version behaves differently from gym-CDA is recorded, with the reason.** A register, `docs/parity_divergences.md` in the new package, is created in Phase 0. Each phase adds its entries before it merges; an entry has:

| Field | Content |
| --- | --- |
| Component | the gym-CDA file and its JAX counterpart |
| gym-CDA behavior | what gym-CDA does |
| JAX behavior | what the JAX version does instead |
| Why | the reason: a JAX constraint, a feature not needed, or a more efficient alternative |
| Effect | what a user or a result can notice, if anything |
| Pinned by | the test that holds the difference in place, so it cannot widen unseen |
| Status | open, accepted by the owner, or closed |

A difference found by a differential test that is not in the register is a bug until it is entered or fixed. Differences expected now (inferred, to be confirmed by the tests):

| Expected difference | Why |
| --- | --- |
| Random number streams differ from numpy's | JAX has its own generator; the differential tests pass the draws in, so the step itself is equal |
| Integer division where gym-CDA's `Decimal` keeps 28 digits (pro-rata liquidation shares, ratios) | Money is integers; the rounding rule is written down and the gap is at most one money unit |
| RLlib callbacks, connectors, env runners and the checkpoint format are replaced, not ported | Section 8's rule above |
| GPU runs only under WSL2 | JAX's CUDA support on this machine |
| Speed | Not a behavior, but recorded with its measurement (inferred 2 to 5 times slower than the benchmark) |

## 9. Decisions

| # | Question | Answer |
| --- | --- | --- |
| 1 | Location and name | **Decided 2026-12-21:** a new top-level package, `gym_continuousDoubleAuction_jax/` (working name) |
| 2 | Money scale | **Accepted 2026-12-21:** `int64` counts of 10^-8 of a tick-contract, see below |
| 3 | The current research market (`cda_selfplay`) | **Decided 2026-12-21:** kept, as the Phase 7 overlays |
| 4 | Training scope | **Decided 2026-12-21:** Phase 5 is a faithful port of the league |

**Money scale.** The scale is the size of the smallest money unit the JAX version stores, so that money can be integers and equality with gym-CDA's `Decimal` is exact, not within a tolerance. gym-CDA's money is not all whole ticks: a fee is `notional x bps / 10^4` with the rate a decimal in the config, a mark at the book's midpoint is a half tick, and `terminal_haircut` is a fraction. The decision is to store money as `int64` counts of 10^-8 of a tick-contract (the headroom figures are inferred, not measured):

- this holds fee rates with up to four decimals in basis points exactly;
- the largest value is about 9 x 10^10 tick-contracts against the default 10^6 of starting cash, about 10^5 times of headroom;
- the config loader refuses, at load time, a fee rate with more decimals than the scale holds and any starting cash that could overflow.

A different scale later (for example 10^6, which holds two decimals of basis points) would change only the constant and that check.
