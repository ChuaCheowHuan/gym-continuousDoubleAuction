# 4. Accounting

The cash, position, and NAV model. This is the most carefully engineered part of the repository
and the part with the tightest test coverage.

Related: [03_matching_engine.md](03_matching_engine.md) (what produces the fills),
[07_reward_function.md](07_reward_function.md) (what consumes these numbers),
[10_testing.md](10_testing.md) (the tests). The code is
[`envs/account/`](../gym_continuousDoubleAuction_jax/envs/account/) (the ledger and the money scale) and
[`envs/agent/trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py) (approval and settling). The rules are the RLlib
implementation's, ported exactly: the JAX tests compare the two ledgers fill by fill, to the money
unit. The RLlib version of this page is [deprecated/docs/04_accounting.md](../deprecated/docs/04_accounting.md).

---

## 1. Quantities tracked per trader

`Accounts` in [`account.py`](../gym_continuousDoubleAuction_jax/envs/account/account.py) holds each field as an array with one entry
per trader (the agents first, then any background traders):

| Field | Meaning |
|---|---|
| `cash` | Available liquid capital |
| `cash_on_hold` | Capital escrowed against resting limit orders |
| `position_val` | Market value of the open position |
| `net_position` | Signed quantity held — positive long, negative short |
| `cost_basis` | The position's carrying basis as the **exact** sum of the trade values that built it (buys − sells for a long, sells − buys for a short; positive on both sides). The ledger's primary quantity |
| `entry_vwap` | The price actually paid for the open position, in money units per contract |
| `realised_pnl`, `fees_paid` | What closing trades realised, and the fees the account paid |
| `nav` | Net asset value = `cash + cash_on_hold + position_val` |
| `prev_nav` | NAV at the previous mark, used for the reward's `nav_change` |
| `init_nav` | NAV at *t* = 0, used for `total_profit` |
| `max_nav` | High-water mark of NAV, used for the drawdown penalty |
| `total_profit` | NAV − `init_nav` |
| `num_trades` | Cumulative fill count |
| `num_trades_step`, `num_passive_fills_step`, `fill_qty_step`, `fill_value_step`, `order_step_placed`, `num_rejected_step`, `num_unmatched_step` | Per-step counters, cleared at the end of each step *after* the reward and the info have read them (`clear_step_counters`) |
| `maker_rate`, `taker_rate` | The account's fee rates in rate units (§9), per account so `market_variety` can redraw them |
| `margin_units` | The share of a notional the account posts, `initial_margin` in money units (§8.1) |

The step's reward, its six terms and the `drawdown` level are computed from these by
[`reward_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/reward_helper.py) and carried in the state and the info, not on the
account.

**Money is integers.** Every amount is an `int64` count of 10^-8 of a tick-contract
([`money.py`](../gym_continuousDoubleAuction_jax/envs/account/money.py); the scale is `jax_money.decimals`). Prices are integer ticks
(half-ticks inside a batch, §9), quantities and `net_position` integer contracts, so a notional is
an integer and a fee on it (§9) is one more integer product: no division, no rounding. The reward
and drawdown are floats, because they are learning signal rather than money. Starting cash must
stay under 2^62 units, to leave room for a position valued above it and for sums over traders
(register entry 3).

The basis is carried as a **sum**, not a quotient, so every term of the conservation identity is a
sum of the same trade values with opposite signs. Total NAV across all traders, plus the fees they
paid, equals the cash they started with, **exactly**:

```text
nav_residual = Σ nav + Σ fees_paid − Σ init_cash = 0      (integer units)
```

The exchange computes `nav_residual` after every step
([`continuousDoubleAuction_env.py`](../gym_continuousDoubleAuction_jax/envs/continuousDoubleAuction_env.py)), and the trainer's NAV audit
stops a run on any value but 0 ([`nav_audit.py`](../gym_continuousDoubleAuction_jax/train/callbk/nav_audit.py)).
The RLlib implementation reached the same identity with `Decimal` at 28 digits; the JAX ledger
agrees with it to the unit (register entries 2 and 3).

---

## 2. The escrow model

[`cash_processor.py`](../gym_continuousDoubleAuction_jax/envs/account/cash_processor.py) and [`account.py`](../gym_continuousDoubleAuction_jax/envs/account/account.py)
implement a simple margin/escrow scheme:

