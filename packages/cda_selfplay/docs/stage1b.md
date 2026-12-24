# Stage 1b: the core market in JAX

Decision 25 (2026-12-18): the core is built in JAX on the GPU, and gym-CDA with RLlib is preserved unchanged as the reference implementation, the equivalence oracle for the order book, and a fallback. Written by Claude Code, the owner's choice under P16.

Stage 1b is built in three parts:

| Part | What | Status |
| --- | --- | --- |
| **1. The market and its checks** | The core market in JAX, its config, and the Stage 1b market checks | **Done (this file)** |
| 2. The instruments | Census, probes, plasticity monitors, alarms, stylized facts, trade floor ([instruments.md](instruments.md)) | **Done (section 7)** |
| 3. The training loop | The core PPO loop (L0.1) on this market, which must reproduce the told-value seat's earnings before any counted run | **Done (section 8): the K1 check passes on 2 seeds** |

Marks: (measured) = from the tests and runs below; (inferred) = reasoning to be checked.

## 1. What is built

| File | What it is |
| --- | --- |
| [`cda_selfplay/config/core_market.json`](../cda_selfplay/config/core_market.json) | Every value of the core market. Python holds no defaults |
| [`cda_selfplay/config.py`](../cda_selfplay/config.py) | Reads it into a frozen dataclass. Unknown or missing keys raise, and every number is range-checked |
| [`cda_selfplay/book.py`](../cda_selfplay/book.py) | The JAX order book, checked fill for fill against gym-CDA's `OrderBook` ([jax_benchmark.md](jax_benchmark.md)) |
| [`cda_selfplay/market.py`](../cda_selfplay/market.py) | The core market: `reset`, `step`, `step_autoreset`, `observe`, `nav` |

The market, as the design's section 3 sets it:

- **Seats.** Up to 8 learning seats and 2 random seats. By default all take part. Each kind can instead be given a range: at each reset the number taking part is drawn from it, the seats chosen at random, and the rest sit out that episode (section 5).
- **Information.** A hidden value moves as a random walk with jumps, in ticks. Each learning seat draws a signal quality per episode (none 40%, low 40%, high 20%), and sees the value plus fresh noise each step: standard deviation 40 ticks for low, 8 for high.
- **Need.** Each seat carries its own traits in its reward: a quadratic inventory penalty with its own coefficient, and for half the seats a target position by a deadline.
- **Fees.** Retail-like: 0.40% for a resting order, 0.80% for a taking one.
- **Action.** Each learning seat chooses three things: a target position (11 bins over ±50), a bid offset and an ask offset (no quote, 1, 2, 3 or 5 ticks). Each turn it cancels its quotes, sends a market order toward its target (at most 20 contracts), then quotes 5 a side. No order may take a position past the cap of 50.
- **Random seats.** Each step, with a probability drawn per episode, a random seat replaces its order with a random limit or market order.
- **Episodes and settlement.** Episodes run 512 steps. At the end, the hidden value settles every position. Money is kept in ticks × contracts, relative to the start.
- **Observation.** 81 floats per learning seat:
  - book depth at 10 levels a side;
  - the touch, the last trade and the mid's drift;
  - the last 8 trades on the tape;
  - the seat's own position, cash, signal, signal quality, traits, deadline, the time left and the fees.

## 2. The Stage 1b market checks

[`tests/test_core_market.py`](../tests/test_core_market.py), 6 tests, pass on Windows (CPU JAX) and on the GPU in WSL2 (measured):

| Check (build plan, Stage 1b) | Result |
| --- | --- |
| Conservation | After every step of 16 random-play episodes: positions sum to zero; cash plus fees sums to zero within a fraction of a tick per fill (float32); no seat passes the cap; no order is dropped for lack of a book slot |
| An agent told the value profits (K1) | Over 32 episodes, against random seats, the told seat earned **+2,684 ticks** an episode, ± 502 standard error, after 1,360 of fees. That is +0.27% of its starting NAV. Every other seat lost: the best other seat averaged −5,062 |
| A random agent loses about the fees | A random seat loses 4,986 ticks an episode against 5,978 of fees. Its trading P&L before fees is +991 ± 329, which is 17% of its fees: half its orders rest, and they collect the spread from the random learning seats' market orders. The test asks for a net loss, with trading P&L within a quarter of the fees |
| The fee-to-edge rule | At the packaged settings, the value moves at least five round-trip taker fees over an episode on average (judge.md section 2) |
| Config | Unknown keys, out-of-range values and signal probabilities that do not sum to 1 all raise |

