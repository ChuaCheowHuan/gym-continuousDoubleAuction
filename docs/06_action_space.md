# 6. Action Space

> This page describes the JAX implementation, which decodes the same action as the RLlib one
> ([`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py); register entry
> 29). Both book modes are there, the `levels` paths of §2.2 and §2.3 included (issue #535). The RLlib
> version of this page is
> [deprecated/docs/06_action_space.md](../deprecated/docs/06_action_space.md).

The current `Dict` action space, its deterministic price anchoring, and the legacy `Tuple` design
it replaced. The defects of the action path that have been fixed are in
[29_fixed_issues.md](29_fixed_issues.md).

Related: [05_observation_space.md](05_observation_space.md) §5 (prices resolve against
`agg_LOB_raw`), [03_matching_engine.md](03_matching_engine.md) §3.5 (order targeting),
[10_testing.md](10_testing.md) §3.

---

## 1. Current structure

Each agent's action is a `gymnasium.spaces.Dict`
([`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py)):

| Key | Space | Config key | Description |
|---|---|---|---|
| `category` | `Discrete(9)` | `action_space.category_n` | Trade action — side and type combined |
| `order_slot` | `Discrete(5)` | `action_space.max_own_orders` (+ 1) | Which own resting order a `modify` or `cancel` aims at (§1.5) |
| `size` | `Box(0.0, 1.0)` | `action_space.size_low` / `_high` | Order size as a fraction of the size ceiling (§1.2) |
| `price` | `Discrete(10)` | `observation_layout.k_rows` | Ticks from the reference price on the passive side (`book_mode: "grid"`, the default); book level index 0–9 in `levels` mode |
| `price_offset` | `Discrete(3)` | `action_space.price_offset_n` | Stance relative to that level: 0 passive, 1 join, 2 aggressive |

Which of the nine categories an agent can actually take on a step is part of its observation,
and the policy modules refuse the others: §7.

Every cardinality and bound comes from
[`config/tunable_constants.json`](../config/tunable_constants.json). `category_n` and
`price_offset_n` are validated against the code that decodes them — the `_CATEGORY_MAP` table, and
the requirement that `price_offset_n` be odd so the neutral "join" code is the middle one — so a
value the decoder cannot honour raises rather than being silently ignored. See
[18_configuration.md](18_configuration.md) §4.2.

### 1.0 From network output to a book order

```mermaid
flowchart TD
    NN["RLModule emits a Dict:<br/>category, order_slot, price, price_offset,<br/>size"] --> CAT{"_CATEGORY_MAP[category]"}
    CAT -->|"0 -> (None, market)"| PASS["side is None:<br/>dropped by set_actions,<br/>agent recorded in pass_agents"]
    CAT -->|"1-4 -> bid {market, limit, modify, cancel}"| SIZE
    CAT -->|"5-8 -> ask {market, limit, modify, cancel}"| SIZE

    SIZE["_size:<br/>rint(size * mul), size clipped to its range<br/>no random draw"] --> PLUS["+ min_size, cast to int"]
    PLUS --> TYPE{"type is market?"}
    TYPE -->|"yes"| MKT["price = -1.0<br/>price and price_offset ignored"]
    TYPE -->|"no"| PR["set_price(min_tick, side, price, price_offset)"]

    PR --> MODE{"book_mode?"}
    MODE -->|"grid"| GRID["base = R -/+ code * min_tick<br/>R = reference price snapped to the tick"]
    MODE -->|"levels"| LVL{"is agg_LOB_raw[level] occupied?"}
    LVL -->|"yes"| REAL["base = that level's raw price"]
    LVL -->|"no"| GHOST["base = last_price -/+ (level + 1) * min_tick<br/>(ghost level)"]
    GRID --> OFF["apply price_offset:<br/>bid + k*tick, ask - k*tick"]
    REAL --> OFF
    GHOST --> OFF
    OFF --> CLAMP["max(min_tick, price)"]

    MKT --> OUT["order dict {ID, side, type, size, price, slot}"]
    CLAMP --> OUT
    OUT --> QUEUE["appended to acts, then shuffled by rand_exec_seq"]
```

`mul` is 49.5 for market orders and 499.5 for limit orders, so the same `size` means a 10× larger
order on the limit path. The policy samples `size` itself, so the size an order gets is the action
that PPO scores; the environment draws nothing (§4 is about why that matters).

### 1.1 `category`