- **Resting an order** (`escrow`) moves `size × price` from `cash` to `cash_on_hold`. This is what
  stops agents placing unlimited orders.
- **Cancelling** (`release`) moves it back.
- **Filling** converts the held amount into `position_val` and realised cash movement
  (`size_increase`, `size_decrease`, `size_zero`).
- **Self-matching** (`self_trade`, `init_is_counter`) balances the two legs when a trader's own
  order is both sides of a fill. Self-match prevention cancels such orders first, so this path is
  kept for safety and is not reached (register entry 28).

Both sides are escrowed. A limit *sell* holds cash as margin exactly as a limit *buy* does, so a
short position is cash-backed rather than free: at the default `initial_margin` of 1.0 that is
100% initial margin, no leverage in either direction. A limit sell at 102 puts 102 on hold. Below
1.0 the exchange lends the rest (§8.1).

**NAV is invariant across placement and cancellation.** Moving money between `cash` and
`cash_on_hold` does not change wealth, and the tests assert this explicitly.

```mermaid
flowchart LR
    subgraph NAV["NAV = cash + cash_on_hold + position_val — conserved across every arrow below"]
        CASH["cash"]
        HOLD["cash_on_hold"]
        POS["position_val"]
    end

    CASH -->|"rest a limit order<br/>escrow"| HOLD
    HOLD -->|"cancel<br/>release"| CASH
    HOLD -->|"passive fill<br/>size_increase / size_decrease"| POS
    CASH -->|"aggressive fill<br/>size_increase"| POS
    POS -->|"close or cover<br/>size_zero"| CASH
    HOLD -->|"crossing your own order<br/>init_is_counter"| CASH
```

Every arrow moves money between the three columns; none of them creates or destroys any. That is
what makes the conservation check meaningful rather than approximate: in integer units there is no
tolerance to tune, and a residual of anything but 0 is a bug.