**The told seat's policy.** It buys only when the value is more than three taker fees above the reference price, sells only when it is that far below, and otherwise holds. A first version flattened inside that band. Every flattening trade has no edge and pays the fee, and the noisy mid crosses the band often, so that version lost 2,904 ticks an episode. Holding instead of flattening is what a told agent should do. The training loop in part 3 must reproduce this seat's earnings.

**Still to check in part 3.** The training loop reproduces the told-value seat's earnings.

**The JAX money against gym-CDA's `envs/account`.** [`tests/test_accounting_vs_envs.py`](../tests/test_accounting_vs_envs.py), 5 tests (measured 2026-12-20, CPU JAX). The same market-style orders (cancel quotes, a market order, two quotes) go through `market._apply` and through gym-CDA's `Trader.place_order` on a real `OrderBook`, under FIFO and pro-rata, with per-seat fee tiers. After every round, with every account marked at that round's price, each seat's position, fees paid and profit (`NAV - init_nav` against `cash + position x price`) agree, and each ledger conserves money on its own terms. The largest profit gap was 0.02 ticks on about 350,000 traded, which is float32 rounding. The ledgers differ by design (JAX has no escrow, cost basis or liquidation), so the test does not compare those fields. The test fails if the JAX maker fee is 1% off, if the taker fee ignores the seat's tier, or if the maker fee is left out of cash. Since 2026-12-25 (#549) gym-CDA's side is not run: the RLlib package is being removed, so its per-round positions, fees and profits are frozen in [`tests/fixtures/`](../tests/fixtures/README.md), made from the same package, and the test compares the JAX ledger to them (6 tests, the sixth checking the fixture holds every case).

**Why the JAX ledger has no cash on hold, cost basis or liquidation.** This reads the code (`market.py`, `_apply`, `step`); the owner's decision record, kept outside this repository, is not cited, so treat it as the code's reasoning and not as a quoted decision. gym-CDA's `Account` needs those three fields because it is a cash-and-margin ledger. The JAX market does the same job with less, and each field is replaced by something the market already has:

| gym-CDA field | What it is for there | What the JAX market has instead |
| --- | --- | --- |
| `cash_on_hold` | Reserves cash against resting orders, so a trader cannot spend cash it does not have | No cash limit. Cash is money relative to the start and can go negative. A seat's exposure is limited by its position cap, which no order may pass, and the cap scales with the seat's starting capital |
| `cost_basis` (with `position_val`) | Marks the open position to the market every step, to give NAV and the realised and unrealised split | Profit is `cash + position x price`. The test above shows this equals gym-CDA's `NAV - init_nav` at every mark, so the basis is bookkeeping that does not change the answer. Judge.md section 1 settles every position at the hidden value at the end |
| Liquidation and bankruptcy | Closes a trader who can no longer cover its position. A trader whose NAV reaches zero is terminated alone: its orders are cancelled and it stays out for the rest of the episode, while every other trader keeps trading. The episode as a whole ends only when every trader is out or the horizon is reached | Nothing to close. The position cap bounds what a seat can lose, an episode ends only at `episode_len`, and no seat is removed for losing |

**What this costs.** The JAX market is the same market for matching, fees and settlement, but not the same risk regime. Its seats never face a cash limit or a forced close-out, and the position cap is a blunter limit than margin. A policy trained or judged in JAX has not been tested against bankruptcy or liquidation pressure, which gym-CDA applies. A result that depends on that pressure needs a gym-CDA run, and the judge's Rule P&L line (liquidation, flattening) has no JAX counterpart. The money-equality test covers fills, fees, position and mark-to-market profit only; it does not cover this difference.

## 3. Speed

The core market alone, random play, 10 seats (measured; RTX 4060 in WSL2):

- 64 markets: **41,909 env steps a second**;
- 512 markets: **199,792 env steps a second**.

For comparison, gym-CDA's env alone runs at 1,151 a second with 8 agents ([stage1a.md](stage1a.md)). That makes the core market about 36 times faster with 64 markets, and 174 times faster with 512 (inferred from the two measurements).