| Value | Meaning |
|---|---|
| 0 | Neutral — no action |
| 1 – 4 | Buy: market, limit, modify, cancel |
| 5 – 8 | Sell: market, limit, modify, cancel |

Category 0 sets `side = None`, and `set_actions` drops those entries before any price calculation
or matching — so "do nothing" costs nothing.

### 1.2 Size

Constants, from
[`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py):

```python
min_size = 1
mkt_max_size = 100
N = 10
limit_max_size = mkt_max_size * N  # 1000
mkt_size_mul = (mkt_max_size - min_size) / 2  # 49.5
limit_size_mul = (limit_max_size - min_size) / 2  # 499.5
```

The final size is `rint(size × mul)`, then `+ min_size` so it is at least 1. `size` is clipped to
`[size_low, size_high]` first, so a value outside the range sits at an end of it rather than being
folded back. A full-scale limit order (`size = 1.0`) is therefore ≈ **500 contracts**, not 1,000:
the multiplier is half the configured maximum, as it always was. `env.mkt_order_max` (51) and
`env.limit_order_max` (501) give the largest order the head can reach, computed through the same
`_size` an order takes; read them, not `mkt_max_size`, for the reachable maximum (#435;
keeping `size_high` at 1.0 rather than 2.0 was decided on #434, so no trained policy moved).

> Until the action layout moved to version 4 the size was two heads, `size_mean` and `size_sigma`,
> that the environment turned into a size with a random draw. See §4.

### 1.3 `price_offset`

| Value | Bid | Ask |
|---|---|---|
| 0 — Passive | 1 tick **below** the level price | 1 tick **above** the level price |
| 1 — Join | exactly the level price | exactly the level price |
| 2 — Aggressive | 1 tick **above** the level price | 1 tick **below** the level price |

"Aggressive" is inverted between the sides, as it must be: buying higher and selling lower both
mean paying up for immediacy. Implemented as
`offset_multiplier = price_offset - 1`, added for bids and subtracted for asks.

### 1.4 Market orders ignore price

If `category` is 1 or 5 (market), `price` and `price_offset` are ignored and the internal order
price is set to `-1.0` — the sentinel telling the matching engine to execute immediately at
whatever is available. `test_market_order_mapping` proves this by submitting a deliberately
"dirty" price level with a market category.

### 1.5 Aiming a modify or cancel: `order_slot`

Since 2026-09-18 ([S3-24](29_fixed_issues.md#s3-24--modify-and-cancel-cannot-be-aimed-so-they-are-mostly-dead-actions-verified-fixed), phase 2) the Dict carries
another head, `order_slot: Discrete(max_own_orders + 1)` (one of five now), and it is what aims the two
order-management categories:

| `order_slot` | `cancel` | `modify` |
|---|---|---|
| 0 | every own order on that side | the **oldest** own order on that side (the pre-slot FIFO rule, so a policy that ignores the head loses nothing) |
| k ≥ 1 | the k-th own order from the touch — best price first, oldest first within a level, the order the own-book observation lists them in ([05](05_observation_space.md) §1.0.1) — **clamped to the deepest** when the agent has fewer than k | the same order, moved to the price `price` + `price_offset` names, with the size head's quantity |

The only miss left, counted in `num_unmatched_step` and shown to the agent as
`unmatched_last_step` in its next observation, is a modify or cancel on a side where it has
nothing resting. A **cancel no longer reads `price` at all**. Before this a cancel had to name its
order's exact price out of thirty codes and landed 7% of the time under random play; a modify
always took the oldest order and so could not choose which to move.

Why clamp a slot past the count rather than count it as a miss: measured under uniformly random
play — which is what the baseline opponents are — a head with dead upper slots made modify *worse*
than the FIFO rule it replaced (48% → 23% of issued modifies landed) while cancel rose only from
7% to 19%; a learned policy gains nothing from dead slots, because it can read its own-order
counts and aim exactly. Clamped, any slot lands whenever the agent has an order on that side:
35–36% of issued modifies and cancels under random play, 58–62% of those where it had anything
resting at all ([16](16_verification_log.md) §16.20). `max_own_orders` is 4, the measured p90 of
resting orders per agent ([18](18_configuration.md) §4.2).

- **Limit** still matches by price: a limit at a price the agent already rests at is an upsert, unless `allow_multiple_orders_per_level` is true, in which case it is a new order beside the first.
  The match is made in integer ticks, the type the book stores prices in, and `set_price` snaps every
  price it emits to the `tick_size` grid before handing it over — so the price an agent names is
  the price level the book has, on any tick, not only on `tick_size` 1
  ([S3-4](29_fixed_issues.md#s3-4--the-order-books-tick_size-is-inert-verified-fixed)).
- A **cancel** is never cash-checked; it only releases escrow. A **modify** may spend the escrow
  of the order it replaces, so shrinking or re-pricing an order is always possible
  ([S2-13](29_fixed_issues.md#s2-13--a-cancel-was-cash-checked-like-a-new-order-so-an-over-committed-trader-could-not-cancel-verified-fixed)).

See [03_matching_engine.md](03_matching_engine.md) §3.5 for why the two differ.

---

## 2. Deterministic price anchoring

The mechanism that makes every action code carry a stable economic meaning, even when the book is
thin or empty.

### 2.1 The anchor

- **Initial:** at `reset()`, `last_price` is sampled as an integer from
  `[initial_price_min, initial_price_max]` (default `[10, 100]`) and cast to `float`.
- **Dynamic:** `mark_to_mkt` sets `last_price` to the **last traded price** from the LOB tape
  after every step that produced a trade.

### 2.1.1 Grid mode — the default since 2026-09-18

With `book_mode: "grid"` ([05](05_observation_space.md) §1.4, S3-15) the price code is a tick offset,
not a level index: a bid with code *j* is placed at `R − j × min_tick` and an ask at
`R + j × min_tick`, where `R` is the observation's reference price (the two-sided midpoint, else
the last trade, snapped to the tick). `price_offset` then shades by one tick as below. Every code
names a price, so §2.2 and §2.3 do not apply; the observation's cell `k_rows − j` (bids) or
`k_rows + j` (asks) is exactly where the order will show. Measured under random play, code *j*
lands at *j* ± 0.9 ticks on both sides — the 0.9 is the offset head — where the `levels` path
landed it anywhere from 0 to 20 ticks out ([16](16_verification_log.md) §16.24). Sections 2.2 and
2.3 describe the `levels` path, kept for comparison.

### 2.2 Populated levels (`levels` mode)

If the targeted book level exists, its price is read from the **unnormalized** snapshot of the book
at the start of the step (`ObsState.raw`'s layout, [05_observation_space.md](05_observation_space.md)
§5; `state_helper.level_ticks`), and `price_offset` is applied.

### 2.3 Ghost levels (`levels` mode)

If the targeted level is empty, the price is extrapolated deterministically from the anchor:

- **Bid:** `Anchor − (level_idx + 1) × min_tick`
- **Ask:** `Anchor + (level_idx + 1) × min_tick`

So level index 0 targets 1 tick from the anchor and index 9 targets 10 ticks away. The anchor is the
last trade, which under batch clearing can sit on a half tick, so the price is rounded half up to the
tick after the offset; in the JAX code the arithmetic is in half-ticks (`action_helper.set_price`). A
final `max(min_tick, set_price)` guard keeps prices strictly positive.

**Why this matters.** "Price level 1" always means "the most aggressive price near the current
valuation"; "price level 10" always means "a very passive price far from the centre." An agent
can learn that level 10 is where patient orders go even when nobody else is quoting there. There
is no discontinuity when the book goes thin — which is precisely the failure of the legacy design
(§5.2). It matters most early in an episode, when the book is empty.

---

## 3. Why relative pricing at all

By selecting *levels and offsets* rather than absolute currency values, the agent never has to
learn what a price of 10,000 means. It only needs to learn relative concepts — "be one tick
better than the current best", "quote at the third level of depth". The policy then generalizes
across price regimes instead of memorising one. This is the one part of the original design that
survived the redesign intact, and the `category × price-level × price-offset` factorisation is a
thoughtful piece of design: the passive/join/aggressive offset is exactly the decision a market
maker faces.

In the default `grid` mode a price code is a tick offset from the reference price, so the
coordinate is the same on every step. In `levels` mode level index *k* means "the *k*-th occupied
price", not a fixed distance, so the coordinate is non-stationary; that is why the grid is the
default ([S3-15](29_fixed_issues.md#s3-15--level-index-is-a-non-stationary-coordinate-verified-fixed)).

---

## 4. Size, and the helpers left behind

The size is one `size` head on `Box(0, 1)` (§1.2), which the policy samples itself, so the size
an order gets is the action PPO scores and the same action gives the same size under any env seed
(`TestSizeHead`). It replaced two heads, `size_mean` and `size_sigma`, from which the environment
drew the size; their three defects — half of `size_mean` a mirror image, `size_sigma` inert, and a
draw outside the policy's log-probability — are [S3-1](29_fixed_issues.md#s3-1--half-the-size_mean-action-range-is-a-no-op-verified-fixed), [S3-2](29_fixed_issues.md#s3-2--the-size_sigma-head-is-inert-verified-fixed) and [S3-3](29_fixed_issues.md#s3-3--size-is-sampled-by-the-environment-outside-the-policys-log-prob-verified-fixed),
with the verified outputs in [29](29_fixed_issues.md#06-4--the-size-heads-that-were-degenerate).

### 4.1 Dead helper methods

`_set_side`, `_set_type`, `_higher` and `_lower` are all superseded by the category mapping and
the offset arithmetic, and are never called.

---

## 5. The legacy design and why it was replaced

Retained because it explains the shape of the current design.

### 5.1 What it was

A `gym.spaces.Tuple` of five components:

1. **Side** `Discrete(3)` — 0 none, 1 bid, 2 ask
2. **Type** `Discrete(4)` — 0 market, 1 limit, 2 modify, 3 cancel
3. **Size Mean** `Box(-1.0, 1.0)`
4. **Size Sigma** `Box(0.0, 1.0)`
5. **Price Code** `Discrete(12)`

The price code mapped as:

| Price code | Target | Bid | Ask |
|---|---|---|---|
| 11 | Beyond the best price | Best bid + 1 tick | Best ask − 1 tick |
| 1 – 10 | A specific LOB level | Level price + 1 tick | Level price − 1 tick |
| 0 | Behind the worst visible price | Worst bid − 1 tick | Worst ask + 1 tick |

The commented-out `act_space` at
[`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py)
still preserves it inline.