A modify is handled as cancel-and-reprocess, so there is no escrow-delta path that could miss a
fill during the modification ([29](29_fixed_issues.md#s3-20--the-escrow-delta-path-for-order-modification-was-dead-verified-fixed) S3-20).

---

## 3. Order approval

`order_approved` ([`trader.py`](../gym_continuousDoubleAuction_jax/envs/agent/trader.py)) gates every order on two conditions:

1. **NAV must be positive.** A bankrupt trader can place nothing.
2. **The opening portion must be cash-backed.**

The second condition is the subtle one, and it is right. Only the part of an order that
*increases* exposure needs cash:

```text
opening_size = size                          if the order adds to the position (or opens one)
             = max(0, size − |net_position|) if it reduces, covers or flips it
an order with opening_size 0 only closes:  always allowed
```

You never need capital to flatten (`opening_size` in `trader.py`). Otherwise
`opening_size × est_price` is compared against `cash`, in integer units, plus, for a `modify` or a
`limit` at a price the trader already rests at, the escrow the order being replaced gives back,
since `release` returns it before the new quote is processed.

   Also spendable: escrow held against this trader's resting orders that would only *close* its
   position (`closing_escrow`, capped at `|net_position|`, oldest order first). That cash backs a
   fill that can only reduce risk; treating it as spent refuses most orders of a committed trader
   ([29](29_fixed_issues.md#s1-5--the-cash-check-is-bypassable-position-is-not-bounded-by-capital-verified-fixed) S1-5,
   [16](16_verification_log.md) §16.18). `cash` may therefore sit below zero by at most that
   amount while both orders rest; `cash + cash_on_hold` never does and NAV is unaffected.

3. **A `cancel` is never cash-checked.** It places nothing and only releases escrow, so a trader with all its cash escrowed can always
   cancel to free it ([29](29_fixed_issues.md#s2-13--a-cancel-was-cash-checked-like-a-new-order-so-an-over-committed-trader-could-not-cancel-verified-fixed) S2-13). Only the `nav > 0` gate applies to it.

A market order pays every level it sweeps, so it is priced level by level (`sweep_cost`): the contracts that only close a position are free, and the ones that open
risk are charged at the price of the level they reach, walking the opposite side from the touch. The
trader's own resting orders on that side are skipped, since self-match prevention cancels them
before the order meets the book. A thin book costs only what it can fill (the rest lapses), and an
empty one falls back to the last tape price, then to 1 ([29](29_fixed_issues.md#s2-14--a-market-order-is-cash-checked-at-the-touch-but-pays-every-level-it-sweeps-verified-fixed) S2-14, `test_overdraw.py`).

A buy that takes a **short** flat, or past flat, also reserves the loss it realises
(`loss_on_cover`). Cash moves for the closing part of an order only when the position reaches
zero: a partial close pays the lots' market value and leaves the result in the value of the lots still
open, and the last lot settles the whole `position_val` into cash. A long's is its market value, but a
short posted its notional as collateral and is worth `2 × cost_basis − |position| × price`, which is
negative once the price passes twice the entry. Covering it then takes that much out of cash, so the
order needs it on top of anything it opens (a flip), and a trader whose short is under water by more
than its free cash cannot flatten it with an order; `liquidation` is what removes it
([29](29_fixed_issues.md#s2-15--closing-a-losing-position-realises-the-loss-into-cash-without-a-cash-check-verified-fixed) S2-15). A resting bid that would cover the short owes that
loss when it fills, but its reserve is not escrowed, so later opening orders must leave it in cash
(`resting_cover_loss`, bounded by the highest resting limit, the same shape as the resting
maker fee). The loss is not a notional, so no fee is charged on it, at queue time or at clearing.
Covering in pieces is no way round the reserve: the final piece is checked against the basis the
earlier ones left, and the total realised is the same as for one order.

Under `step_clearing: "batch"` the price is not known when the order is queued, so the check there
is only a first filter; the clearing price is checked again after it is chosen
([06](06_action_space.md) §8.2).

The hard case is a flip: long 10, sell 20, and only the 10-lot short leg needs cash. The RLlib
implementation's `test_cash_check.py` pins it, and the JAX `test_trader.py` and
`test_place_order.py` compare the two cash checks on random streams.

**Rejections are counted, but cost nothing.** A refused order changes nothing and never reaches
the book, but it increments `num_rejected_step`, which travels out in the info and is reduced into
the `order_rejection_fraction` metric per episode. An agent that is quiet because it chose to be
and one whose every order is refused for want of cash are distinguishable from the metrics alone.

Dead `modify` and `cancel` actions are counted too. One that names no resting order changes
nothing, increments `num_unmatched_step`, and is counted per episode in `progress.jsonl`
(`module_stats` `unmatched`, [11](11_logging_and_observability.md) §1.2). Agents see their own resting orders in the own-book
block, and the miss itself arrives in the next observation as `unmatched_last_step`
([05](05_observation_space.md) §1.0.1).

---

## 4. Position transitions

`book_trade` ([`account.py`](../gym_continuousDoubleAuction_jax/envs/account/account.py)) books one fill for one account: it
increments the trade counters (including `num_passive_fills_step` when the account was the resting
party), then applies the transition the position's sign and the fill's side select. Every branch is
computed and the right one picked with `jnp.where`, so one compiled function books every fill:

| Transition | Behaviour |
|---|---|
| Flat → open | Open the position at the trade price |
| Increase (same side) | Add to the position and the basis |
| Decrease (opposite side, smaller than position) | Realise P&L on the closed portion, release capital, reduce the basis |
| Full cover (exactly flat) | Realise everything; position and `position_val` go to zero |
| **Flip** (opposite side, larger than position) | Close the old position *and* open the new one in the same fill |

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Flat: reset
    Flat --> Long: bid fill (open)
    Flat --> Short: ask fill (open)

    Long --> Long: bid fill (increase)<br/>basis grows
    Long --> Long: ask fill, size < position<br/>(decrease) realise part
    Long --> Flat: ask fill, size == position<br/>(cover) realise all
    Long --> Short: ask fill, size > position<br/>(flip) close then open

    Short --> Short: ask fill (increase)
    Short --> Short: bid fill, size < position<br/>(decrease)
    Short --> Flat: bid fill, size == position<br/>(cover)
    Short --> Long: bid fill, size > position<br/>(flip)
```

The flip case is the one most toy exchanges get wrong. If a trader is long 1 and sells 2, the
first unit closes the long (releasing capital) and the second opens a short (locking capital), in
a single fill, with `net_position` moving from +1 to −1 and cash/NAV preserved throughout. The
reference package's tests cover it as aggressor and passive, in both directions, and the JAX tests
compare the two ledgers on it.

---

## 5. Mark to market

`mark_to_mkt` ([`calculate.py`](../gym_continuousDoubleAuction_jax/envs/account/calculate.py), applied to every account at once by
`account.mark_to_mkt`) revalues each account at the mark each step: the mid of a two-sided book,
else the last trade:

```python
raw_val      = cost_basis                                # exact sum of trade values
mkt_val      = |net_position| * mkt_price                # one product
profit       = mkt_val - raw_val   if long   else   raw_val - mkt_val
position_val = raw_val + profit    # = mkt_val for a long, 2*cost_basis - mkt_val for a short
prev_nav     = nav
nav          = cash + cash_on_hold + position_val      # cal_nav()
max_nav      = max(max_nav, nav)                       # update_peak(): once per step, after the liquidation cascade
total_profit = nav - init_nav
```

Worked:

- **Long 1 @ 100**, price → 110: NAV +10. Price → 90: NAV −10.
- **Short 1 @ 100**, price → 110: NAV −10. Price → 90: NAV +10.

Three properties of this design matter downstream:

1. **`prev_nav ← nav` happens inside the mark**, so the reward's `nav − prev_nav` is a genuine
   one-step delta — but only on steps where the tape is non-empty. On a step with no trades the
   mark is not recomputed at all and `nav_change` spans a multi-step gap. Before the first ever
   trade of an episode, rewards are exactly 0.
2. **`max_nav` is monotone non-decreasing within an episode.** This is what makes the reward's
   drawdown term a *level* charged every step — see [07_reward_function.md](07_reward_function.md)
   §4.1.
3. **A thin book moves the mark.** With a one-sided book the mark is the last print, so a single
   1-lot trade re-marks the market for every participant. Self-match prevention stops a trader
   printing against itself, but two traders can still move a thin book's mark; see
   [13_perspective_financial_trader.md](13_perspective_financial_trader.md) §3.2.

---

## 6. Worked example: partial fill

Agent A bids 2 @ 100; Agent B sells 1 @ 100.

| Stage | A's cash | A's hold | A's position value | A's NAV |
|---|---|---|---|---|
| After placing the bid | −200 | +200 | 0 | unchanged |
| After 1 unit fills | −200 | 100 | 100 | unchanged |

One unit stays escrowed against the still-resting half of the order; the other has become a
position. Wealth never moved.

---

## 7. Risk controls: what exists and what does not

### Present

- **Solvency gate** — no new orders once `nav <= 0`.
- **Buying-power check** on the risk-increasing portion only (§3).
- **Full cash collateral** on both longs and shorts at `initial_margin` 1.0, or a set share of it
  with the rest lent (§8.1).
- **High-water mark** tracked per account and taxed by the reward.
- **Maintenance margin and liquidation** (§8) — a trader whose equity falls to
  `maintenance_margin` of its position's value is closed out in the book, with ADL for the
  remainder.

### Absent

| Gap | Detail |
|---|---|
| **No position limit** | Nothing caps `net_position`. Size is bounded only by cash and by the action space's `limit_max_size = 1000` (a full-scale draw is ≈ 500 contracts). |
| **No borrow / locate on shorts** | Unlimited short capacity subject only to cash. |
| **No borrow cost or funding** | Exchange fees exist (§9) and ship at 0; there is still no borrow cost on shorts and no funding on inventory. |
| **No intraday risk limits** | No max loss, no max order size relative to NAV, no fat-finger check. |
| **Drawdown is punished but not constrained** | The reward taxes it; nothing prevents it. |

A bankrupt agent is terminated on the step its NAV reaches zero, and its resting orders are
pulled, so it neither trades on nor keeps paying the drawdown penalty
([29](29_fixed_issues.md#s2-4--bankrupt-agents-are-never-terminated-verified-fixed) S2-4).

---

## 8. Maintenance margin and liquidation

`liquidation` and `maintenance_margin` in the env config ([18](18_configuration.md) §3.0.3);
[`liquidation_helper.py`](../gym_continuousDoubleAuction_jax/envs/exchg/liquidation_helper.py).

**Why.** The solvency gate alone terminates a trader at `nav <= 0` and pulls its resting orders,
but leaves its position open and marked to the end of the episode. A short has no loss ceiling, so
a bankrupt short would go on losing, and every contract of that loss would be a gain for the agents
on the other side, paid by a counterparty that cannot act. Real venues close a position while its
collateral still covers the close; this is that. What happened before it existed is in
[29](29_fixed_issues.md#04-8--a-bankrupt-traders-position-stayed-open).

### 8.1 The trigger

At the end of every step, after `mark_to_mkt`, a live trader is liquidated when

```
nav <= maintenance_margin * |net_position| * mark
```

At the default `initial_margin` of 1.0 positions are fully paid (§3 escrows 100% of an opening
order), so a long's equity never falls below its value and **only shorts can breach**. An all-in short at entry price `E` has
`nav = |pos| * (2E - mark)`, so it breaches when the mark reaches `2E / (1 + m)`, a rise of
`(1 - m) / (1 + m)`: 54% at the default `m = 0.3`, where the solvency gate alone needed 100%. 0.3 is the maintenance US brokers
apply to short stock (FINRA Rule 4210). `maintenance_margin = 0` liquidates at bankruptcy.

**Leverage** (`initial_margin`, issue #512). With `initial_margin` `k` below 1.0 a trader posts `k` of
a position's notional (and of a resting order's) and the exchange lends the rest: the borrowed part is `(1 - k) x cost_basis`,
and a position's value to its holder is its fully funded value less that part. A long can then breach too: at full leverage it
breaches after an adverse move of about `k - m`, 5% at `k = 0.1` and `m = 0.05`. Fees stay on the whole notional. Every amount is
exact (the margin is held in even money units, and every notional is a multiple of half a unit), so NAV is conserved to the unit
through every close-out. The RLlib reference accepts the key only at 1.0, its fully funded ledger
([divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md), entry 68).

### 8.2 The close-out, in the order a venue runs it

1. **Margin call.** Every resting order of the trader is cancelled; their escrow returns to cash.
2. **The book (A).** An immediate-or-cancel order for the whole position goes to the book on the
   closing side, limited to the trader's **bankruptcy price** — the worst price at which its NAV is
   still ≥ 0 *after the taker fee the close pays*: `(mark + nav / |pos|) / (1 + rate)` for a short
   being bought back, `(mark - nav / |pos|) / (1 - rate)` for a long being sold, with `rate` the
   taker fee as a fraction (at 0 it is `mark - nav / net_position`). Snapped to the tick on the
   conservative side. At NAV ≤ 0 there is no equity to bound the close, so the band is the touch
   (the best opposite price, that level only) and ADL takes the rest ([29](29_fixed_issues.md#from-the-2026-10-07-review)
   R-3); a `maintenance_margin` of 0 is refused. The fills
   are ordinary trades against orders other agents chose to rest, settled like any other fill, and
   they print. Nothing is left resting. With NAV already ≤ 0 (a gap through bankruptcy in one step)
   and nothing resting on the opposite side, the limit is the mark itself and everything goes to ADL.
3. **Auto-deleveraging (B).** What the book could not absorb inside that band is transferred **at
   the trigger mark** to the live traders on the opposite side, pro rata to their positions, whole
   contracts, largest remainder first. Positions sum to zero, so the opposite side always holds
   enough; at the mark the breach was measured at, the transfer moves nobody's NAV — it only
   shortens positions. It is not printed: it is a transfer, not a trade anyone chose.

```mermaid
flowchart TD
    A["after mark_to_mkt"] --> B{"any live trader with<br/>NAV <= maintenance_margin x |position| x mark?"}
    B -->|"no"| Z["done: build the observation and reward"]
    B -->|"yes"| W["take the most distressed<br/>(lowest NAV / position value)"]
    W --> MC["1 · margin call:<br/>cancel every resting order, escrow back to cash"]
    MC --> G{"liquidation mode"}
    G -->|"market_adl"| BK["2 · the book: IOC order for the whole position,<br/>no worse than the bankruptcy price"]
    G -->|"gradual_adl"| FR["freeze the account; close one slice of<br/>ceil(remaining / steps_left) in the book now,<br/>the next slices on later steps"]
    BK --> R{"anything left?"}
    R -->|"yes"| ADL["3 · ADL: transfer the rest at the mark<br/>to opposite-side traders, pro rata"]
    R -->|"no"| RM
    ADL --> RM["re-mark: the forced fills may have<br/>moved the mark and put others in breach"]
    FR --> RM
    RM --> B
```

Under `gradual_adl`, a slice the book cannot absorb rolls into the next one, and ADL closes what is
left on the last step of `liquidation_horizon` (§8.5).

The trader is then flat. With `nav > 0` it keeps trading on what is left, as a margin-called
account does. With `nav <= 0` the solvency gate terminates it as before — but flat, so its NAV is
frozen and exact. The shortfall of a gap stays on the account as a negative balance: there is no
insurance fund, and none is needed for the ledger, which conserves regardless.

A liquidation can put another trader in breach — its forced order fills others' resting orders and
moves the mark — so the check repeats, most distressed first, until nobody is: the cascade a short
squeeze produces. Each round either starts a liquidation (once per trader) or leaves a trader flat, so the loop ends
within `2 × num_of_agents` rounds.

### 8.3 What the rest of the env sees

- **Reward.** The close-out happens before the reward is computed, so its cost is in this step's
  `nav_term`. The re-mark after each liquidation restores `prev_nav`, so the reward still spans the
  whole step rather than only the liquidation's slice of it.
- **`trade_penalty`** does not charge forced fills or ADL legs: `num_trades_step` counts orders the
  agent placed. `num_trades` (cumulative) does include them.
- **Info and the episode record.** `num_liquidations_step`, `liquidated_book_qty_step` and
  `liquidated_adl_qty_step` on the liquidated trader; `adl_qty_step` on each trader ADL took
  contracts from.
- **Training metrics.** `liquidations` (per episode) and `liquidation_adl_fraction` — the share of
  liquidated contracts the book could not absorb. A rising ADL share means forced orders are
  meeting a book too thin for them.
- **`liquidation: "off"`** is the behaviour before this section existed.

### 8.4 Worked example

Four traders with 10,000 each. A is short 90 @ 100 against B's bid; C bids 1 @ 170 and D offers
50 @ 180, so the mid is 175 (the reference package's `test_liquidation.py`; the JAX
`test_liquidation_helper.py` compares the two engines).

| | |
|---|---|
| A's NAV at the mark | 10,000 − 90 × 75 = **3,250** |
| Maintenance required | 0.3 × 90 × 175 = 4,725 → **breach** (still solvent) |
| Bankruptcy price | 175 + 3,250 / 90 = 211.1 → **211** |
| Book | buys D's **50 @ 180**, inside the band; nothing else rests |
| ADL | the other **40** from B at 175; B goes from long 90 to long 50 |
| A afterwards | flat, NAV 3,250 − 50 × (180 − 175) = **3,000**; keeps trading |
| Total NAV | 40,000, exactly |

### 8.5 Gradual liquidation: `liquidation: "gradual_adl"`

A real liquidation engine does not dump a large position into the book in one go; it works it
over time so the book can refill between pieces. `gradual_adl` does that, over at most
`liquidation_horizon` steps (default 10):

1. **On breach** the margin call pulls the resting orders as before, and the account is **frozen**:
   `steps_left = liquidation_horizon`, and `order_approved` refuses every order
   while it is set. The action mask asks that same function, so it shows only pass - the policy can
   see it is being liquidated. The first slice is closed in the same step.
2. **Each step** one TWAP slice, `ceil(remaining / steps_left)`, goes to the book as an
   immediate-or-cancel order inside the bankruptcy band **recomputed from that step's NAV and
   mark**. What the book does not take rolls into the later slices.
3. **On the last step** ADL closes whatever is left, at that step's mark.
4. **If NAV reaches zero meanwhile** - the price ran further while the position was being worked -
   there is no equity left for a slower close to protect, and the remainder is closed at once:
   book at the mark, ADL for the rest. So no trader is ever terminated holding a position.

Once started it runs to completion, as on a real venue: a price that swings back does not hand a
half-closed position back. It is counted once, in `num_liquidations_step` on the step it starts;
the steps left are in the info and the episode record. A horizon of 1 is `market_adl` exactly.

The trade-off is the one real engines weigh. Spreading the close gives the book time to refill and
moves the price less per step, so more of the position is closed in the market and less by ADL;
but the position stays open for longer, and a price still moving against it costs the liquidated
trader more before it is flat. Measured under random play at the training config
([17](17_changelog.md) §57): the ADL share falls from 88% (`market_adl`) to 48% at a horizon of 10
and 13% at 30, while the liquidated trader's NAV change between trigger and flat goes from -1.9k to
-40k and -56k.


## 9. Exchange fees

Two config keys, `maker_fee_bps` and `taker_fee_bps`, charge each fill a fee in basis points of its
notional (`price × quantity`). Both ship at **0**, so nothing changes until a run sets them
([18](18_configuration.md) §3.0.4).

- **Who pays.** The record's `init_party`, the aggressing order, is the taker and pays
  `taker_fee_bps`. Its `counter_party`, the resting order, is the maker and pays `maker_fee_bps`.
  Under `step_clearing: "batch"` a counter party that arrived in the same batch is booked as an
  `init_party` but is still the maker. A negative maker rate is a rebate. A batch has no real
  aggressor, so which of two same-batch orders pays the taker rate follows the record's initiator,
  which a tick rule picks ([29](29_fixed_issues.md#from-the-2026-10-07-review) R-1): the buyer if the clearing
  price is above the pre-batch mid, the seller if below, the last direction if equal. With unequal
  rates the choice is still a convention, and equal rates (or `step_clearing: "sequential"`) avoid it.
- **How.** `book_trade` takes the fee out of `cash` as the last step of booking a fill, so it
  flows through NAV, the reward's `nav_term` and the drawdown like any other loss. A rate is held as
  integer rate units (`bps × 10^4` at the default scale, at most 4 decimals of a basis point), and
  the fee on a fill of `notional_ticks` is `notional_ticks × rate_units` money units: one integer
  product, exact (`money.fee_units`; register entry 4).
- **Where it goes.** Each account keeps `fees_paid`. The exchange's take is their sum, and money is
  conserved with it counted: `Σ nav + Σ fees_paid == starting cash`, which is `nav_residual == 0`
  (§1).
- **What pays nothing.** A self-trade (a fill against the trader's own resting order, which self-match
  prevention keeps from happening), and ADL, a transfer at the mark that the exchange imposes
  (`fee_role='none'`). The forced close in the book is an ordinary fill and pays, including each slice of a
  `gradual_adl` close, so a liquidated trader's loss to the bankruptcy price includes the fee, and
  the band of §8.2 is priced to allow for it: the book stage cannot take NAV below zero even with
  fees on. What the tighter band refuses goes to ADL, which pays nothing.
- **Cash check.** §3's check reserves the largest fee on top of an order's notional, and also the
  maker fee every resting order of the trader's will owe if it fills (`resting_maker_fees`),
  because a resting order escrows its notional but not its fee, so that fee sits in cash until the
  fill. Without the second term a later order could spend it and the fee would be charged below
  zero. The check is on the order being placed, so a closing-only order is not charged the reserve:
  its fill returns proceeds that cover its own fee. The order a quote replaces is not counted twice, and a rebate owes nothing. With fees at 0
  it is the check as before.
- **Limits on the rates.** `taker_fee_bps >= 0`, and the pair must sum to `>= 0`: a rebate larger
  than the taker fee would let two agents trading with each other mint money. Each rate is within
  ±1,000 bps (`MAX_FEE_BPS`), a tenth of the notional, which catches a percentage typed as basis
  points. Anything else is a `ValueError` naming the key, raised when the exchange is built from
  config (`money.validate_fee_rates`), before anything is compiled. Under `market_variety` every
  maker and taker pair it could draw is checked the same way.

The proxies in the reward ([07](07_reward_function.md)) are separate and stay: they price the
*act* of trading in reward units whatever the fee, and the fee prices it in the ledger. Turning fees
on changes the game, so compare runs with and without them before reading anything into a result.
