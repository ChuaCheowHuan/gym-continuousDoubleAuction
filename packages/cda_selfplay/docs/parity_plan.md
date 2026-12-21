# Plan: a JAX version with gym-CDA's behavior and file structure

Written 2026-12-21 by Claude Code at the owner's request. **Status: proposed, not started.** Nothing in this plan is built. The four decisions in section 6 are the owner's and are open. Marks: (read) = read from the code and docs on 2026-12-21; (inferred) = reasoning, not measured.

The aim is a JAX implementation that behaves like gym-CDA and has the same folder and file layout, so that a reader who knows one can find their way in the other. The package this repository has today, `cda_selfplay`, is a different design: a market built for the research plan, with a hidden value, need traits and a three-head action. [stage1b.md](stage1b.md) sections 9 and 10 list the differences component by component.

## 1. What "the same" means

- **File structure.** The same folders and file names, the same responsibilities, the same config keys. Classes become pure functions on array state, because `jit` needs them. The class shapes are not the same.
- **Behavior.** Given the same config, seeds and random draws, a JAX step returns the same observation, reward, done flags and info as gym-CDA. Every random draw (arrival order, horizon, exogenous noise) is an explicit input to the step, which is what makes exact equality testable.
- **Training.** RLlib and JAX PPO cannot be bit-identical. "The same" there means the same loss, advantage and masking arithmetic on the same batch, within float tolerance, and comparable learning curves.

## 2. Target layout

A new package, `gym_continuousDoubleAuction_jax/` (the name and place are decision 1), mirrors gym-CDA's tree (read: `envs/` 7,874 lines, `train/` about 15,000, 122 test files):

| gym-CDA | JAX mirror | What exists today in `cda_selfplay` |
| --- | --- | --- |
| `envs/orderbook/` (order, orderlist, ordertree, orderbook) | `envs/orderbook/`: an array book with modify, cancel, batch clearing | `book.py`, 171 lines: submit, cancel by id or owner, FIFO and pro-rata |
| `envs/account/` (account, cash_processor, calculate) | `envs/account/` | none: a `cash` and `pos` array pair inside `market.py` |
| `envs/agent/trader.py` | `envs/agent/trader.py`: approval, escrow, self-match prevention | none |
| `envs/exchg/` (action_helper, state_helper, reward_helper, liquidation_helper, done_helper, info_helper, exogenous, terminal_value, venue) | the same file names | inside `market.py` |
| `envs/continuousDoubleAuction_env.py`, `settings.py`, `layout_version.py` | the same | `market.py`, `config.py` |
| `config/*.json`, `config_loader.py` | the same files and keys, read the same way (AGENTS.md rule 1) | `config/core_market.json`, `config.py` |
| `train/` (algorithms, model and encoders, action_dist, action_mask, callbk league, checkpoint, evaluate, probe) | `train/` | `ppo.py`, `stage2.py` |
| `visualize/`, `CDA_rand.py` | the same, reading the shared episode record | none |
| `test/` | `test/`, one file for each gym-CDA file | `tests/` |

## 3. Phases

Each phase ends with its differential tests passing (section 4) before the next starts.

1. **Phase 0: decisions and scaffold.** The package, the config loader, the money representation, and the test harness with golden fixtures generated once from gym-CDA.
2. **Phase 1: order book.** Extend the existing book with modify (cancel, then reprocess), cancel by owner and by slot, the own-book view, batch clearing, the multiple-orders-per-level flag, FIFO and pro-rata. `test_jax_book.py` is the model.
3. **Phase 2: account and trader.** Escrow and cash on hold, cost basis, `entry_vwap`, realised P&L, maker and taker fees, order approval (`can_pay_at_clearing`), self-match prevention, and mark to market.
4. **Phase 3: exchange.** Arrival order, the five-head action decode, the observation (233 floats in `grid` mode, 305 in `levels`, history frames and the 41-float private block), the six reward terms, bankruptcy per trader, `market_adl` and `gradual_adl` liquidation, the `terminal_valuation` modes, the info dict, and the exogenous traders.
5. **Phase 4: env wrapper.** `reset`, `step`, auto-reset, `vmap` batching, the horizon draw, and a `CDA_rand` equivalent as the smoke run.
6. **Phase 5: training.** PPO, the action distribution and mask, the encoders; then league self-play, champions, checkpoints and the episode-record writer.
7. **Phase 6: tooling and docs.** `visualize` and the probes read the shared episode-record format; docs mirror gym-CDA's numbered documents.
8. **Phase 7: the research layer.** The hidden value, signals, need traits, and the K1 and Stage 2 machinery return as optional config layers over the new engine, off by default, so the default behavior is gym-CDA's.

## 4. How "the same behavior" is verified

- **One-to-one differential tests.** Each JAX test file mirrors a gym-CDA one. It feeds seeded inputs and the same explicit random draws to both and asserts equal outputs. The book test and `test_accounting_vs_envs.py` already work this way.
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

## 6. Decisions for the owner

1. **Location and name:** a new top-level package, or under `packages/`?
2. **Money scale:** the integer unit for fees (gym-CDA stores rates as `Decimal` basis points, so the scale must cover them exactly).
3. **The current research market** (`cda_selfplay`): keep it as the Phase 7 overlay, or retire it? Its evidence depends on it.
4. **Training scope:** is Phase 5 a faithful port of the league, or only PPO plus champions?