### 5.2 The flaws that motivated the redesign

**The empty-book randomness trap — the most serious.** If a targeted level was empty, the
environment generated a completely random price:

```python
if price == 0:
    set_price = random.randrange(min_tick, max_price, min_tick)
```

An agent could learn that "price code 3" was a safe passive placement; when liquidity vanished,
price code 3 became a lottery ticket. That non-stationarity makes it extremely hard for a network
to converge on a stable value function. Replaced by the ghost-level anchoring of §2.3.

**Forced aggression.** Codes 1–10 always offset by 1 tick, so an agent could never *join* a level
at exactly its price. This designed-in penny war prevented agents from learning passive
liquidity-providing strategies. Replaced by the `price_offset` dimension, whose "join" value
is exactly the level price.

**Redundant boundary codes.** Codes 0 and 11 became unnecessary once levels and offsets could be
combined freely, and were dropped.

**Sparse and redundant space.** Many combinations were dead actions — if side was 0 (none), the
other four components were ignored; if type was 0 (market), the price code was ignored. A large
fraction of the mathematical action space had zero effect on the environment. **Partly resolved**
by collapsing side × type into a single `category`, which removes the side-0 dead branch.

**Blindness to market macro-structure.** The price code was hardcoded to the top 10 levels, so an
agent could not place deep orders far outside the current spread — no fishing for flash-crash
fills. **Not resolved**; the current space has the same 10-level horizon, now measured in ticks
from the anchor rather than in occupied levels.

