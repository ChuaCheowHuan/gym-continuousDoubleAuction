# Phase 3: the exchange (2026-12-21)

Phase 3 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is gym-CDA's exchange layer, about 4,000 lines in `envs/exchg/`. It is split into six parts, each its own PR with its own differential tests:

| Part | gym-CDA file | Lines | State |
| --- | --- | --- | --- |
| 3a | `action_helper.py` | 570 | **done below** |
| 3b | `state_helper.py` (the observation, the levels book mode) | 1,162 | **3b-i and 3b-ii done below** (the public part; the private block, the trade tape, the bounds); 3b-iii not started (the levels mode) |
| 3c | `reward_helper.py`, `done_helper.py`, `terminal_value.py` | 510 | **done below** |
| 3d | `liquidation_helper.py` | 492 | **done below** |
| 3e | `info_helper.py`, `exogenous.py` | 628 | **done below** |
| 3f | `exchg_helper.py`, `venue.py`, `shared_state.py`: the step | 757 | **done below** |

Marks: (measured) = from a run on 2026-12-21.

## 3a: action decoding

`envs/exchg/action_helper.py`:

| gym-CDA | JAX |
| --- | --- |
| `Action_Helper.__init__` (the sizes, the tick, the mask switch, from config) | `ActionConfig` and `from_config()`, read from the same files |
| `_set_action_mkt_depth`, `_set_size`, `_set_price`, `_snap_price` | `decode`, `set_price`: category to side and type; the size fraction to a size (round half to even, then the minimum); the price level and offset to a price (never below one tick); a market order has no price |
| `set_actions` (a category of 0 passes) | `decode(...).acting` |
| `rand_exec_seq` | `exec_sequence`: a random order of the acting agents, passes last |
| `action_mask_for` | `action_mask`: a modify or cancel needs a resting order on its side; a market or limit order must pass the cash check at the smallest size, a bid limit at the cheapest level, an ask limit at the reference price |
| `mkt_order_max`, `limit_order_max` | `mkt_order_max`, `limit_order_max` |

Not in 3a: the `levels` book mode, which reads the observation's snapshot of the book (entry 30). Differences are entries 29 to 31 of [parity_divergences.md](parity_divergences.md).

### How 3a is checked

- **Decoding against a real env.** 600 random actions (the reference price varied from 1 to 400, so the one-tick floor binds; a third of the size fractions are halves of a size step, where round half to even matters) go through a real gym-CDA env's `_set_action_mkt_depth` and the JAX `decode`: side, type, size, price and slot equal. Each of the four order types and the pass was reached more than 20 times, and the price floor binds in some.
- **A whole step.** Four agents' actions through `set_actions` and `decode` agree on who acts and who passes.
- **The mask.** 3 seeds x 25 steps x 5 traders on a real env, the book and accounts copied into arrays after every step: the nine-entry mask is equal, and it refused more than 20 categories. A sweep of one trader's cash across the range between the cheapest bid and the reference price on an empty book shows the mask changing at exactly the same cash values as gym-CDA's.
- **The arrival order** is checked as a property: a permutation of the acting agents with the passes after them, different across keys, the same for one key.
- **The tests can fail.** A bug planted in the decoder, one at a time, failed the tests each time (8 of 8): a size rounded down, no price floor, an offset in the wrong direction, a market order using the limit size range, the wrong cheapest-bid level, an ask limit checked at the bid price, a modify checked against the wrong side, and passes not last. The two mask mutants survived the random states and were killed by the cash sweep.

The package has 596 tests, all passing.

## 3b-i: the public observation

