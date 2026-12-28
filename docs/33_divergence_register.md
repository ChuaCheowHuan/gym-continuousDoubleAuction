# Where this version differs from the RLlib one

The JAX environment was ported from an RLlib implementation of the same exchange, which is no longer in the repository (tag `rllib-final`). The two were compared operation by operation, and the RLlib results that the tests still use are frozen in `gym_continuousDoubleAuction_jax/test/golden/`.

This page lists every place where the behavior is **not** the same. The rule: a difference that a comparison test finds and that is not on this page is a bug, until it is fixed or entered here. Code comments cite entries by number, so numbers are never reused.

A *money unit* is 10^-8 of a tick-contract, the smallest amount the ledger stores.

## Numbers and randomness

| # | Subject | RLlib version | JAX version | What you can notice | Pinned by |
| --- | --- | --- | --- | --- | --- |
| 1 | Random draws | numpy's generator | JAX's generator; every draw is an argument of the step | A seed gives a different stream. Given the same draws the step is equal | `test_exchg_helper.py`, `test_env.py` |
| 2 | Division in money | `Decimal`, 28 digits | integers with a written rounding rule | At most one money unit | `test_account.py`, `test_liquidation_helper.py` |
| 3 | Money range | unbounded | `int64`; starting cash below 2^62 units (about 4.6 x 10^10 tick-contracts) | A larger starting cash is refused at load | `test_money.py` |
| 4 | Fee rate decimals | any | at most 4 decimals in basis points | A finer rate is refused at load, never rounded | `test_money.py` |
| 5 | 64-bit mode | not applicable | importing the package turns on JAX's 64-bit mode for the whole process | Other JAX code in the process gets 64-bit defaults too | `test_money.py` |
| 11 | Prices and quantities | `Decimal` | integer ticks, integer contracts (`int32`) | None: the action layer only makes whole ones | none needed |
| 18 | `entry_vwap`, `realised_pnl`, a fee on a half-tick fill | 28-digit quotient | rounded half-even to a money unit | At most one money unit | `test_account.py` |
| 21 | Fee reserve in the cash check | exact product | the fee part rounded up to a money unit | Never reserves too little; at most one unit more | `test_trader.py` |
| 32 | Floating-point observation values | numpy float64, then float32 | JAX float64, then float32 | Frames agree to 1e-12, the stacked observation to 1e-6 | `test_state_helper.py` |
| 34 | Money ratios (`vwap_vs_mid` and others) | quotient of two floats | integer units converted to float64, then divided | Equal to float32 rounding | `test_state_helper.py` |
| 36 | Terminal valuation | exact fractions | float64 walk, rounded once to money units | Equal to one money unit | `test_terminal_value.py` |
| 39 | Ties in a pro-rata split | rounding of 28-digit quotients could decide | exactly equal remainders go to the lower ID | One contract goes to the other of two traders on an exact tie | `test_liquidation_helper.py` |
| 41 | Background traders' random numbers | one generator, drawn in an order that depended on outcomes | one `Draws` record per step | Same distributions, another stream | `test_exogenous.py` |
| 42 | Rounding background quotes to the tick | `Decimal` division | float64 division | Equal at a tick of 1; at another tick a price exactly on a grid line could round the other way | `test_exogenous.py` |
| 45 | The step's random numbers | one numpy stream | `step` splits its key into the arrival order and the draws; `step_core` takes both | As entry 1 | `test_exchg_helper.py` |

## Order book and matching