**Discrete–continuous hybrid.** Mixing discrete and `Box` components in one space is awkward for
some algorithms — DQN cannot handle the continuous parts, and PPO/SAC need branching heads.
**Not resolved**; the current `Dict` has the same heterogeneity. The JAX policy has a categorical
head for each discrete part and a Beta head for the size ([02](02_architecture.md) §2.7).

---

## 6. Simultaneous-move semantics

All agents act on the same observation, and arrival order is randomised per step by
`exec_sequence`
([`action_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/action_helper.py)).
This makes the step a simultaneous-move stage game with a random tie-break — clean and
defensible, and it means no agent can be systematically faster.

`exec_sequence` draws a permutation of the acting traders from the step's key. Every random draw
of the environment, the price anchor and horizon at reset, and this permutation, comes from the
key passed to `reset` or `step`, split once per use. There is no hidden generator, so the same key
and state give the same step on any device, and a batch of markets gets independent keys
(register entries 1, 31 and 45). The RLlib reference seeds a per-env NumPy generator instead
([S3-5](29_fixed_issues.md#s3-5--seeding-is-entirely-non-functional-verified-fixed) has why that
mattered).

---

## 7. Action masking: what is impossible is never chosen

Added 2026-09-18 ([16](16_verification_log.md) §16.25). Three of the nine categories used to be
chosen and then do nothing, and from the policy's side a dead action and a pass are the same
event, so a policy could learn to avoid them only slowly: under random play **29.6%** of
agent-steps were a `modify` or `cancel` with nothing of the agent's resting on that side, and at
a thin-cash stress config a further **33.9%** were orders the cash check refused.

**The mask.** The last nine entries of each agent's private block
([05](05_observation_space.md) §1) are `can_<category>`, `1.0` where that category is *possible*
for that agent on the coming step, in `_CATEGORY_MAP` order. `action_mask` sets
them, and "possible" is exact rather than advisory:

| Category | Possible when |
|---|---|
| pass | always — the mask can never be empty |
| bid / ask `modify`, `cancel` | the agent has at least one order resting on that side |
| bid / ask `market` | `Trader._order_approved` would approve the **minimum size** at the best opposing quote, i.e. the same check that judges the order |
| ask `limit` | the same check at the **reference price**; an ask needs no cash to open, so this is the documented residue where the mask permits an order the size head can still get refused |
| bid `limit` | the same check at the **cheapest price the price head can produce** — deepest level, most passive offset — not at the reference. A bid a few ticks below the reference is affordable when one at the reference is not, and judging the whole category at the reference masked every limit bid for a trader whose cash covered only a deeper one (issue #356) |

The bid-limit row is the one place "exact" needs a qualifier: the category is possible when *some*
price the head can produce is affordable, so a size or a more expensive price can still be
refused, and that remains part of `num_rejected_step` (docs/06 §7's measured residue). The
alternative — masking the category unless the reference price is affordable — forbade every bid for
exactly the near-broke traders a cheap passive quote would help.

**How it is applied.** The policy adds `−10⁹` to a masked category's logit on every forward pass
(inference, exploration and training alike), so the sampler draws no mass there, `log_prob` of the
drawn action is unchanged and the entropy counts only the live categories. The random baseline
draws a category uniformly among the possible ones, so it is "random among what can be done".
Where the mask sits in the observation and where the category logits sit in the policy's output
are derived from the layouts, not assumed
([`train/model/action_mask.py`](../gym_continuousDoubleAuction_jax/train/model/action_mask.py)).
`train.evaluate` uses both. `action_mask: false` in the env config makes the env emit all ones
(same layout, information withheld), the unmasked baseline to compare a run against.

**What it does, measured** (random play, 20 seeded episodes × 400 steps, mask honoured by the
sampler the way the random baseline honours it; measured on the RLlib reference, whose mask the
JAX one reproduces):

| | unmatched | rejected | pass |
|---|---|---|---|
| shipped, unmasked | 29.6% | 0.0% | 11.0% |
| shipped, masked | **0.2%** | 0.0% | 15.5% |
| stress, unmasked | 25.4% | 33.9% | 11.0% |
| stress, masked | **0.2%** | 33.2% | 18.4% |

The unmatched fraction goes to a residual 0.2%: an order that rested when the mask was computed
and was filled by another agent's action earlier in the same step's shuffle. The rejection
fraction **barely moves**, and that is the second finding: at the stress config the refusals are
size-driven — the agent can afford a contract at the reference, so the category is possible, but
the size head then draws hundreds — and a category mask cannot touch that. Making the size head
affordable is a different mechanism (clamping the drawn size to what the cash check allows, which
changes the action's meaning), and it belongs with the size-head rows S3-1 to S3-3. The pass
fraction rises because a redraw among fewer categories lands on pass more often.

**What is left to learning.** Everything the mask does not cover: cancelling a good quote, quoting
away from the market, sizing past one's cash. That split is deliberate — the mask encodes the
env's rules, not a trading opinion — and it makes the activity metrics interpretable: after
masking, a non-negligible `unmatched_action_fraction` would be a bug, not a behaviour.

---

## 8. Matching regimes: the allocation rule, and clearing within a step

Added 2026-09-18 ([16](16_verification_log.md) §16.26). Two knobs on the env, both kept for
comparison rather than to change the default, which stays the continuous double auction's
price-time priority with sequential arrival.
`market_variety` ([18](18_configuration.md) §3.5) can redraw both per episode, for training across
regimes.

### 8.1 `matching_rule`: how a price level is shared

`fifo` (default): the oldest order at the level fills first. `pro_rata`: the quantity reaching the
level is split in proportion to each order's size, floored to whole contracts, with the rounding
residue handed out one contract at a time in time order (`OrderBook.allocate`; totals are exact).
Under pro-rata a small order behind a large one gets a share fifo denies it, and a policy that
learns the rule will post larger orders to win allocation — the incentive some futures markets
run and the reason it is not the default here. Measured under random play the difference is
mostly in fill count, 1.82 trades per step against 2.08, at the same volume.

### 8.2 `step_clearing`: what happens when orders cross within one step

All agents act at the same instant. Under `sequential` (default) the step's actions are shuffled
and each order is matched on arrival, so a pair of crossing orders trades at whichever price the
shuffle reached first and the first arrival gets first claim on the resting liquidity. Under
`batch` the step's new market and limit orders — and the re-entered quote of a modify — are
queued (`OrderBook.begin_batch`) while cancels and the cash checks run as usual, and then cleared
together against the resting book at **one uniform price** (`OrderBook.clear_batch`):

- the clearing price maximises executable volume, then minimises the leftover imbalance, then
  lies closest to the reference price (which is itself a candidate, so a bid at 102 against an
  ask at 98 clears at 100, not at an end);
- every buy with a limit above it and every sell with a limit below it fills in full; the
  marginal level is rationed, resting orders first in time order, then the batch's under
  `matching_rule`;
- leftover limits rest at their own price, leftover markets lapse, as in the sequential engine;
- **no fill overdraws cash.** The cash check ran when an order was queued, and the price is only
  known now: a market order, a limit sell opening a short (a short pays its notional in cash, at the
  clearing price rather than its limit) and a resting ask that fills above the limit its escrow was
  posted at can all cost more at it, and so can the loss a market buy realises by covering a squeezed
  short ([04](04_accounting.md) §3). Once the price is chosen the engine asks the env
  (`Trader.can_pay_at_clearing`) whether each order that would trade can pay for the fill there. An
  order that cannot sits out and the auction runs again without it, until everyone left can pay: a
  queued order that sat out lapses, market or limit, and is counted as rejected (resting a limit at
  its own price would put it beside the orders it could not afford to trade with, a bid above a
  resting ask, and a crossed book is not one the next batch can clear); a resting ask just stays
  where it is. A leftover limit order that would now cross what rests, because its counterparty sat
  out, lapses too, uncounted. The question is put for the order's full size, so it can
  turn away an order that would have fit after rationing, never admit one that does not. Measured
  under random play with fees off, the unfixed engine left 22 of 12,000 agent-steps with
  `cash + cash_on_hold` below zero (worst −82);
- a fill against a resting order is a passive fill for the rester as before; a fill between two
  batch orders has no passive side, and the record's `counter_party['resting']` says so, because
  neither party had escrow to release (`Trader.settle_batch`).

**Measured, random play, 20 seeded episodes × 400 steps, 8 agents.** The probability that an
agent's fresh order fills this step, by its position in the shuffle:

| position in the shuffle | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| sequential, fifo | 0.581 | 0.573 | 0.546 | 0.539 | 0.529 | 0.509 | 0.497 | 0.491 |
| batch, fifo | 0.577 | 0.558 | 0.558 | 0.553 | 0.560 | 0.564 | 0.564 | 0.571 |

Under sequential clearing the first arrival fills 18% more often than the last (0.581 against
0.491), monotonically down the queue: that is the shuffle deciding who trades. Under batch clearing
the curve is flat to ±0.01. Every trading step under batch prints at exactly one price where
sequential printed 1.58 on average and up to 5; half the batch fills are between two orders that
arrived in the same step, against 12% sequentially. The cost is volume: 43 contracts a step
against 51, because a single clearing price executes `min(demand, supply)` where sequential
arrival lets an aggressive order sweep several levels. NAV is conserved exactly under all four
combinations.

Both knobs are env-config keys ([18](18_configuration.md) §3.0.2), and `market_variety` can redraw
the matching rule each episode (the clearing mode stays fixed in the JAX exchange, because it
changes the shape of the step: issue #537). They change the game the agents play, not the layout, so a
checkpoint restores across them; whether it *should* be evaluated across them is the researcher's
question.