`envs/exchg/state_helper.py` holds what every agent sees of the market. Each step the book is summarised into a snapshot (the best `k_rows` price levels on each side, sizes summed per level), turned into a frame (the snapshot plus the mid, the spread in ticks, the mid's return since the last frame, and the signed volume, count and direction of the trades since the last frame), and the last `n_hist` frames are normalised against the current reference price and concatenated into one float32 vector. gym-CDA's pieces map as follows: `set_agg_LOB` is `snapshot` and `make_frame`; `_l1_prices`, `mid_price`, `_snap_to_tick`, `reference_price` and `_trade_flow` keep their names; `_normalise_frame` and `_grid_rows` are `normalise_frame`; `_stack` is `stack`; `reset_traders_agg_LOB` and `prep_next_state` are `reset_state` and `prep_next_state`, which carry the history as an `ObsState` (the frames, the latest snapshot, the previous mid) in place of the env's attributes.

The trades since the last frame are an argument, `StepTrades` (price, quantity, whether the buyer initiated), because the JAX book keeps no tape (entry 12). Prices are in price units, as gym-CDA's, and the arithmetic is float64 with the output cast to float32.

Differences are entries 32 and 33 of the [register](parity_divergences.md). The private block, the tape and the bounds are 3b-ii, below.

### How 3b-i is checked

`test/test_state_helper.py` runs a real gym-CDA env on random actions and wraps its `prep_next_state` and `reset_traders_agg_LOB` to record what each read (the book, the last price, the trades since the last frame, the frame history before) and what each produced (the frame history, the snapshot, the stacked observation, the mid, the reference price). The same inputs go through the JAX functions and every output must equal gym-CDA's: frames and snapshots to 1e-12, the float32 stack to 1e-6. Three seeds of 40 steps, the reset state, a hand-built book with 150 orders (more levels than the snapshot holds, several orders on one level), and a check that the layout and config equal gym-CDA's.

Planted bugs, one at a time (measured): 12 of 13 failed the tests. The survivor divides the spread by the tick, which cannot differ while the tick is 1, the default; it is equivalent at the shipped config. The tests do not check a tick other than 1, since gym-CDA's own grid mode is exercised only at the default.

## 3b-ii: the private block, the trade tape and the bounds

Added to `state_helper.py`:
- `private_state` is gym-CDA's `set_private_state`: 41 floats for one agent. The position through `tanh`, the account fields over the agent's starting NAV, the gap of its entry price to the mid, the time left, its own resting size at each of the `k_rows` levels from the reference price on each side (`own_book`), its order counts capped at 1, whether an order was refused last step, and the nine-entry action mask (3a's `action_mask`).
- The trade tape (`trade_history` N, default 0): `ObsState` gains the last N prints (frame, signed size, price) and a count; `prep_next_state` appends the step's trades in order, keeping the newest N, and adds `trade_block` (newest first) to the public vector, as gym-CDA's `_trade_block`.
- `bounds` gives the low and high of every entry of the full observation from the same config, and `observation` clips the public and private parts together and counts what the clip changed (`num_obs_clipped_step`).

`from_config` takes a `trade_history` override and reads `position_scale`, the time-left horizon (the latest an episode can end) and `max_own_orders` from config.

### How 3b-ii is checked

Against a real gym-CDA env after every step (3 seeds' worth: 40 steps x 5 agents, with the refusal flag set by hand on some agents since gym-CDA clears it by the end of a step): the 41-float private block equals `set_private_state` to 1e-6. A hand-built book of 120 orders checks the own-book distances, the cap of the counts and a step past the horizon. The tape block is compared over 40 steps with `trade_history` 3 (so it fills and overflows), the bounds with N of 0 and 3 against the env's own `obs_low` and `obs_high`, and the clipping against `np.clip` including the count.

Planted bugs, one at a time (measured): 19 of 19 failed the tests. Three survived the first version of the tests (no clamp on the time left, no cap on the counts, a wrong clip count) and each was killed by a test added for it.

Not done: the `levels` book mode (3b-iii), which changes the snapshot, the frame normalisation, the own book and the price mapping of the action layer.

## 3c: reward, bankruptcy and terminal valuation

Three files in `envs/exchg/`, each the counterpart of gym-CDA's:
- `reward_helper.py` (`RewardModel`): `set_reward` for every trader at once. Six signed terms, in gym-CDA's order and summed left to right: the change in NAV over starting NAV (losses weighted by `loss_multiplier`), minus a charge per order and per trade, minus the coefficient times the signed change in drawdown, plus the passive-fill bonus, minus the dead-action charge. It returns the reward, the six terms and the drawdown level to carry to the next step. `nav` and `prev` override the NAV the change ends and starts at, for the terminal and liquidation valuations.
- `done_helper.py` (`EpisodeStatus`): `set_done` terminates each trader whose NAV is zero or less, once, and cancels its resting orders (the escrow returns to its cash); `set_all_done` says whether every trader is out, whether the step is the horizon's last, and which agents are still active. The set of traders already out is a bool array the caller carries.
- `terminal_value.py`: `terminal_navs` (each trader's NAV with its position closed against the book without trading, best price first, skipping its own orders, taker fee, haircut on what the book cannot take; `pro_rata` or `independent` sharing) and `settlement_nav`.

Not in 3c: choosing when each valuation applies (the `terminal_valuation` and `step_valuation` switches in the step) and the exogenous fundamental that settlement pays at; both are 3e and 3f. Differences are entries 36 and 37 of the [register](parity_divergences.md).

### How 3c is checked

- **Reward** (`test/test_reward_and_done.py`): real gym-CDA traders with counters, previous NAV, peak NAV and drawdown set to varied values (gym-CDA clears the counters by the end of a step) go through `RewardModel.set_reward` and the JAX function with random coefficients, and the reward, each term and the drawdown carried on are compared to 1e-12, including the NAV overrides, a NAV above its recorded peak, and both signs of the loss weighting.
- **Episode status:** bankrupt traders (one at exactly zero NAV, one already out and not terminated again) are terminated in both on a crowded book; the book, the cash and escrow, the flags and the done set are compared. `set_all_done` is compared over five horizon and trader-count cases.
- **Terminal valuation** (`test/test_terminal_value.py`): positions set by hand on real traders against a book crowded with orders from every trader; every trader's NAV under both sharing rules, three haircuts and two fees, to one money unit. A separate test reaches each case the walk can meet (thin book, deep book, an empty side, a holder's own orders skipped, two holders on one side). Settlement NAV at four values.

Planted bugs, one at a time (measured): 29 of 29 failed the tests. Three survived the first version (the previous-NAV override ignored, the drawdown not floored at zero, bankruptcy at NAV below rather than at or below zero) and each got a case.

## 3d: liquidation

`envs/exchg/liquidation_helper.py` is gym-CDA's `LiquidationEngine`. `liquidate(cfg, book, accs, liq, live, last_price2)` runs a step's liquidations from the state after marking:
- **Trigger** (`in_breach`): NAV <= `maintenance_margin` x |position| x mark, exact in integers (the mark is in half-ticks, so the limit is `margin_units x |position| x mark2 / 2`).
- **Close-out** (`_liquidate_one`): the margin call cancels the trader's resting orders; an immediate-or-cancel order for the whole position goes to the book inside the **bankruptcy price** (`bankruptcy_price`: the worst price at which NAV stays >= 0 after the taker fee, rounded the safe way, never below one tick; with NAV <= 0 the touch); what the book could not take is transferred at the trigger mark to the live traders holding the opposite position, pro rata (`_deleverage`, `_pro_rata`: whole contracts, larger remainder first, then lower ID). Forced fills and transfers are not counted in the trader's step counters, and ADL is not printed.
- **Gradual** (`gradual_adl`): the account is frozen, each step closes `ceil(remaining / steps_left)` in the book inside a band recomputed from that step's NAV (`_close_slice`), ADL takes what is left on the last step, a trader whose NAV reaches zero meanwhile is closed in full, and one flattened by another's ADL is released. Slices run most distressed first.
- **Cascade**: after each close-out every account is re-marked (keeping `prev_nav`), and the loop repeats, most distressed first, for up to `2 x traders` rounds. `off` only pulls the orders of bankrupt traders.
- `mark_price2` is gym-CDA's `mark_price` (the midpoint of a two-sided book, else the last print, else a one-sided quote; `last` skips the midpoint and the quote), in half-ticks, 0 for none.
- The state gym-CDA keeps on the account is `Liq` (steps left and the per-step counters), carried by the caller with the last print.

Not in 3d: the call from the step (3f) and the per-event record (entry 38). Differences are entries 38 and 39 of the [register](parity_divergences.md).

### How 3d is checked

`test/test_liquidation_helper.py` runs real gym-CDA envs (6 traders, 25 random steps, 60 resting orders from every trader, cash cut so that traders breach the margin or go bankrupt) through `env.liquidate()` and through the JAX engine from the same state, in 6 configurations (`market_adl` at margins 0.3, 0.9 and 0.6 with a 25 bps taker fee, `gradual_adl` at two settings across several rounds, `off`) on 11 seeds each: afterwards every order of the book and its clock, the ledger fields of every account, the five liquidation counters and the last print are equal. Separate tests compare the mark price in six states of the book for both sources, the trigger and the bankruptcy price for random equity (with and without a touch, long and short, three fees), the pro rata split on 400 random positions, the trigger exactly at the margin, a trader at exactly zero equity, a gradual liquidation whose equity runs out or that is flattened, and a holder that is already out.

Planted bugs, one at a time (measured): 32 of 32 failed the tests. Five survived the first tests (the trigger at the margin, a gradual close-out counted twice, zero equity, ADL to a trader already out, a flattened gradual liquidation not released) and each got a case.

One difference the tests found in gym-CDA: its pro rata split rounds each share to 28 significant digits, so two holders whose remainders are exactly equal (1/34 and 18 x 18/34 - 9) are ordered by rounding noise, not by ID. The port breaks exact ties by ID, as gym-CDA's docstring says; the tests compare against gym-CDA with exact fractions and check that the two differ only on an exact tie (entry 39).

## 3e: the info record and the exogenous market

- `info_helper.py` (`InfoBuilder`): `set_info` builds one `Info` record of arrays over all traders with gym-CDA's fields: reward, NAV, counters, account fields (money in price units as floats), drawdown, the liquidation counters, realised and unrealised P&L at the mark, the step's fills, whether the agent passed, the six reward terms, and the market's last price, best bid, best ask and spread (NaN where gym-CDA has `None`). Turning the record into dicts and JSON is the caller's job, outside `jit` (entry 40).
- `exogenous.py` (`ExogenousMarket`): the fundamental (`advance`: mean reversion, noise and jumps, or the mid of a recorded book; `expected_settlement`), the market makers (`make`: requote `levels` a side around the anchor moved against inventory), the informed takers (`informed_order`: the fundamental seen late and noisy, taken at the touch beyond a threshold, bounded by room under `max_position` and the size at the touch), the noise takers (`noise_order`), the replay trader (`replay_quote`), `reset` (the replay's first row, the anchor, the first quotes), `quote` and `before_actions` (the top of a step: advance, requote, return the takers' market orders, informed first). Quotes go through the same `place_order` as any order, so they cross, escrow and fill as gym-CDA's do.
- **Randomness** (entry 41): a step's random numbers are one `Draws` record from `draw(cfg, key)`; everything from the draws on is deterministic. gym-CDA's numpy stream is not reproduced, the distributions are.

Not in 3e: building the background accounts into the step's account array (`seat_accounts` makes them; 3f places them after the agents), the `terminal_valuation: "settlement"` switch that reads `value(state)` (3f). Differences are entries 40 to 42 of the [register](parity_divergences.md).

### How 3e is checked

- **Info** (`test/test_info_helper.py`): real traders after random steps, with counters, drawdown and liquidation fields set to varied values, a market with one side empty, through `InfoBuilder.set_info` and the JAX record: every numeric field of every agent agrees (the three fields computed from the entry price to the unit-per-contract slack of entry 18), the passes, the six terms and the market fields.
- **Exogenous** (`test/test_exogenous.py`): a real gym-CDA env with the key on (2 makers, 2 informed, 3 noise traders, and a replay trader reading a recorded CSV with missing levels), with the generator wrapped in a recorder; the recorded numbers become the JAX `Draws` and, around every `reset` and every `before_actions`, the book, the accounts (cash, escrow, positions, counters), the fundamental's path, the last price and the takers' orders must be equal. Three seeds and both informed size modes, `ou_jump` with a random replay start and `replay` from the first row, the settlement expectation, the shape of the draws, and three edge cases: the fundamental floored at a tick, makers whose centre falls to zero, an informed trader at its position limit.

Planted bugs, one at a time (measured): 31 of 31 failed the tests (three survived the first tests and each got a case; one planted bug could not be applied after reformatting and is not counted).

## 3f: the step

`envs/exchg/exchg_helper.py` is gym-CDA's `reset` and `step` (the env's and `Exchg_Helper`'s) with the pieces of 3a to 3e wired in. The state is one `EnvState` (book, accounts, liquidation state, done flags, observation history, background state, the tape, the last price, step and horizon, and what the reward and the step valuation carry from step to step); a step is a pure function of it, an `Action` (the five heads of every agent) and a step's random numbers.

The order of a step, as gym-CDA's:
1. **Decode** the agents' actions against the reference price of the book as it stands (a snapshot of the live book: gym-CDA's "stale snapshot" flag only ever says the book changed since its last one, so a fresh snapshot is the same number).
2. **Background traders**: the fundamental moves, the makers and the replay trader requote, the takers' market orders join the agents'.
3. **Orders** reach the book in the arrival order: each matching on arrival (`sequential`), or queued and cleared together at one price and settled (`batch`). A frozen account (a gradual liquidation under way) is refused.
4. **Mark**: the last price follows the tape's last print and every account is marked at the mark price. **Liquidate** (3d), which re-marks after each close-out and so moves the last price again. **Peak NAV** recorded.
5. **Next frame**: the book is summarised with the trades since the last frame (the `Tape`, then consumed).
6. **Outputs**, agent by agent in ID order, for the agents still live: observation (the book it sees already lacks the orders a bankrupt agent before it had), reward (with the terminal or step valuation of 3c), the bankruptcy check (cancelling the agent's orders), info, and the per-step counters cleared. The episode terminates when every agent is out or at the horizon, which terminates every agent still in it (#506, as gym-CDA); `all_truncated` is always false.

`reset_from` starts an episode from a given opening price and horizon; `reset` draws them from a key. `step_core` takes the arrival order and the background draws; `step` makes both from a key. `tape.py` replaces gym-CDA's `LOB.tape` (the last print and the trades since the last frame); the exogenous and liquidation functions of 3d and 3e take it in place of a bare last print and give back the same kind they were given.

Not in 3f: `market_variety` (a different matching rule, clearing or fee drawn at every reset, entry 43) and the `levels` book mode (3b-iii). Differences are entries 43 to 45 of the [register](parity_divergences.md).

### How 3f is checked

`test/test_exchg_helper.py` runs a real gym-CDA env (6 agents) and the JAX exchange from the same opening price and horizon on the same actions. Each step gets the arrival order gym-CDA shuffled into and, with background traders, the numbers its generator drew (recorded and handed over). After the reset and after every step: every live agent's observation (float32, 1e-5), reward (1e-9) and the six reward terms, terminated and truncated flags, the active agents, the info fields, the book (every order and the clock), every ledger field and counter of every account, the done set and the last price are equal. Configurations: sequential clearing with fees, batch clearing, `pro_rata` matching with the gradual liquidation (six seeds), the terminal and step valuations (`liquidation` and `liquidation`, each combination), background traders with settlement, and a replayed book. Cash is taken from some agents mid-episode (the same in both), so that there are margin calls, liquidations and bankruptcies in every run.

Planted bugs, one at a time (measured): 20 of 26 failed the tests. The six that did not are equivalent or covered elsewhere: the reference price rounded down rather than to nearest (the same at a tick of 1), the liquidation seeing every trader as live (a trader that is out is flat), a bankruptcy at NAV below rather than at or below zero (tested exactly in 3c), a bankruptcy counted again for a trader already out (the live test already excludes it), the bankrupt agent's orders left to the exchange's own cancel (the liquidation pass has pulled them), and the counters of a trader that is out cleared (they are zero).