**Since the per-episode settings were added (section 6), measured 2026-12-18:**

- 64 markets: 31,079 env steps a second;
- 512 markets: 144,162 env steps a second.

That is about a quarter slower. The book now computes the pro-rata allocation on every order and selects between it and FIFO, and each seat carries its own fee rate. Turning ranges on costs nothing extra: 34,222 and 145,127 with six ranges on. The market is still about 27 to 125 times gym-CDA's env.

## 4. How to run it

    # not pip-installable yet: a package with a pyproject.toml needs its own CI workflow,
    # which only the owner can push; until then the tests' conftest puts the folder on sys.path
    export PYTHONPATH=packages/cda_selfplay
    python -m pytest packages/cda_selfplay/tests -q -o addopts=""

On the GPU, use WSL2 with `jax[cuda12]` and `optax` installed. The book's equivalence test also needs gym-CDA installed: the gym-CDA route stays unchanged and runnable (decision 25).

## 5. Variable seat counts (added 2026-12-18, off by default)

JAX compiles for fixed array sizes, so `learning_seats` and `random_seats` are the most seats of each kind. `learning_seats_min` and `random_seats_min` set the low end of each range. Each minimum equals its maximum by default, so every seat takes part and the market behaves exactly as before (P6).

**With a range set:**

- **Who takes part.** At each reset the number of each kind taking part is drawn uniformly from its range, and which seats take part is drawn at random. The draw is in `State.active`.
- **Seats that sit out.** A seat that sits out sends no orders, holds nothing and gets zero reward for the whole episode. The PPO loop of part 3 will drop its transitions from the loss using `State.active`.
- **The agents are not told the count.** The observation carries no slot per opponent: it is the shared book and tape plus the seat's own block. So the network needs no change, and the hidden count is what the design asks for.
- **Changing the range** needs no recompile. Only raising a maximum does, once, in about 15 seconds.

The range can be switched on as a market-sampler setting once Stage 2's market trades, or moved between phases by the L1.1 curriculum. It is a config change, not new code, so it does not need an L3 research step.

**Tests** (4 more, 15 in all):

- every seat takes part by default;
- drawn counts stay in their ranges and vary;
- with seats sitting out, they never trade, and accounting and the cap still hold after every step;
- a seat sitting out gets no reward.

Removing the masking makes the last two fail.

## 6. Per-episode settings and starting capital (added 2026-12-18, all off by default)

Every setting below can vary per episode. Set its entry in `episode_ranges` (in `core_market.json`) to `[low, high]` and it is drawn uniformly at every reset, into `State.ep` (an `EpisodeParams`). The market then reads it from there. Integer settings draw integers, both ends included. With every entry `null`, the default, every episode takes the base values and the market is unchanged (P6): the told-value and random-seat measurements of section 2 come out the same.

| Setting | What varies |
| --- | --- |
| `value_step_sd`, `jump_prob`, `jump_sd` | How much and how often the hidden value moves |
| `regime_switch_prob`, `regime_high_mult` | Volatility regimes within an episode. Each step the value can switch between a calm and a volatile state, and in the volatile one its step and jump sizes are multiplied. Off as a base too (probability 0, multiplier 1) |
| `signal_p_none`, `signal_p_high`, `signal_sd_low`, `signal_sd_high` | The mix of signal qualities and their noise; low quality takes the probability that is left |
| `maker_fee_bps`, `taker_fee_bps` | The fee schedule |
| `fee_tier_spread` | Fee tiers: each seat's fees are multiplied by its own factor in [1 − spread, 1 + spread]. 0 as a base |
| `capital_mult` | **Starting capital per seat**, as a multiple of `start_cash`, drawn per seat. Its budget rule: the seat's position cap is `round(position_cap × multiple)`, at least 1, and its targets scale with it. 1.0 as a base |
| `position_cap`, `quote_size`, `max_market_order` | Mechanics. The cap range must stay within the base cap |
| `tick_size` | The price grid. Quotes, random orders and the reference price sit on multiples of it. 1 as a base |
| `episode_len` | The horizon. The range must stay within the base length, which sizes the arrays. Deadlines and the time left scale with it |
| `random_order_prob_max`, `random_max_size`, `random_max_offset` | The random seats' activity and orders |
| `risk_max`, `target_prob`, `target_max`, `target_penalty`, `deadline_min_frac` | The ranges of the need traits |
| `pro_rata_prob` | The chance an episode matches pro-rata instead of FIFO. 0 as a base |