| # | Subject | RLlib version | JAX version | What you can notice | Pinned by |
| --- | --- | --- | --- | --- | --- |
| 8 | Quantity of 0 or less | raises `ValueError` | the call changes nothing (a modify still advances the clock) | No exception | `test_orderbook.py` |
| 9 | Book capacity | unbounded | a fixed number of slots a side; a limit remainder with no free slot is dropped and counted in `overflow` | None while `overflow` is 0 | `test_orderbook.py` |
| 10 | Book structure | sorted trees of linked lists, four files | one `orderbook.py`; a side is a row of slots and priority is computed from price and time stamp | None | `test_orderbook.py`, `test_golden_fixtures.py` |
| 12 | Trade history | the book kept a tape | each call returns its fills; the exchange layer keeps the tape (entry 44) | None | `test_exchg_helper.py` |
| 13 | Batch clearing | a Python queue | `queue_order`, `queue_modify` and `clear_batch` over arrays | None | `test_orderbook_batch.py` |
| 14 | Prices inside a batch | `Decimal` midpoints | half-ticks (`price2`, twice the tick count) | None | `test_orderbook_batch.py` |
| 15 | Affordability check inside a batch | one callback per order | one callback over arrays | None | `test_orderbook_batch.py` |
| 16 | Batch queue | unbounded | fixed capacity; an order that finds it full is dropped and counted | None while `batch_dropped` is 0 | `test_exchg_helper.py` |
| 17 | Tick-rule state | `None` before any batch | 0 before any batch | None | `test_orderbook_batch.py` |
| 44 | The tape | a bounded deque of every trade | the last print and up to 512 trades since the last frame | Equal while a step makes at most 512 trades; more are counted in `tape_dropped` | `test_exchg_helper.py` |
| 47 | Book size in the environment | unbounded | `jax_exchange.book_capacity` slots a side, refused below 4 per agent plus the background quotes | The most seen under random play was 27 slots with 16 agents; 8 trained agents filled 192. `max_resting_orders` bounds it. The run records `book_overflow`, warns, and stops under `strict_nav_check` | `test_exchg_helper.py`, `test_run_driver.py` |

## Accounts and trading

| # | Subject | RLlib version | JAX version | What you can notice | Pinned by |
| --- | --- | --- | --- | --- | --- |
| 19 | Accounts | an object per trader | one `Accounts` record of arrays | None | `test_account.py` |
| 20 | Fee-rate validation | at account creation | at config load | A bad schedule fails earlier | `test_money.py` |
| 22 | Order approval, self-match prevention | could raise on a quantity of 0 | return a value and never raise | As entry 8 | `test_trader.py` |
| 23 | Which order a limit replaces | the first in the tree's dictionary order | the first matching slot | None with one order per price, the default | `test_trader.py` |
| 24 | Placing an order in batch mode | one `place_order` that looked at the book's state | two functions, `place_order` and `place_order_batched` | None | `test_place_order.py`, `test_batch_flow.py` |
| 25 | Last trade price | read from the tape | an argument, in half-ticks | None | `test_place_order.py` |
| 26 | Several queued orders per trader | only the last result was kept | every queued order's trades are booked | Not reached: one action per trader | none |
| 27 | A batch that pairs a trader with itself | raises `ValueError` | booked as any other trade | Not reached | none |
| 28 | A fill against one's own order | `init_is_counter_cash_transfer` | `account.self_trade`, the same transfer | None | `test_place_order.py` |
| 68 | Initial margin (leverage) | fully funded only | `initial_margin` below 1.0 posts that share and lends the rest | Equal at 1.0, the default. Below it there is nothing to compare with; NAV is still conserved to the unit | `test_account.py`, `test_trader.py`, `test_liquidation_helper.py` |
| 69 | Position limit | none | `position_limit`: an order that could take the position past it is refused | Equal at 0, the default | `test_trader.py`, `test_exchg_helper.py` |
| 70 | Order limit | none | `max_resting_orders`: a new limit order past that many on a side is refused | Equal at 0, the default | `test_trader.py`, `test_exchg_helper.py` |

## The step, observation, reward and info

