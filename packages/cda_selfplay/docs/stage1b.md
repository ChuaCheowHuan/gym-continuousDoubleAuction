# Stage 1b: the core market in JAX

Decision 25 (2026-12-18): the core is built in JAX on the GPU, and gym-CDA with RLlib is preserved unchanged as the reference implementation, the equivalence oracle for the order book, and a fallback. Written by Claude Code, the owner's choice under P16.

Stage 1b is built in three parts:

| Part | What | Status |
| --- | --- | --- |
| **1. The market and its checks** | The core market in JAX, its config, and the Stage 1b market checks | **Done (this file)** |
| 2. The instruments | Census, probes, plasticity monitors, alarms, stylized facts, trade floor ([instruments.md](instruments.md)) | Not started |
| 3. The training loop | The core PPO loop (L0.1) on this market, which must reproduce the told-value seat's earnings before any counted run | Not started |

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