**Pro-rata matching** is new in the JAX book (`book.submit(..., rule=PRO_RATA)`). It follows gym-CDA's `matching_rule="pro_rata"`:

- the levels an order sweeps through fill completely;
- at the level it only partly takes, each resting order gets its floor share by size;
- the leftover contracts go one each to the oldest orders.

The equivalence test now runs both rules against gym-CDA's `OrderBook` on 1,800 random orders each. Taking out the leftover rule makes the 3 pro-rata cases fail.

**The observation** gains 4 fields per seat (85 in all):

- its capital;
- its cap;
- the tick size;
- whether this episode matches pro-rata.

Its fees now include its tier. It is still not told how many seats take part.

**Tests** (`tests/test_dynamic_market.py`, 32 tests; 50 in the package; all pass on Windows, and on the GPU in WSL2 except the gym-CDA comparison, which is skipped where gym-CDA is not installed):

- with no range set, every episode takes the base values;
- each of the 25 ranges draws inside its ends and varies;
- capital and fee tiers differ between seats, and the cap follows the capital;
- the pro-rata share follows its probability;
- with every range on at once, and seats sitting out, after every step: positions sum to zero, cash plus fees sums to zero, no seat passes its own cap, no order is dropped, and every resting price sits on its episode's tick grid. Ignoring the capital-based cap makes this test fail;
- an episode ends at its drawn length;
- volatile regimes raise the value's volatility.

**Switching these on.** As with seat counts (section 5), each range is a config change. It belongs to the market sampler once Stage 2's market trades, or to the L1.1 curriculum. Some combinations are held back for the sealed test (judge.md section 4).

## 7. Part 2: the instruments (2026-12-18)

[`cda_selfplay/instruments.py`](../cda_selfplay/instruments.py) implements [instruments.md](instruments.md) and the accounting of [judge.md](judge.md) section 1. Every instrument reads finished episodes on the host and changes nothing.

To feed them, the market keeps a per-episode `Record` (`State.rec`) of counters that change nothing:

- who bought from whom, and the notional paid;
- passive fills and the spread they captured against the step's mid;
- contracts quoted;
- taker slippage;
- steps in which a seat posted both a bid and an ask;
- sums for the information-alignment and inventory-reversion estimates;
- each seat's position at its deadline;
- per-step series of the mid, the touch imbalance and the fill count.

| Instrument | Functions |
| --- | --- |
| Accounting and its alarms | `check_accounting`: positions sum to zero exactly, and cash plus fees to zero within 1 tick plus one millionth of the notional traded (float32). `check_positions`: no seat past its own cap |
| Attribution | `attribution`: trading P&L, fees, rule P&L and P&L by counterparty, a seat × seat matrix. `rule_pnl_alarm` (10%) and `pnl_by_class` |
| Census | `census`: the six measures and each seat's cell. `census_pass`: each named cell in at least 80% of markets, with diversity reported |
| Stylized facts and floors | `stylized_facts` and `market_facts`: the five gated facts. `facts_in_bands`; `trade_floor`. Target completion is in the census |
| Probes | `probe`: ridge, regression or classes, against 5 shuffled-label probes. `lean_move` and `pos_gap` for Probe 3 |
| Plasticity and model alarms | `dormant_share` (ReDo), `grad_norms`, `fixed_probe_fit`, `collapse_alarm`, `model_exploitation_alarm` |

**Tests** ([`tests/test_instruments.py`](../tests/test_instruments.py), 11; 61 in the package). Each instrument is checked on a case whose answer is known:

- **Accounting.** It holds on random play, and a ledger tampered by 25 ticks, or a seat put past its cap, raises.
- **Attribution.** It adds up, and trading is zero-sum pair by pair.
- **Census.** A seat scripted to stay flat and quote a tick either side is classed a maker, the told-value seat an informed taker, and a seat that goes straight to its target a need-driven executor.
- **Stylized facts.** Clustered, heavy-tailed data passes; a dead market fails every band.
- **Probe 1.** It reads the value from high-signal seats' observations and not from no-signal seats'.
- **Probe 3** and the plasticity and model alarms are checked on synthetic data.

