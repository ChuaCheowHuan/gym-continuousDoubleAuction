# Phase 3: the exchange (2026-12-21)

Phase 3 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) is gym-CDA's exchange layer, about 4,000 lines in `envs/exchg/`. It is split into six parts, each its own PR with its own differential tests:

| Part | gym-CDA file | Lines | State |
| --- | --- | --- | --- |
| 3a | `action_helper.py` | 570 | **done below** |
| 3b | `state_helper.py` (the observation, the levels book mode) | 1,162 | **3b-i done below** (the public part); 3b-ii not started (the private part, the trade tape, the bounds, the levels mode) |
| 3c | `reward_helper.py`, `done_helper.py`, `terminal_value.py` | 510 | not started |
| 3d | `liquidation_helper.py` | 492 | not started |
| 3e | `info_helper.py`, `exogenous.py` | 628 | not started |
| 3f | `exchg_helper.py`, `venue.py`, `shared_state.py`: the step | 757 | not started |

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

Not in 3b-i, all 3b-ii: the private block (own orders, the account fields, the mask), the trade tape block (`trade_history`), the bounds the observation is clipped to, and the `levels` book mode. Differences are entries 32 and 33 of the [register](parity_divergences.md).

### How 3b-i is checked

`test/test_state_helper.py` runs a real gym-CDA env on random actions and wraps its `prep_next_state` and `reset_traders_agg_LOB` to record what each read (the book, the last price, the trades since the last frame, the frame history before) and what each produced (the frame history, the snapshot, the stacked observation, the mid, the reference price). The same inputs go through the JAX functions and every output must equal gym-CDA's: frames and snapshots to 1e-12, the float32 stack to 1e-6. Three seeds of 40 steps, the reset state, a hand-built book with 150 orders (more levels than the snapshot holds, several orders on one level), and a check that the layout and config equal gym-CDA's.

Planted bugs, one at a time (measured): 12 of 13 failed the tests. The survivor divides the spread by the tick, which cannot differ while the tick is 1, the default; it is equivalent at the shipped config. The tests do not check a tick other than 1, since gym-CDA's own grid mode is exercised only at the default.
