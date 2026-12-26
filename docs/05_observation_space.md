# 5. Observation space

What an agent sees each step. The code is [`state_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/state_helper.py); the widths are in `observation_layout` of [`tunable_constants.json`](../config/tunable_constants.json).

An observation is one flat vector. The first part is the public market, the same for everyone. The last part is private to the agent.

```mermaid
flowchart LR
    F1["frame t-3<br/>48"] --> F2["frame t-2<br/>48"] --> F3["frame t-1<br/>48"] --> F4["frame t<br/>48"] --> TR["recent trades<br/>3 x N, off by default"] --> P["private block<br/>41"]
```

With the defaults that is 4 x 48 + 41 = **233 numbers**.

## 1. Shape at a glance

### One frame, `book_mode: "grid"` (default): 48 numbers

| Index | Content |
| --- | --- |
| 0 to 20 | bid sizes at 21 prices, from 10 ticks below the reference price to 10 above |
| 21 to 41 | ask sizes at the same 21 prices |
| 42 | `log_mid`: the price level |
| 43 | `log1p_spread_ticks`: the spread; 0 without a two-sided book |
| 44 | `mid_return`: the midpoint's move since the last frame |
| 45 | `signed_volume`: contracts bought minus sold by aggressors since the last frame |
| 46 | `log1p_trade_count`: number of trades since the last frame |
| 47 | `trade_direction`: the last aggressor, +1 buy, -1 sell, 0 none |

### One frame, `book_mode: "levels"`: 66 numbers

The ten best occupied prices of each side, in place of the grid. An observation is then 4 x 66 + 41 = 305 numbers.

| Index | Content |
| --- | --- |
| 0 to 9, 10 to 19 | bid prices, bid sizes |
| 20 to 29, 30 to 39 | ask prices, ask sizes |
| 40 to 49, 50 to 59 | 1 where the bid or ask level holds an order |
| 60 to 65 | the same six market numbers |

### Recent trades: 3 x N numbers

Off by default (`trade_history: 0`). Each of the newest N trades, newest first, gives its signed size, its distance from the midpoint in grid widths, and its age. 16 trades make a 281-number observation in grid mode. An empty slot is all zeros; a real trade never has size 0.

### Private block: 41 numbers

| Index | Name | Meaning |
| --- | --- | --- |
| 0 | `position` | `tanh(net_position / position_scale)` |
| 1 | `position_val` | value of the position / starting NAV |
| 2 | `cash` | free cash / starting NAV |
| 3 | `cash_on_hold` | escrow / starting NAV |
| 4 | `nav` | NAV / starting NAV, so 1.0 at the start |
| 5 | `drawdown` | (NAV - peak) / starting NAV, 0 or less |
| 6 | `vwap_vs_mid` | (midpoint - entry price) / midpoint, 0 without a position |
| 7 | `realised_pnl` | (NAV - starting NAV) / starting NAV |
| 8 | `time_left` | falls from 1 to 0 at the latest possible end |
| 9 to 18 | own bid sizes | the agent's own size at each public bid level |
| 19 to 28 | own ask sizes | the same for asks |
| 29, 30 | own order counts | bids and asks / `max_own_orders`, at most 1 |
| 31 | `unmatched_last_step` | 1 if its last modify or cancel named no order |
| 32 to 40 | `can_<category>` | the action mask: 1 where that category is possible now ([06](06_action_space.md) §7) |

**Why a private block.** The reward depends on the agent's NAV and peak. Two agents with opposite positions need opposite actions, and could not tell themselves apart from the market alone.

**Why own orders are shown by level.** Escrow says how much cash is committed, not where. With its own sizes on the same levels as the public book, an agent can aim a modify or a cancel.

**Never cut the newest frame from the end of the vector.** The private block is there. The newest frame ends at `n_hist x snapshot width`. Read widths from the config or from `ObsLayout` ([`obs_layout.py`](../gym_continuousDoubleAuction_jax/train/model/obs_layout.py)), never write them as numbers: a wrong slice shifts every field and raises no error.

### 1.1 How an observation is built

```mermaid
flowchart TD
    B["Order book after the step"] --> RAW["Best levels of each side,<br/>in real prices and sizes"]
    B --> M["Midpoint, and its fallbacks (2.1)"]
    T["Trades of the step"] --> SC["Volume, count, direction"]
    RAW --> FR["Raw frame"]
    M --> FR
    SC --> FR
    FR --> H["History of the last n_hist raw frames"]
    H --> N["Scale all frames<br/>by the newest midpoint"]
    N --> PUB["Public part, once per step"]
    PUB --> OBS["Observation of each agent"]
    PR["Its private block"] --> OBS
    OBS --> CL["Clip to the bounds; count what was clipped"]
```

The history keeps **raw** frames. They are scaled only when the observation is made, so that one midpoint scales all of them (section 2.2).

### 1.2 Bounds

Every number has a finite range, set in `observation_bounds` ([18](18_configuration.md) §4.1.1). A value outside is clipped and counted in `num_obs_clipped_step`, so a wrong range shows up as a count and not as silence.

| Family | Low | High |
| --- | --- | --- |
| `bid_price` | -128 | 1 |
| `ask_price` | -1 | 128 |
| all sizes | 0 | 8 |
| occupancy, `time_left`, counts, flags, mask | 0 | 1 |
| `log_mid` | -8 | 8 |
| `log1p_spread_ticks` | 0 | 10 |
| `mid_return` | -1 | 64 |
| `signed_volume` | -8 | 8 |
| `log1p_trade_count` | 0 | 8 |
| `trade_direction`, `position` | -1 | 1 |
| `position_val`, `cash`, `nav`, `realised_pnl` | -8 | 8 |
| `cash_on_hold` | 0 | 8 |
| `drawdown` | -8 | 0 |
| `vwap_vs_mid` | -128 | 1 |
| trade history: size, price, age | -8, -16, 0 | 8, 16, 10 |

Some limits are exact, such as 1 for `bid_price`. The others leave at least four times the widest value seen under random play ([16](16_verification_log.md) §16.22). The wide ones are for prices of a few ticks, where one tick is a large part of the price.

### 1.3 What a zero means

In `levels` mode a price of 0 could mean "no order here" or "an order exactly at the reference". The occupancy numbers separate the two. In `grid` mode the position of a cell is its price, so the question does not arise.

### 1.4 The grid

- **Reference price** `R` is the midpoint rounded to a tick.
- **Cell** `c` is the price `R + (c - k_rows) x tick`, with `k_rows` 10. The same cell always means the same distance.
- **All frames use the newest `R`**, so an order that did not move stays in the same cell of every frame.
- **Actions use the same grid.** Price code `j` is `j` ticks from `R` ([06](06_action_space.md)).

Orders more than `k_rows` ticks away are not shown. Under random play the window holds about 93% of the resting volume; 16 ticks would hold 99.5% ([16](16_verification_log.md) §16.24). `k_rows` also sets the number of price codes, on purpose.

## 2. Price and size scaling

### 2.1 The midpoint

The first of these that exists: the midpoint of a two-sided book, the last trade price, the single best quote, 100.0. It is always above zero, so nothing divides by zero. The account mark uses the same order ([04](04_accounting.md) §5).

### 2.2 Prices

In `levels` mode a price is its distance from the midpoint `M`, as a fraction:

```text
bid: (M - price) / M          ask: (price - M) / M          empty level: 0
```

Both are 0 or more in the newest frame. The side is given by the place in the vector, not by a sign.

**`M` is the newest midpoint for every frame.** An order that did not move then reads the same in all four frames, and a difference between frames is a real change. In an older frame a bid can read negative, if it was above today's midpoint.

Example: a bid rests at 90 while the midpoint falls from 100 to 96. It reads 0.0625 in both frames, and `mid_return` reads -0.04.

### 2.3 Sizes

```text
size = sqrt(quantity / limit_max_size)
```

The root tames very large orders, and the division puts sizes on the same scale as prices.

## 3. Market numbers

Six numbers end every frame. They say what the scaled book cannot.

| Name | Definition | Why it is there |
| --- | --- | --- |
| `log_mid` | `ln(M)` minus the log of the geometric mean of the opening price range | Scaling hides the price level, but one tick is 10% at a price of 10 and 1% at 100. Subtracting the centre keeps it near 0 |
| `log1p_spread_ticks` | `ln(1 + spread in ticks)` | A real spread is at least one tick, so 0 can only mean "no two-sided book" |
| `mid_return` | `M / previous M - 1` | The move of the price that everything else is divided by |
| `signed_volume` | bought minus sold / `limit_max_size` | Order flow, signed by who was aggressive |
| `log1p_trade_count` | `ln(1 + trades)` | Many small trades or one large one |
| `trade_direction` | side of the last aggressor | |

Each frame uses its **own** midpoint for `log_mid`, so the level at that time is not lost.

Typical values with 4 random agents over 400 steps ([16](16_verification_log.md) §16.12, measured on the RLlib version):

| | min | max | non-zero |
| --- | --- | --- | --- |
| `log_mid` | 0.40 | 1.16 | 100% |
| `log1p_spread_ticks` | 0 | 3.40 | 89% |
| `mid_return` | -0.19 | 0.23 | 48% |
| `signed_volume` | -0.08 | 0.11 | 58% |
| `log1p_trade_count` | 0 | 1.61 | 58% |

## 4. History

One frame cannot show whether the price is rising or orders are arriving faster, so the last `n_hist` frames (4) are stacked, oldest first.

- The history belongs to the market and is shared by all agents.
- At reset it is filled with copies of the first frame, not with zeros, which would look like an empty past.
- It is one flat vector, so any network can read it.

## 5. Actions use the same book

At the start of a step the environment takes the book as it stands, works out `R`, and turns every agent's price choice into a price. That is the book the agent's newest frame showed, so what it sees and what it aims at agree.

Within a step, orders still execute one after another. A price chosen from the shown book may therefore already be crossed when the order arrives.

## 6. What it does not show

- **The change of the book.** Consecutive frames are nearly equal, so a network must learn the difference itself.
- **The last trade price.** It is not a number of its own, although `mid_return` and the midpoint's fallbacks carry much of it. The recent-trades block shows it when switched on.

## 7. Code that depends on the width

| Place | How it reads the vector |
| --- | --- |
| `exchg_helper.py`, `obs_dim` | `n_hist x snapshot + 3 x trade_history + private` |
| `obs_layout.py` | slices the book, the trades, the private block and the mask, for the network and the probe |
| `visualize_orderbook.py` | reads the newest frame by name |

A width set in the config that the builder does not produce is refused when the environment is built.

## 8. Layout versions

| Version | What changed |
| --- | --- |
| 1 to 4 | public book only, then own orders, positive ask prices with finite bounds, occupancy |
| 5 | the grid became the default, `levels` stayed as an option |
| 6 (now) | the action mask joined the private block |

## 9. Changing the layout

1. Change the builder and the widths in `observation_layout` together.
2. Raise the version in [`layout_version.py`](../gym_continuousDoubleAuction_jax/envs/layout_version.py), also when only the meaning changed: no shape check would notice that.
3. Give a new field its range in `observation_bounds`.

## 10. Compatibility

A network trained on one layout cannot be used on another. Each checkpoint therefore carries a stamp, in `league_state.json`: the observation and action versions, the book mode, the length of the trade history, the names of the private fields and the action keys. Restoring compares it with the running code and refuses a mismatch, naming what differs. The book mode is in the stamp because two layouts can have the same width.

An episode record written under one width cannot be read under another either.