**Measured on the default market with random agents** (32 episodes; this is the baseline Stage 2 is judged against):

| Instrument | Result |
| --- | --- |
| Accounting | Holds. Largest residual 0.63 ticks; largest rule P&L 0.13 ticks |
| Census | Every learning seat is classed a maker; no informed taker or executor appears. **The census fails**, as it should for a random population |
| Trade floor | Met in every market: about 81 fills per learning seat per 50 steps |
| Probe 1 | Reads the value for all 5 high-signal seats (held-out R² 0.24 to 0.77), and for none of the 3 no-signal seats (0.0) |
| Stylized facts, share of markets in band | Heavy tails 94%; volatility clustering 19%; no predictable drift 56%; bid-ask bounce 59%; order flow moves price 100% |

**What the measurements change.** Six points differ from the Stage 0 text. They are recorded here and in an amendment note in [instruments.md](instruments.md):

1. **Two-sided quoting** counts steps in which a seat *posted* both a bid and an ask, not steps that end with both resting. A real maker's quotes are often filled within the step: the scripted maker's were filled 93% of the time, so the old measure scored it 13 to 16%.
2. **Information alignment** is the correlation of a seat's *position* with value − mid, not of its per-step trading. A patient informed trader builds a position and holds it: the told seat traded in 8 of 512 steps, so its trading correlated −0.06 with the edge while its position correlated 0.36.
3. **The census is judged against a random-population baseline.** Random learning seats meet the maker thresholds by chance: they post both sides in about 64% of steps, and any passive fill away from the mid shows positive capture. So Stage 2 counts a cell as having emerged only when trained agents fill it clearly more often than the random baseline above does.
4. **Need targets are drawn from each seat's action grid** (within `target_max`). A seat can only hold its grid positions, steps of 10 at the default cap, so an integer target such as 13 could never be met. The told-value and random-seat results of section 2 are unchanged.
5. **Probes standardize features, and a held-out score below zero counts as zero.** Unregularized ridge on 85 features overfits shuffled labels, to an R² of about −1.6 ± 1.2, which no real signal could beat by 3 standard deviations.
6. **The fixed-probe learning test** fits a closed-form ridge head instead of 200 gradient steps. It measures the same thing, and needs no optimizer.

**Not yet:**

- **The 29-statistic dashboard of cda_rsi's calibration.** It reads recorded books, so it needs a converter from this market's record; that comes with the light realism check after Stage 2 (decision 21).
- **The stylized-fact bands.** Volatility clustering fails in most random markets, so the bands stay provisional until Stage 2 measures trained markets.

## 8. Part 3: the core PPO loop and the K1 check (2026-12-18)

| File | What it is |
| --- | --- |
| [`cda_selfplay/config/ppo.json`](../cda_selfplay/config/ppo.json) and `config.load_ppo` | The loop's settings: the widely used PureJaxRL defaults (a known-good PPO), as the Stage 0 loop spec asks. Learning rate 3e-4, gamma 0.99, GAE lambda 0.95, clip 0.2, 4 epochs, 8 minibatches, 64 markets × 128 steps an iteration, 256 × 256 tanh networks. Tuning them is loop L2.2's job |
| [`cda_selfplay/ppo.py`](../cda_selfplay/ppo.py) | The core loop L0.1, in pure JAX. One shared network drives every controlled learning seat: separate policy and value networks, and three categorical heads (target, bid offset, ask offset). Seats not controlled act at random. Seats sitting out, and seats not controlled, are left out of the loss. The whole iteration (rollout, advantage estimation, update) is compiled into one function. `features` exposes the last hidden layer for Probe 2, and `evaluate` plays whole episodes for the instruments |
| [`cda_selfplay/known_truth.py`](../cda_selfplay/known_truth.py) | K1, the told-value market: seat 0 sees the hidden value exactly and has no need traits, so its reward is its P&L alone, and the other learning seats have no signal. Also the scripted told seat, and `k1_check` |
| [`scripts/train_k1.py`](../scripts/train_k1.py) | Runs the check and writes its result |