| # | Subject | RLlib version | JAX version | What you can notice | Pinned by |
| --- | --- | --- | --- | --- | --- |
| 29 | Prices in the action layer | float arithmetic, then snapping to the tick | integer arithmetic in ticks | None | `test_action_helper.py` |
| 30 | The `levels` book mode | prices hang from the book's own levels | the same | None | `test_levels_mode.py` |
| 31 | Arrival order | a numpy permutation | `exec_sequence`, a JAX permutation with passes last | As entry 1 | `test_action_helper.py` |
| 33 | Observation history | held on the environment | `ObsState`, passed in and returned | None | `test_state_helper.py` |
| 35 | A step with more trades than the display buffer | the oldest dropped one by one | the newest N kept at once | None | `test_state_helper.py` |
| 37 | Reward, done status, valuation | state on objects | pure functions; the caller carries the state | None | `test_reward_and_done.py` |
| 38 | Liquidation | event list and log lines | counters in `Liq`; no event list | The same facts are in the counters | `test_liquidation_helper.py` |
| 40 | Info | a nested dictionary per agent, NAV as a string | an `Info` record of arrays, NAV as a number | Same values | `test_info_helper.py` |
| 43 | `market_variety` | also redrew the clearing mode | redraws `matching_rule`, `maker_fee_bps`, `taker_fee_bps` | `clearing_mode` cannot vary between episodes, because it decides the shape of the compiled step | `test_market_variety.py` |
| 46 | Environment interface | `reset(seed)` and `step(dict)` on an object | pure `reset(key)`, `step(state, action, key)`, `step_auto` | See [03](03_matching_engine.md) and the module's docstring | `test_env.py` |

## Training and tools

| # | Subject | RLlib version | JAX version | What you can notice | Pinned by |
| --- | --- | --- | --- | --- | --- |
| 6 | Callbacks, connectors, env runners | supplied by RLlib | plain functions, pure transforms, `vmap` | None in the algorithm | `test_rollout.py`, `test_run_driver.py` |
| 7 | GPU platform | wherever CUDA PyTorch runs | CUDA JAX on Linux, or WSL2 on Windows | Windows alone runs on the CPU | none |
| 48 | Policy network | PyTorch modules with several encoders | plain functions over a parameter tree; the `mlp` encoder only | Same function for the same weights | `test_policy.py` |
| 49 | PPO update | PyTorch autograd and Adam | `jax.grad` and `optax` over the same formulas | Equal to float32 rounding per step with `grad_clip` null; the shipped 0.5 clips the gradient, which RLlib's defaults did not | `test_ppo.py` |
| 50 | Collecting experience | one environment per runner | `num_envs` environments in one batch, bootstrapped where a chunk ends | The same algorithm and sample counts; other samples share a minibatch | `test_rollout.py` |
| 51 | League | modules added to and removed from the algorithm | a `ChampionStore` of fixed slots; the opponent is drawn per environment and seat | Same probabilities | `test_league.py` |
| 52 | Checkpoints, episode record | pickled algorithm; a recorder fed by callbacks | `.npz` arrays with an index and a JSON sidecar | A checkpoint opens in any Python and refuses a mismatched shape by name | `test_checkpoint.py`, `test_episode_record.py` |
| 53 | Run driver, activity, NAV audit | Ray workers and callback hooks | one jitted iteration, then a scan over its trajectory | Not carried over: reward-term variance share, markouts, passive-fill share, per-episode NAV tables. The NAV check has no tolerance. A training rollout does not write an episode record; an evaluation does | `test_run_driver.py` |
| 54 | Charts | imported RLlib | read the episode record and `progress.jsonl` | The training chart has four panels: no reward-term or behaviour panels | `test_visualize.py` |
| 55 | Probe harness | several encoders | `mlp` only | `--pretrained` does not exist | `test_probe.py` |

## Removed

Entries 56 to 67 described a research layer (hidden value, signals, need traits, a three-head action, per-episode ranges, scripted seats, and the runners that trained on them). It was built and then removed; see [34](34_port_build_record.md#the-research-layer) and [17](17_changelog.md) §234 and §235.