**The check** (build plan Stage 1b: the training loop must reproduce the told-value seat's earnings before any counted run). Seat 0 is trained with the core loop while the other learning seats act at random. It is then scored on 256 fresh episodes against the scripted told seat on the same seeds. It passes when the trained seat earns at least half of the scripted seat's mean, and more than zero by 3 standard errors. The trained seat is judged by its greedy (most likely) action. That rule was fixed before the first greedy result was seen; the sampled policy is reported beside it.

**Results** (RTX 4060 in WSL2; 2,000 iterations, 16.4 million env steps, about 12.3 minutes each; numbers in [`stage1b_k1_results.json`](stage1b_k1_results.json)):

| Seed | Trained seat, greedy | Trained seat, sampled | Scripted told seat | Share | Trained seat's fees | Passed |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | **+4,607 ± 225** | +4,217 ± 234 | +3,540 ± 234 | **130%** | 1,805 | Yes |
| 1 | **+4,479 ± 255** | +4,127 ± 254 | +3,194 ± 260 | **140%** | 2,097 | Yes |

Ticks per episode after fees, ± standard error. **The loop reproduces, and beats, the scripted told seat's earnings on both seeds.** The scripted seat is a simple threshold rule, so beating it means the loop found a better way to trade on the value, not that it found an edge beyond what the value gives.

**How it got there:**

- **The first runs failed, because of the check, not the loop.** At 100 iterations the trained seat lost 7,858 ticks an episode, mostly 24,753 of fees. At 1,000 iterations it earned +794 ± 229, 22% of the scripted seat. The K1 market then still gave seat 0 need traits (an inventory penalty, and sometimes a target), so the two seats were not going after the same thing. The sampled policy was also still random enough to churn trades and pay fees.
- **After removing seat 0's needs and judging the greedy policy**, 2,000 iterations passed on both seeds. Those runs are the ones reported above.
- **One run crashed once,** with `free(): invalid next size (fast)` and no result, during a 1,000-iteration run. The same run, started again, finished. It is a native crash in the JAX/CUDA stack under WSL2, not seen since. It is recorded as a risk for long runs (P12: they must resume on their own).

**What it does not show.** This is the training-loop check, not an edge: seat 0 is told the value. Whether a seat with no signal finds an edge against learning opponents is Stage 3's question.

**Stage 1b is complete:**

- the core market and its checks (part 1);
- the instruments (part 2);
- the training loop and the K1 check (part 3).

Stage 2, a market of learners that trades, comes next, on the owner's go.


## 9. The JAX market against gym-CDA, component by component (2026-12-21)

Everything below is read from the code and docs on both sides (2026-12-21). Costs and effort are (inferred), not measured. Section 2 holds the one thing that is measured: the money of the two ledgers agrees on fills, fees, position and mark-to-market profit.

### 9.1 Counterparts

| Component | JAX (`packages/cda_selfplay`) | gym-CDA counterpart |
| --- | --- | --- |
| Order book | `cda_selfplay/book.py` | `envs/orderbook/` |
| Market and step | `market.py`: `reset`, `step`, `observe`, `nav` | `continuousDoubleAuction_env.py` and `envs/exchg/*` |
| Accounting | `cash`, `pos` and `fees_paid` arrays updated in `market._apply` | `envs/account/` and `envs/agent/trader.py` |
| Hidden value and signals | Inside `market.py`: a random walk with jumps, a signal quality per seat | `envs/exchg/exogenous.py` (a hidden fundamental and background traders), off by default |
| Config | `config.py` and `config/core_market.json` | `config_loader` and `config/*.json` |
| Training | `ppo.py`: one shared MLP, pure JAX | `train/`: RLlib PPO |
| Self-play and curriculum | `stage2.py`: a fixed three-phase curriculum | `train/` league ([08](../../../docs/08_self_play_league.md)): trainable policies, frozen baselines, promoted champions |
| Instruments and judge | `instruments.py`, `known_truth.py` | `train/probe/`, `train/evaluate.py`, `train/callbk/` |
| Benchmark | `jax_bench/` | none |

### 9.2 Differences

| Aspect | JAX | gym-CDA |
| --- | --- | --- |
| Matching | Checked equal fill for fill, FIFO and pro-rata ([`test_jax_book.py`](../tests/test_jax_book.py)) | The reference. Also has sequential or batch clearing within a step |
| Order book state | 64 fixed slots (`book_capacity`); an order that does not fit is dropped and counted | Sorted structures, no fixed capacity |
| Prices and money | Integer ticks; `float32` money relative to the start | `Decimal`, exact |
| What NAV is marked at | The **hidden value** (`nav()`: `cash + pos x value`) | The mid, else the last trade; the fundamental only with `terminal_valuation: "settlement"` |
| Cash and escrow | None; cash may go negative | `cash_on_hold` escrow; an order is approved only against cash |
| Risk control | A position cap, scaled by the seat's capital; the episode ends only at `episode_len` | Maintenance margin (default 0.3), liquidation in the book then auto-deleveraging. A trader whose NAV reaches zero is terminated alone (its orders are cancelled and it takes no further part); the other traders carry on, and the episode ends when all are out or at the horizon |
| Fees | 0.40% resting, 0.80% taking, per-seat tiers | Per account; the default is 0 |
| Seats and length | 8 learning seats plus 2 scripted random seats, 512 steps | 5 agents by default, 64 steps |
| Action | 3 categorical heads: target position, bid offset, ask offset. Each turn it cancels its quotes, sends a market order, then quotes | 5 heads: category (9), order slot, size, price level, price offset. Places, modifies and cancels single orders |
| Observation | 81 floats per learning seat: depth, touch, last 8 trades, own state and traits | 233 floats in `grid` mode: 4 frames of 48 plus a 41-float private block with the own book and an action mask |
| Reward | `(NAV change) x reward_scale`, minus a quadratic inventory penalty, minus a shortfall penalty at a deadline | Six terms: `nav_term`, `order_penalty`, `trade_penalty`, `drawdown_penalty`, `passive_bonus`, `dead_action_penalty` |
| Self-play | One shared network on every learning seat; the snapshot pool and exploiter are specified in [loops.md](loops.md) and not in the code | A league: trainable policies, frozen baselines, champion promotion |

Two of these matter beyond the ledger. The reward base differs: the JAX reward is the change in profit at the hidden value, so a seat is paid for knowing the value at once, where gym-CDA pays it only as the book moves. And the JAX market has no way to remove a seat for losing money.

### 9.3 If the JAX market is to carry gym-CDA's accounting

- **Escrow.** The hold is derivable from the book (each seat's resting price x quantity), so it can be recomputed each step instead of stored. The work is order approval: gym-CDA's `can_pay_at_clearing` counts the sweep cost, the loss on cover, the resting maker fees and the fee rate. It would have to be vectorised, and an order can then be refused, which changes what an action means.
- **Cost basis** is derived and feeds `entry_vwap` and the realised and unrealised split. It does not change profit, which stays `cash + position x price` (section 2). It is the cheap part.
- **Liquidation** is the hard part: a cascade of a margin call, a close-out in the book at a bankruptcy price, then pro-rata auto-deleveraging, optionally over several steps. Under `jit` and `vmap` it needs a bounded number of rounds, extra state per seat and a per-seat exit that leaves the other seats trading. The sit-out mask (section 5) is a starting point.
- **Exactness.** gym-CDA relies on `Decimal` so that conservation is exact. `float32` cannot do that (section 2 measured at most 0.5 ticks). Prices and quantities are integers, so notional is exact in integer ticks; only fees need rounding.
- **Speed.** [jax_benchmark.md](jax_benchmark.md) section 3 already guessed a 2 to 5 times slowdown for a full port, with gym-CDA's liquidation engine named as part of what it does more. Decision 22's trigger and the Stage 1a hours would need re-measuring.
- **The judge.** Rule P&L ([judge.md](judge.md) section 1) is marking, liquidation and flattening, with a 10% cap. With no liquidation it is near zero by construction, so that guard only starts to mean something once these exist.
- **Capital.** A seat's capital sets its position cap today. With real cash it would set a budget, and the cap would become a consequence of it.
- **Tests.** The accounting test could compare cash, hold, cost basis and NAV directly. Liquidation needs scenario tests, because a random order stream rarely reaches it.

### 9.4 A cheaper option

gym-CDA already has `exogenous` (a hidden fundamental and background traders), and `liquidation` and `maintenance_margin` are config keys. Part of this market's information and need structure may be expressible there. Whether gym-CDA can run with escrow off has not been checked.

## 10. Audit: keep the JAX component or take gym-CDA's (2026-12-21)

The test for each row is realism: which component behaves more like a real market, given what the market is for (a controlled market with a known hidden value, [section 9](#9-the-jax-market-against-gym-cda-component-by-component-2026-12-21)). The verdicts are a reading of the code and docs, not a measurement, and the realism judgement is the author's. **No code has been changed by this audit.** Each replacement below is a separate piece of work.

| Component | More realistic | Verdict |
| --- | --- | --- |
| Matching rules | Equal (checked fill for fill) | Keep JAX. Nothing to replace |
| Book capacity | gym-CDA (no limit; JAX drops an order when 64 slots are full and counts it) | Keep JAX. The Stage 1b checks assert no order is dropped, so the limit does not bind |
| Prices | Equal (integer ticks on both sides) | Keep JAX |
| Money precision | gym-CDA (`Decimal`, exact; JAX `float32`, at most 0.5 ticks off on 350,000 traded) | Replace later with integer-tick money. Low priority: no measured effect on any result |
| Marking and reward base | gym-CDA for a per-step reward (a trader can mark only to the book, never to a hidden value). JAX for the end-of-episode settlement, which is what a cash-settled future pays | **Open decision.** Keep the settlement at the hidden value (gym-CDA has it as `terminal_valuation: "settlement"`). Whether the per-step reward should mark to the book instead changes what a told seat is paid for and needs the owner |
| Cash and escrow | gym-CDA (a trader cannot spend cash it does not have) | **Replace.** Behind a config switch, so the present market stays reproducible |
| Risk control, liquidation, bankruptcy | gym-CDA (margin, forced close-out, a trader who is broke is removed alone) | **Replace.** Keep the position cap as well: venues do impose position limits, and gym-CDA has none |
| Fees | JAX (per-seat tiers exist on real venues). gym-CDA already takes a rate per account | Keep JAX. Map each seat's tier onto its `Account` rate |
| Hidden value and signals | JAX (traders hold information unevenly). gym-CDA's `exogenous` informed traders are scripted and off by default | Keep JAX |
| Need traits (inventory risk, target by a deadline) | JAX (gym-CDA has none) | Keep JAX |
| Random seats | Equal in kind (gym-CDA's noise traders) | Keep JAX |
| Arrival order within a step | Equal (random permutation on both) | Keep JAX |
| Action | gym-CDA (individual orders: place, modify, cancel, a size, a price level). JAX's target position and two quote offsets is closer to an execution or market-making algorithm than to a trader | **Open decision, large.** Add the gym-CDA action as a second mode and keep the 3-head one until a run shows the difference matters. Replacing it outright invalidates the K1 check, the census and the curriculum |
| Observation | Mixed. gym-CDA adds the own book and an action mask; JAX adds the signal, the traits and the cash | Take gym-CDA's own-book block and mask once the order-management action exists; keep JAX's signal and traits |
| Reward | JAX (a profit change, an inventory risk cost and a deadline cost are economic; gym-CDA's order penalty, trade penalty, passive bonus, drawdown and dead-action penalty pay for behaviours, not outcomes) | Keep JAX |
| Self-play | Not comparable. The JAX loops in [loops.md](loops.md) are specified and only the curriculum is built; gym-CDA's league is bound to RLlib | Keep JAX's design. Do not port gym-CDA's league; build the snapshot pool and exploiter as specified |
| Instruments and judge | JAX only | Keep JAX |

### What the replacements would cost (inferred)

| Order | Replacement | Tests that come with it | What it invalidates |
| --- | --- | --- | --- |
| 1 | Cash and escrow, with order approval, behind a switch | [`test_accounting_vs_envs.py`](../tests/test_accounting_vs_envs.py) extended to compare cash, hold and NAV directly | The K1 result and section 2's numbers, for runs with the switch on |
| 2 | Maintenance margin, liquidation and a per-seat exit | Scenario tests that reach a liquidation, because a random order stream seldom does | The same, and the sit-out semantics (section 5) |
| 3 | Integer-tick money | The same test, with the tolerance tightened | Nothing measured |
| 4 | The gym-CDA action and observation as a second mode | A book-level equivalence test on the order-management calls | Nothing while the 3-head mode stays the default |

Orders 1 and 2 change the market a trained policy meets, so each needs its own K1 re-run and the owner's go before any counted run. Stage 2 and training are paused, which is the cheap time to make them. The Stage 1c reproduction uses a pinned checkout (`.worktree/wt-option-b`) and is not affected by changes here.
