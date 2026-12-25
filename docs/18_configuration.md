# 18. Configuration

Every value in the project lives in `config/`. No module holds a literal copy of one.

The `config/` folder at the repository root holds four JSON files. Python code declares the *schema*
(what each setting is called, what type it has, what it does) and reads the *value* from these files,
through [`gym_continuousDoubleAuction_jax/config_loader.py`](../gym_continuousDoubleAuction_jax/config_loader.py).
No configured value is read with `.get(key, some_default)`, and no function takes one as a literal
keyword default (an argument left as `None` is read from the file): a default written in Python is
the second copy this arrangement exists to remove ([AGENTS.md](../AGENTS.md) rule 1).

JSON has no comment syntax, so each file (and each group inside it) carries a `_source` key naming
the module that reads it, plus a `_description` and often a `_note`. The loader strips any key
beginning with `_`, at every level.

The RLlib implementation gym-CDA replaced read the same files, plus groups of its own (Ray's
runners and learners, its encoders, algorithms and extensions, and a fifth file,
`runtime_profiles.json`). Those were removed with it (issue #553); the sections that described them
are stubs here, and their text is at the tag `rllib-final`.

---

## 1. The four files

| File | Holds | Read by |
|---|---|---|
| [`config/env_defaults.json`](../config/env_defaults.json) | The exchange's settings for an env built without a full config | the exchange (`exchg_helper.from_config`); the layout keys are read only here (§1.3) |
| [`config/train_config.json`](../config/train_config.json) | What a training run does, **including the env keys** | `RunConfig`: the `environment`, `ppo`, `optimizer`, `league_self_play` and `run` groups |
| [`config/tunable_constants.json`](../config/tunable_constants.json) | Structural constants: space layout, bounds, ID prefixes, paths, and the `jax_*` groups | the exchange, the policy, the trainer and the charts (§4) |
| [`config/cli_defaults.json`](../config/cli_defaults.json) | Flag defaults with no other config home | `CDA_rand` (`cda_env_rand`) and the probe (`cda_probe`) |

```mermaid
flowchart LR
    subgraph C["config/"]
        ED["env_defaults.json"]
        TC["train_config.json"]
        TK["tunable_constants.json"]
        CL["cli_defaults.json"]
    end
    L["config_loader"]
    C --> L
    L --> J["gym-CDA<br/>exchange, RunConfig,<br/>CDA_rand, probe, charts"]
```

A JAX run is one process, its batch of markets is `jax_train.num_envs`, and the device is whatever
JAX finds (`JAX_PLATFORMS=cpu` forces the CPU).

### 1.1 The loader

```python
from gym_continuousDoubleAuction_jax import config_loader

k_rows = config_loader.constant("observation_layout", "k_rows")  # tunable_constants.json
init_cash = config_loader.env_default("init_cash")  # env_defaults.json
ppo = config_loader.group("train_config.json", "ppo")
```

Three rules it enforces:

- **A missing key raises**, naming the file, the group, and the keys that *are* present. A key
  absent from the JSON is a configuration bug, not an invitation to fall back.
- **`_`-prefixed keys are documentation** and are stripped recursively.
- **Files are read once** and cached per directory. `reload()` clears the cache.

`$CDA_CONFIG_DIR` points the loader at a different config tree. Without it, gym-CDA's loader looks
beside the package (the repository root's `config/`, since the package sits at the root), then inside
it, so a checkout and an installed wheel both work: `setup.py` stages `config/*.json` into each
package of the wheel. A directory counts only if it holds `train_config.json`, so another
distribution's top-level `config/` in `site-packages` is not taken for ours. The money check
(`config_loader.check_money_config`) refuses a starting cash or fee rate the integer money scale
cannot hold, before anything is built.

### 1.2 Derived values are not stored

`snapshot_dim` is `book_rows × k_rows + extra_dim`; `train_batch_size` is `num_episodes_per_iter`
episodes of the expected length (`max_step`, or under a random horizon the mean of
`[max_step_min, max_step_max]`, issue #522); `limit_max_size` is `mkt_max_size × limit_size_multiple`.
None of these appear in any file. Writing a derived value down creates a second copy that can
disagree with the first.

### 1.3 Precedence

```mermaid
flowchart TD
    subgraph T["A JAX training run"]
        A["config/train_config.json<br/>every RunConfig default"] --> B["command-line flags<br/>(an unset flag is absent)"]
        B --> D["RunConfig"]
        D --> P["market preset<br/>jax_market_presets"]
        P --> O["env_overrides<br/>(Python API only)"]
        O --> F["env config -> the exchange"]
    end
    subgraph S["A bare env"]
        G["continuousDoubleAuctionEnv(config)"] --> H{"key in config?"}
        H -->|"yes"| I["use it"]
        H -->|"no"| J["config/env_defaults.json"]
        J --> K{"present there?"}
        K -->|"no"| L["raise, naming the file and its keys"]
    end
    M["config/tunable_constants.json"] --> N["read at the point of use"]
```

For a run the order is **`config/train_config.json`, then the flags**; there is no
`--config <other file>`. Every flag defaults to `None`, so a flag left unset keeps the
file's value. A market preset (`--market-preset`, the `jax_market_presets` group) is merged over the
`environment` group, and `RunConfig.env_overrides`, from Python, is merged last.

**The layout keys are not per-run.** `action_mask`, `book_mode`, `is_render`, `limit_size_multiple`,
`min_size`, `mkt_max_size`, `n_hist`, `position_scale` and `tape_display_length` fix the shape of the
observation and action, which the jitted step is compiled for. The exchange reads them from
`env_defaults.json` only; a `train_config.json` that sets one to a different value is refused, and
so is a market preset that names one (register entry 53).

---

## 2. Running it

```bash
python -m gym_continuousDoubleAuction_jax.train.cli --iters 4
python -m gym_continuousDoubleAuction_jax.train.cli --num-envs 16 --max-step 256 --iters 1
python -m gym_continuousDoubleAuction_jax.train.cli --market-preset realistic --run-id my-run
```

```python
from gym_continuousDoubleAuction_jax.train.train import RunConfig, train

train(RunConfig(num_iters=4, ppo_overrides={"lr": 1e-4}))
```

`train_config.json` is not something you opt into with a flag; it *is* the default. `RunConfig()`
with no arguments reads it, so editing the file changes what a run does. The flags are `--agents`,
`--trained-agents`, `--iters`, `--delta`, `--num-envs`, `--market-preset`, `--max-step`,
`--episodes-per-iter`, `--chkpt-freq`, `--chkpt-keep`, `--log-base-dir`, `--run-id`, `--restore`,
`--restore-path` and `--seed` (§5.2 says what each sets). From Python, `env_overrides`,
`ppo_overrides` and `league_overrides` replace keys of the `environment`, `ppo` and
`league_self_play` groups for one run.

### 2.1 The one name change across the env boundary

The `environment` group of `train_config.json` is what `RunConfig.env_config()` forwards to the
exchange, so the env keys and the run settings live in one file. Two things to know:

- **One key changes name.** The setting is `num_agents`; the env receives `num_of_agents`.
- **`num_trained_agents` sits in the `environment` group but is not forwarded**: it configures the
  seats, not the market.

A new env key goes in both `env_defaults.json` and `train_config.json` (rule 1), and the reference
package's `EnvSettings` must accept it too, since both implementations read the same files.

### 2.2 `env_defaults.json` and why it is separate

A training run supplies every env key from `train_config.json`, so it reaches a fallback only for
the layout keys of §1.3. A bare `continuousDoubleAuctionEnv({})` (a test fixture, a notebook, an env
config built by hand) falls back to `env_defaults.json`.

Those standalone values deliberately differ from the training ones: `num_of_agents=5`, `max_step=64`,
`init_cash=1000000`. A bare env is small and cheap; a training env is large. Both ship
`is_render=false` ([29](29_fixed_issues.md) S4-7).

---

## 3. Environment config

Each key means what it meant in the RLlib implementation gym-CDA replaced; where gym-CDA behaves
differently the difference is an entry in the
[divergence register](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md).

The `environment` group of `train_config.json`, forwarded as an env config dict to the exchange by
`RunConfig.env_config()`. The original keys, with the standalone
default and the training value of each (the keys added since have their own subsections below):

| Key | Standalone default | Training value | Meaning |
|---|---|---|---|
| `num_of_agents` | 5 | 8 | Number of traders |
| `init_cash` | 1,000,000 | 1,000,000 | Starting cash per trader — must be > 0, see `env_defaults.json` |
| `tick_size` | 1 | 1 | The price grid, §6 |
| `tape_display_length` | 10 | 10 | Tape rows kept for display |
| `max_step` | 64 | 4,096 | Steps in an episode (the horizon, a termination) |
| `is_render` | `False` | `False` | Log book, tape and accounts every step (DEBUG only) |
| `n_hist` | 4 | 4 | Observation history window |
| `initial_price_min` | 10 | 10 | Lower bound of the per-episode price anchor |
| `initial_price_max` | 100 | 100 | Upper bound of the per-episode price anchor |
| `min_size`, `mkt_max_size`, `limit_size_multiple` | 1 / 100 / 10 | same | Order sizing, read by `action_helper` |
| `order_penalty`, `trade_penalty`, `drawdown_penalty`, `passive_bonus`, `loss_multiplier` | 1e-05 / 2e-05 / 0.2 / 2e-05 / 1.0 | same | Reward coefficients, read by `reward_helper`. Each multiplies a quantity already expressed as a fraction of starting NAV, so 1e-05 is 0.1 basis point of initial capital. **`loss_multiplier` must stay 1.0** or the reward stops being zero-sum — see [07_reward_function.md](07_reward_function.md) §2.1 |

The standalone column is [`config/env_defaults.json`](../config/env_defaults.json) and the
training column is the `environment` group of
[`config/train_config.json`](../config/train_config.json). They differ deliberately: a bare env is
small, a training env is large. `RunConfig.env_config` supplies every key
above, so a training run reaches the fallbacks only for the layout keys (§1.3).

### 3.0 The book layout: `book_mode`

`"grid"` (default) or `"levels"` ([05](05_observation_space.md) §1.4, S3-15). An env-config key, so
a test can build either layout beside the other (`continuousDoubleAuctionEnv({"book_mode": "levels"})`).
For training it is a layout key (§1.3): set it in both `env_defaults.json` and `train_config.json`.
It travels in the checkpoint's layout stamp, so a restore under the other mode is refused.

### 3.0.1 The action mask: `action_mask`

`true` (default) or `false` ([06](06_action_space.md) §7). The env always emits the nine `can_*`
entries at the end of the private block; with the key on they say which action categories are
possible for the agent this step and the modules refuse the others, with it off they are all ones
and the policy is free to choose dead actions. Same layout either way, so a run with it off is the
unmasked baseline; for training it is a layout key (§1.3), set in both `env_defaults.json` and
`train_config.json`.

### 3.0.1a The recent-trade block: `trade_history`

An integer, `0` (default, off) to `observation_layout.trade_history_max_length` (64) in
`tunable_constants.json`. With N > 0 the observation shows the newest N prints between the book
stack and the private block, three floats each (`print_size`, `print_price`, `print_age`; bounds in
`observation_bounds.trade_history`); see [05](05_observation_space.md) §3.6. A layout change: the
length travels in the checkpoint's layout stamp and is a structural key a restore cannot change.
gym-CDA's network is the `mlp` encoder, which reads it as part of the flat vector.

### 3.0.2 The matching regime: `matching_rule`, `step_clearing`

| Key | Default | Meaning |
|---|---|---|
| `matching_rule` | `"fifo"` | How the quantity reaching one price level is split among the orders resting there: `"fifo"` (oldest first) or `"pro_rata"` (in proportion to size, largest-remainder rounded, residue in time order) |
| `step_clearing` | `"sequential"` | `"sequential"`: each order matches on arrival in the step's shuffled order. `"batch"`: the step's new orders clear together against the resting book at one uniform price |

Both are pluggable so the regimes can be compared under identical seeds
(set `step_clearing=batch` in the run's env config); both change the game the agents play rather than the
layout, so a checkpoint restores across them. [06](06_action_space.md) §8 has the mechanics and the
measurement: under sequential clearing the first agent in the shuffle fills 18% more often than the
last, under batch the curve is flat and every step prints one price, at about 15% less volume.

### 3.0.3 Liquidation: `liquidation`, `maintenance_margin`, `initial_margin`, `liquidation_horizon`

| Key | Default | Meaning |
|---|---|---|
| `liquidation` | `"market_adl"` | `"market_adl"`: a trader below maintenance margin is closed out at the end of the step - resting orders cancelled, an immediate-or-cancel order to the book limited to its bankruptcy price, ADL at the mark for the remainder. `"gradual_adl"`: the same spread over up to `liquidation_horizon` steps ([04](04_accounting.md) §8.5). `"off"`: no margin; a trader terminated at NAV <= 0 keeps its position to the end of the episode (the behaviour before 2026-09-19) |
| `liquidation_horizon` | `10` | `"gradual_adl"` only: the most steps a close-out may take. The account is frozen, each step closes `ceil(remaining / steps_left)` in the book inside the band, and ADL takes what is left on the last step; if NAV reaches 0 first the remainder is closed at once. 1 is `"market_adl"`. Must be >= 1 |
| `maintenance_margin` | `0.3` | Equity a position must keep, as a fraction of its value at the mark: liquidated when `nav <= m * |net_position| * mark`. In `(0, 1)`: 0 is refused, because it liquidates only at NAV <= 0, when no equity is left to bound the close ([15](15_findings_and_recommendations.md) R-3). At NAV <= 0 the close is tried at the touch before ADL |
| `initial_margin` | `1.0` | The share of a position's notional (and of a resting order's) its holder posts. 1.0 is the fully funded ledger; below it the JAX exchange lends the rest, and a position's value to its holder is its fully funded value less the borrowed `(1 - initial_margin) x cost basis` (issue #512). In `(0, 1]`, at most 7 decimals. The reference package refuses any value but 1.0 ([04](04_accounting.md) §8) |

[04](04_accounting.md) §8 has the mechanism and a worked example. At the default `initial_margin` of 1.0 positions are fully paid, so only
shorts can breach; at 0.3 an all-in short is closed out after a 54% rise instead of running on past
bankruptcy. The off switch is `"off"`, not `"none"`, which a JSON reader can take for null. Both keys
change the game rather than the layout, so a checkpoint restores across them - and a checkpoint
written before they existed restores with the env defaults, i.e. with liquidation on.

### 3.0.4 Exchange fees: `maker_fee_bps`, `taker_fee_bps`

| Key | Default | Meaning |
|---|---|---|
| `allow_multiple_orders_per_level` | `false` | `false`: a limit at a price the trader already rests at replaces that order. `true`: it rests beside it, each with its own escrow and place in the queue (layering, multi-clip quoting). Changes the game; a checkpoint trained under one setting is not comparable with the other |
| `taker_fee_bps` | `0` | Fee the aggressing order pays, in basis points of a fill's notional. In `[0, 1000]`. A `Decimal` is accepted, as an account stores its rates that way |
| `maker_fee_bps` | `0` | Fee the resting order pays; negative is a rebate. In `[-1000, 1000]`, and the pair must sum to >= 0 |

Taken out of the trader's cash at the fill and collected by the exchange: `sum(NAV) + env.fees_collected`
equals the starting cash ([04](04_accounting.md) §9). Both ship at 0, so a fresh run is unchanged;
turning them on changes the game, so compare with a run with `taker_fee_bps=2` in its env config. They do not
change the observation or action layout, so a checkpoint restores across them.

### 3.0.5 End-of-episode valuation: `terminal_valuation`, `terminal_haircut`, `step_valuation`, `liquidation_sharing`

| Key | Default | Meaning |
|---|---|---|
| `terminal_valuation` | `"liquidation"` in training (`train_config.json`), `"mark"` for a bare env (`env_defaults.json`) | How the episode's last step values a position that is still open. `"mark"`: at the mark, like every other step (the behaviour before S2-16). `"liquidation"`: at what the final book would pay for it, with no trade made: a long sells into the bids and a short buys from the asks, best price first, the trader's own orders skipped, the taker fee paid |
| `terminal_valuation` `"settlement"` | needs `exogenous.enabled` | The position is paid at the hidden fundamental of the `exogenous` key (§3.6), as a cash-settled future expires: no book is read, no fee charged, no haircut |
| `terminal_haircut` | `0.5` | `"liquidation"` only, in `[0, 1]`: the contracts the visible book cannot take are valued at the deepest price it reached (the account's mark if that side is empty) times `1 - h` for a long and `1 + h` for a short. 0 is the most generous, 1 values a long's remainder at nothing |
| `step_valuation` | `"mark"` | How the steps before the last value an open position for the reward. `"mark"`: at the mark, so the whole liquidation charge arrives on the last step. `"liquidation"`: every step's `nav_term` is the change in NAV with the position valued against the book (same rule and `terminal_haircut`), and the last step still ends at `terminal_valuation`'s value. The changes sum to the same episode total; a position the book cannot absorb is charged while it is held |
| `liquidation_sharing` | `"pro_rata"` | How holders on one side share the book when it values them (either `"liquidation"` above). `"pro_rata"`: the longs close into the bids together and the shorts into the asks together; each resting order is split between the holders still closing, in proportion to what each has left, its owner left out. `"independent"`: each holder alone against the whole book, so holders on one side are all credited the same orders (the behaviour before #392 was fixed). Only agents share the book; background traders are not closed |

Only the last step's `nav_term` changes ([07](07_reward_function.md) §2.2); no account moves, so
NAV conservation and every metric built on the ledger are unchanged. Why it exists: under `"mark"`
a 4-agent league learned to end episodes holding thousands of contracts in a book that bid for a
few, at a mid its own buying had moved
([S2-16](29_fixed_issues.md#s2-16--an-open-position-is-paid-at-the-mark-however-little-the-book-would-pay-for-it-verified-fixed)).
It changes the game, not the layout, so a checkpoint restores across it; compare with
a run with `terminal_valuation=mark` in its env config. Training defaults to `"liquidation"`; a bare env
(`CDA_rand`, a test that builds one) keeps `"mark"`, so its NAV and reward read as before. The haircut is a convention for a fire sale
with no visible buyer, not a measured impact.

### 3.1 Order sizing

| Key | Value | Meaning |
|---|---|---|
| `min_size` | 1 | Smallest order size. Also the offset added to every size, since 0 is not a valid order |
| `mkt_max_size` | 100 | The configured ceiling for a market order, reached only at `size` 2.0. At the default `size_high` of 1.0 the largest order is about half of it (51); `env.mkt_order_max` and `env.limit_order_max` give the reachable maxima ([#435](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/435)) |
| `limit_size_multiple` | 10 | Limit orders may be this many times larger than market orders |

`limit_max_size` and the two `*_size_mul` values are **derived**, not configured.
`limit_size_multiple` was previously the single-letter attribute `Action_Helper.N`.

The three are validated at construction: `min_size >= 1`, `mkt_max_size >= min_size` and
`limit_size_multiple >= 1`. A smaller `mkt_max_size` makes `mkt_size_mul` negative, so market
orders come out below `min_size` or with a negative size, and the env refuses it by name rather
than letting that happen mid-episode (docs/29 #354).

### 3.2 Reward coefficients

Every coefficient multiplies a quantity already expressed as a **fraction of the trader's
starting NAV** — `set_reward` divides by `acc.init_nav` — so they are all in units of "reward per
unit of initial capital", and `1e-05` is 0.1 basis point of it.

| Key | Value | Meaning |
|---|---|---|
| `order_penalty` | 1e-05 | Per order placed this step (0.1 bps of initial capital) |
| `trade_penalty` | 2e-05 | Per trade filled this step (0.2 bps) |
| `drawdown_penalty` | 0.2 | Per unit of *change* in NAV below the running peak |
| `passive_bonus` | 2e-05 | Per passive (liquidity-providing) fill this step (0.2 bps) |
| `loss_multiplier` | 1.0 | Extra weight on negative NAV changes |
| `dead_action_penalty` | 0.0 | Per `modify`/`cancel` that named no resting order. Zero on purpose: a positive value is negative-sum (S1-3); the miss is already observable as `unmatched_last_step` |

Two of these are less free than they look:

- **`loss_multiplier` must be 1.0** to keep the game zero-sum. Total NAV is conserved exactly, so
  `Σ nav_change = 0` across agents; any value above 1 makes `Σ reward < 0`, which makes passing
  dominant for every agent and collapses the market — S1-3, when it shipped at 1.5 ([S1-3](29_fixed_issues.md#s1-3--doing-nothing-is-a-dominant-strategy-verified-fixed)).
- **`drawdown_penalty` multiplies a signed change, not a level.** The level was charged on all
  4,096 steps of an episode, so one early loss taxed every later step even from an idle agent
  ([S2-1](29_fixed_issues.md#s2-1--drawdown-is-penalised-as-a-level-not-an-increment-verified-fixed)). Clipping the change at zero would not have been the fix — see
  [07 §4.1](07_reward_function.md).

The micro-penalties were calibrated against measurement, not chosen: over 8,000 random-agent steps
a step that moves NAV at all moves it by a median 1.9e-03 of starting capital, so they sit at
0.5–1% of that. `passive_bonus` equals `trade_penalty`, making a passive fill net-free while an
aggressive one costs 0.2 bps.

These were literals inside `RewardModel.set_reward` until they were promoted to config — the
parameters most worth sweeping were the least reachable in the project. The formula they feed is
documented in [07_reward_function.md](07_reward_function.md) §2.

### 3.3 How the keys reach their consumers

The exchange reads every key once, in `exchg_helper.from_config` (an env config dict laid over
`env_defaults.json`), refuses an unknown key by name, and builds one `ExchgConfig` of static
settings, the step's compiled-in shape:

```
continuousDoubleAuctionEnv(config)
  └── exchg_helper.from_config(config)   every key, else env_defaults.json; unknown keys refused
        ├── action_helper.from_config     book_mode, min_size, mkt_max_size, limit_size_multiple, action_mask
        ├── state_helper.from_config      book_mode, n_hist, trade_history, position_scale, the price range
        ├── reward_helper.from_config     the six reward coefficients
        ├── liquidation_helper.from_config  liquidation, maintenance_margin, liquidation_horizon, mark_price_source
        └── exogenous.from_config         the background market (§3.6)
```

The rest (agents, cash, fees, margin, matching and clearing, valuation, the horizon) are fields of
`ExchgConfig` itself. Everything is read before the step compiles, so a value cannot change during a
run.

### 3.4 Episode horizon: fixed or random

| Key | Default | Meaning |
|---|---|---|
| `episode_length_mode` | `"fixed"` | `"fixed"`: every episode ends at `max_step`. `"random"`: each reset draws the horizon uniformly from `[max_step_min, max_step_max]` (inclusive) with the env's seeded generator, so `reset(seed=...)` reproduces it |
| `max_step_min`, `max_step_max` | `max_step / 2`, `max_step` | The range of the draw. Ignored in `"fixed"` mode |

The drawn horizon is reported once, as `episode_horizon` in the reset `infos`, and never shown
to the policy: `time_left` ([05](05_observation_space.md) §1) counts against `time_left_horizon`,
the **latest possible end** (`max_step_max` in random mode, `max_step` in fixed), so on the last step
it reads `1 − h / max_step_max` rather than 0. Showing the draw would hand the horizon back.
Termination on bankruptcy is unchanged in both modes, and `RunConfig.train_batch_size` is sized
by the mean of the range (`expected_episode_length`), so `num_episodes_per_iter` is the number of
episodes an iteration holds *on average*.

**Why one would want it.** A known horizon makes the end of the episode a free option: an agent
learns that the last steps are where inventory can be dumped or spread crossed without a
tomorrow, and `time_left` tells it exactly when. A horizon drawn from a range removes the exact
end while keeping a bound the value function can still see. The cost is a noisier value estimate
near the end - the agent does not know whether a step is its last - and `time_left` no longer
reaching 0 in most episodes. Which of these matters is an empirical question; both modes run under
a run with `episode_length_mode: "random"`, `max_step_min` and `max_step_max` in its env config.

### 3.5 Market variety: `market_variety`

| Key | Default | Meaning |
|---|---|---|
| `market_variety` | `{}` | `{}`: every episode runs under the configured market. Otherwise a dict mapping any of `matching_rule`, `step_clearing`, `maker_fee_bps` and `taker_fee_bps` to a non-empty list of values; each reset draws one value per listed key |

The draw uses the env's seeded generator, like the horizon above, so `reset(seed=...)` repeats an
episode's market, and keys are drawn in a fixed order whatever order the config lists them in. A
key not listed keeps its configured value. The matching rule takes effect on the book `reset`
builds, the clearing mode on every step, and the fees on every account. The drawn values are
reported as `market` in each agent's reset `infos`; the policy is not shown them. With `{}` nothing
is drawn, so the generator's stream, and every existing run, is unchanged.

gym-CDA (issue #538) draws `matching_rule`, `maker_fee_bps` and `taker_fee_bps` the same way, uniformly per reset, and refuses
`step_clearing`: its clearing mode is fixed when the step is compiled (issue #537). Its draws come from the reset key, so they are not
the reference package's draws (register entry 43 in `gym_continuousDoubleAuction_jax/docs/parity_divergences.md`).

Only these four keys can vary: none changes the observation or action space, and none needs the
env rebuilt. Construction refuses an unknown key, an empty list, a matching rule or clearing mode
the env does not have, and any maker and taker pair the lists can produce that the fee rules of
§3.0.4 reject. For example:

```json
"market_variety": {"matching_rule": ["fifo", "pro_rata"], "step_clearing": ["sequential", "batch"]}
```

**Why one would want it.** A league trains against changing opponents but on one fixed market,
so a policy can fit that market's rules. Drawing the rules per episode trains it across a spread
of markets, the environment-diversity lesson of DiscoRL's discovery runs (Oh et al., 2025). Judge
such a run on held-out markets rather than training return, since fees change returns. It changes
the game rather than the layout, so a checkpoint restores across it.

### 3.6 The exogenous market: `exogenous`

| Key | Default | Meaning |
|---|---|---|
| `exogenous` | `{"enabled": false, ...}` | `false`: the closed league market, nothing built and nothing drawn. `true`: a hidden fundamental (`fundamental`), noise traders, informed traders and market makers, each with its own `count` and `cash`, and with `replay.path` a replayed order book. A partial dict is laid over the default one |

Every sub-key, its default and what it does are in [31](31_exogenous_market.md) §1 to §4. The
background traders are accounts after the agents, so NAV conservation covers them; the
observation and action spaces do not change. Pair it with `terminal_valuation: "settlement"`
(§3.0.5) to pay open positions at the fundamental. It changes the game, so compare with
a run with `"exogenous": {"enabled": true}` in its env config.

## 4. Structural constants

`config/tunable_constants.json`. Both implementations read the shared groups; the `jax_*` groups of
§4.3 are read only by gym-CDA. These shape the observation and action spaces, the module-ID
naming contract, and the plot and path defaults.

### 4.1 Observation layout

| Key | Value | Meaning |
|---|---|---|
| `k_rows` | 10 | Book depth — price levels per side |
| `book_rows` | 6 | Rows in the book block: bid_price, bid_size, ask_price, ask_size, bid_occupied, ask_occupied (the last two 0/1, S3-14) |
| `extra_dim` | 6 | Market-level scalars appended: log_mid, log1p_spread_ticks, mid_return, signed_volume, log1p_trade_count, trade_direction |
| `private_dim` | 41 | The per-agent block: 9 base fields + 2 × k_rows own-book sizes + 2 counts + 1 flag + 9 action-mask entries ([05](05_observation_space.md) §1, [06](06_action_space.md) §7) |

`k_rows` is **one** definition with four consumers: the observation space, the action space's
`price` component, the reshape in `_set_price`, and the reshape in `print_table`. These were once
four independent literals that all happened to be 10, so changing depth raised `ValueError` or
silently made high levels unreachable.

Depth is now genuinely changeable: `State_Helper.__init__` reads the layout onto the instance as
`k_rows` / `book_rows` / `extra_dim` / `book_dim` / `snapshot_dim`, and the observation space is
built from `self.snapshot_dim`. Set `k_rows` to 6 and the observation, the action space and the
price logic all follow.

`book_rows` is checked against `BOOK_ROW_ORDER`, the tuple naming what `set_agg_LOB` actually
concatenates. A value the code cannot honour raises at env construction rather than being ignored.

The module-level `K_ROWS` / `BOOK_DIM` / `SNAPSHOT_DIM` names still exist in `state_helper`, read
from the same config at import. They are for consumers with no env instance to ask — the
visualizers, which read a pickled observation, and the tests. `BOOK_DIM` is the raw six-row frame
in either mode; `SNAPSHOT_DIM` is the emitted width at the process default `book_mode` (§3.0):
2 × (2 × k_rows + 1) + extra_dim = 48 in `grid`, book_rows × k_rows + extra_dim = 66 in `levels`.

#### 4.1.1 Observation bounds

`observation_bounds` is the finite `[low, high]` of every observation feature, in three
sub-groups keyed by the field names the layout uses — `book` (`BOOK_ROW_ORDER`, the two occupancy
rows on `[0, 1]`), `extra`
(`EXTRA_FIELDS`) and `private` (`BASE_PRIVATE_FIELDS`, plus `own_size` for the 2 × k_rows own-book
sizes, `own_count` for the two counts, and `unmatched_last_step`). `State_Helper.observation_bounds`
tiles them into the `low` / `high` arrays of the whole `n_hist * snapshot_dim + private_dim`
vector, the env declares its `Box` with those, and `set_next_state` clips to them and counts what
it clipped ([05](05_observation_space.md) §1.2). A field with no entry fails env construction by
name; a pair with `low >= high` fails too.

The values are the identity where the range is one and measured with 4× headroom where it is not;
the `_note_derivation` key in the file carries the numbers, and [16](16_verification_log.md) §16.22
the measurement. Tightening a bound is a representation decision — it is a `tanh`-friendly clip
that also throws information away — and the `obs_clip_fraction` metric is how to see what a
tighter bound costs before believing a result trained under it.

### 4.2 Action space

| Key | Value | Meaning |
|---|---|---|
| `category_n` | 9 | Side/type codes: none, then bid and ask × {market, limit, modify, cancel} |
| `price_offset_n` | 3 | Passive / join / aggressive, in ticks |
| `max_own_orders` | 4 | Cardinality minus one of the `order_slot` head that aims a modify or cancel at one of the agent's own orders; also the normaliser of the two own-order counts in the observation. The measured p90 of resting orders under random play ([06](06_action_space.md) §1.5) |
| `size_low` / `size_high` | 0.0 / 1.0 | Bounds of the `size` Box, the order size as a fraction of the size ceiling. `size_low` must be `>= 0` and below `size_high`, and `size_high` may not exceed 2.0 (the fraction at which an order reaches `mkt_max_size` / `limit_max_size`: 1.0 is half the maximum); `Action_Helper` refuses anything else |

The price code's cardinality is not here — it is `observation_layout.k_rows`.

Both counts are **checked against the code that decodes them**, which is the change that made them
real config rather than documentation:

- `category_n` must equal the size of `_CATEGORY_MAP`, the side/type table in `action_helper`. The
  old `if`/`elif` chain hardwired 9, so changing the number did nothing.
- `max_own_orders` must be ≥ 1; the head has `max_own_orders + 1` codes because 0 means "all" (cancel) or "oldest" (modify).
- `price_offset_n` must be odd, so the neutral "join" code is the middle one. The offset is now
  `price_offset - price_offset_n // 2` rather than a hardcoded `- 1`, so widening it to 5 extends
  the range symmetrically to ±2 ticks and works.

### 4.3 The rest

**Price anchor fallback** (`price_anchor_fallbacks`: `state_helper_midpoint`, 100.0). The midpoint
the observation uses when the book has no two-sided market, no last trade and no quote on either side
(`state_helper.mid_price`). The reset's opening price makes it unreachable in practice, but it is
read from one place.

**Module ID prefixes** (`module_id_prefixes`: `policy_prefix`, `champion_prefix`). `policy_` /
`champion_` are a naming contract the league and `policy_handler` parse, not a knob: changing them
invalidates existing checkpoints, whose sidecars name modules with the old prefix.

**Visualize defaults** (`visualize_paths`). The paths the `visualize/` scripts read:
`episode_parquet_dir` (default `runs/episode_data`) with `episode_parquet_fallback` (`../runs/episode_data`,
tried when the first does not exist, as when run from the package directory), `training_log_dir`
(`runs/results`) with `training_log_fallback` (`../runs/results`), and `default_agent_id` (`agent_0`), the agent a chart plots
when `--agent-id` is not given. Chart PNGs go to `chart_dir` (`runs/visualize/chart/` at the repository root) and the episode inspectors' dumps to `dump_dir` (`runs/visualize/json/`), each resolved against the package directory unless absolute.

**JAX money scale** (`jax_money`: `decimals`, default `8`). Read only by `gym_continuousDoubleAuction_jax`
(`envs/account/money.py`), which stores money as `int64` counts of 10^-`decimals` of a tick-contract so that
equality with this package's `Decimal` ledger is exact. `8` holds a fee rate in basis points to 4 decimals
and leaves about 10^5 times of headroom over the default starting cash; the package refuses, at load, a fee
rate with more decimals and a starting cash that could overflow. The decision is in
`packages/cda_selfplay/docs/parity_plan.md`.

**JAX book size** (`jax_exchange`: `book_capacity`, default `64`). Read only by `gym_continuousDoubleAuction_jax`
(`envs/exchg/exchg_helper.py`): how many resting orders each side of its fixed-array book holds. The cost of a
step grows with it, and under random play the most orders resting on one side were 13 with 4 agents, 19 with 8
and 27 with 16. An order that finds its side full is dropped and counted in the book's `overflow`; the package
refuses a capacity below 4 per agent plus the background traders' quotes. See
`gym_continuousDoubleAuction_jax/docs/phase4.md`.

**JAX PPO settings** (`jax_ppo`: `clip_param`, `vf_clip_param`, `vf_loss_coeff`, `use_kl_loss`, `kl_coeff`,
`kl_target`, `adv_std_floor`, `minibatch_size`, `adam_eps`, `grad_clip`). Read only by `gym_continuousDoubleAuction_jax/train/ppo.py`.
They are the PPO settings this package's RLlib run leaves at RLlib's `PPOConfig` defaults (a ratio clip of
`0.3`, the squared value error clipped at `10.0`, a value-loss coefficient of `1.0`, an adaptive KL penalty
starting at `0.2` toward a target of `0.01`, advantages standardised with a floor of `0.0001` on their standard
deviation, a minibatch of `128` samples when `ppo.minibatch_size` is null, Adam's epsilon `1e-08`, no gradient clipping), written down because the JAX trainer does not use
RLlib. The learning rate, `gamma`, `lambda_`, the entropy schedule, the epochs and the Adam betas and weight
decay are the `ppo` and `optimizer` groups of `train_config.json`. See
`gym_continuousDoubleAuction_jax/docs/phase5.md`.

**JAX policy** (`jax_policy`: `size_distribution` `beta` or `gaussian`, default `beta`; `size_mapping` `log` or `linear`, default
`log`; `size_eps`, default `1e-6`). Read only by `gym_continuousDoubleAuction_jax/train/model/` and `train/rollout.py`: the JAX
policy's size head. The default is a Beta on (0, 1) whose draw the policy maps to an order of `round(min_size x (M / min_size)^u)`
contracts (`M` the largest of the order's type) before the env, whose decoding is unchanged; `gaussian` is RLlib's head (issue #518).

**JAX league** (`jax_league`: `gate_episodes` 4, `gate_margin` 0.0, `payoff_every` 4, `payoff_episodes` 2, `elo_k` 32,
`elo_start` 1500). Read only by `gym_continuousDoubleAuction_jax/train/callbk/league_eval.py` and the JAX run driver: the
head-to-head gate a candidate must pass before it is promoted, and how often the champions' payoff matrix and Elo ratings are
recorded (issue #509; the reference package's league has neither).

**JAX trainer** (`jax_train`: `num_envs`, default `64`; `stagger_start`, default `true`). Read only by
`gym_continuousDoubleAuction_jax/train/trainer.py`: how many environments it steps side by side, and whether the run driver
staggers their step clocks at the start so their episodes do not all end on the same iteration (issue #503; only the clocks
move, and the partial first episodes are left out of the league's statistics). An iteration still collects `train_batch_size` environment steps, so
each environment runs `ceil(train_batch_size / num_envs)` of them. See `gym_continuousDoubleAuction_jax/docs/phase5.md`.

**JAX market presets** (`jax_market_presets`: `default`, default `closed`; one group per preset). Read only by
`gym_continuousDoubleAuction_jax/train/train.py` (`RunConfig.market_preset`, `--market-preset`). A preset is a set of
`environment` keys merged, key by key, over `train_config.json` before a run's own `env_overrides`; one that names a
layout key is refused, so every preset has the same observation and action layout. `closed` (empty) is today's market.
`realistic` opens at 1,000-2,000 at tick 1 (one tick is 0.05-0.1% of the price), turns the background market on with
settlement at the fundamental ([31](31_exogenous_market.md)), and multiplies every cash by 20 so an order is the same
share of an account (issue #515). The reference package does not read the group.

**JAX research layer** (`jax_research`: `value_step_sd`, `jump_prob`, `jump_sd`, `regime_switch_prob`,
`regime_high_mult`). Read only by `gym_continuousDoubleAuction_jax/envs/research/value.py`, the hidden value of
the research layer (Phase 7, off by default, so the market is unchanged whatever is set): a random walk in
ticks whose step has sd `value_step_sd` and, with probability `jump_prob`, a jump of sd `jump_sd`, both multiplied by
`regime_high_mult` while a volatile regime is on; the regime flips with probability `regime_switch_prob` a step
(0, the default, keeps it calm). Signals (7b) add `signal_p_none`, `signal_p_high`, `signal_sd_low` and
`signal_sd_high`: each agent's signal quality for the episode is none (probability `signal_p_none`), high
(`signal_p_high`) or low (the rest), and it sees the hidden value plus normal noise of sd `signal_sd_high` or
`signal_sd_low` (nothing, for none); `signal_sd_low` also scales the signal in the observation. The defaults are those
of `cda_selfplay`'s `core_market.json`. Need traits (7c) add `risk_max`, `target_prob`, `target_max`, `target_penalty`, `deadline_min_frac`, `position_cap` and
`target_bins`: each agent draws a risk aversion uniform in `[0, risk_max]` (its reward loses `risk x position^2` a step) and, with
probability `target_prob`, a target position (a nonzero one of `target_bins` positions evenly spaced over
`[-position_cap, position_cap]`, within `target_max`) and a deadline step (uniform from `deadline_min_frac` of the episode on) at which
its reward loses `target_penalty x |target - position|`. The research runners (7h, `train/research_ppo.py`, `train/k1.py`) read the group `jax_research_ppo`: the research market's PPO settings `hidden`, `activation`, `lr`, `max_grad_norm`, `gamma`, `gae_lambda`, `clip`, `vf_clip`, `vf_coef`, `ent_coef`, `epochs`, `minibatches`, `n_envs` and `rollout_len` (laid over the trainer's `PPOConfig`, with no KL penalty and a constant entropy bonus) and `market`, the market the runners build (`num_of_agents`, `init_cash`, `max_step`, `max_step_min`, `max_step_max`, `initial_price_min`, `initial_price_max`, `maker_fee_bps` and `taker_fee_bps`). The Stage 2 runner (7h-ii, `train/stage2.py`) reads the group `jax_stage2`, the frozen plan and the curriculum: `seeds`, `seeds_required`, the curriculum `phases` (each a `name`, the env-config keys it changes in `market`, such as `maker_fee_bps` and `taker_fee_bps`, and the overlay settings it changes in `research`, such as the `signals` settings `signal_p_none` and `signal_p_high`), the schedule `eval_every`, `eval_episodes`, `advance_after`, `completion_target`, `max_early_phase_iterations` and `final_phase_iterations`, `final_eval_episodes`, and the `criteria` thresholds `target_completion`, `trade_floor` and `census_presence`. The research instruments (7g-i, `train/instruments.py`) read their thresholds from the group `jax_instruments`: `bands` (the five gated stylized facts, `kurtosis`, `vol_clustering`, `abs_acf10`, `bounce` and `flow_moves_price`, each an open `[low, high]` interval, null for no bound), `abs_acf_block`, `rule_pnl_share`, `census_share`, `census_diversity_max`, `probe_lam`, `probe_shuffles`, `probe_min_score`, `probe_sds`, `probe_seed`, `lean_horizon`, `dormant_tau`, `fixed_probe_lam`, `collapse_std_min`, and for the instruments over a finished episode (7g-ii) `accounting_abs_tol`, `accounting_rel_tol`, `census_two_sided_min`, `census_half_life_max`, `census_alignment_min`, `census_completion_min`, `trade_floor_per` and `trade_floor_min`; each is also a keyword argument of its function. Random seats (7f-iii) add `random_seats`, `random_seats_min`, `random_order_prob_max`, `random_max_size` and `random_max_offset`, read through the env config's `research.seats`
(which also takes `learning_min`, the fewest agents that take part; none, the default, means all): `random_seats` scripted accounts sit after the agents; each episode between
`random_seats_min` and `random_seats` of them take part, and between `learning_min` and all of the agents, and a seat that sits out sends no orders and gets no reward. A random
seat acts on a step with a probability drawn per episode in `[0, random_order_prob_max]`: it cancels its resting orders and sends one random limit or market order, 1 to `random_max_offset`
ticks from the reference price and 1 to `random_max_size` contracts, within its position cap. The last three can have per-episode ranges. Fee rates and matching (7f-ii) add `fee_tier_spread` and `pro_rata_prob`: with `research.ranges` on `maker_fee_bps`, `taker_fee_bps`, `fee_tier_spread` or
`pro_rata_prob`, an episode's maker and taker fee rate (the env config's unless ranged) are drawn afresh and each agent's own rate is that times its tier, a
multiple drawn in `[1 - fee_tier_spread, 1 + fee_tier_spread]` (spread 0 gives everyone the same fee); an episode matches pro-rata with probability `pro_rata_prob`,
first-in first-out otherwise. Per-episode ranges (7f-i) add `capital_mult` (an agent's starting capital as a multiple, whose position cap is `round(position_cap x multiple)`, at
least 1) and the env config's `research.ranges`, a dict of settings drawn afresh each episode, uniformly in `[low, high]`, instead of taking the value in this group.
The three-head action (7e) adds `quote_offsets`, `quote_size` and `max_market_order` (and shares `position_cap` and
`target_bins`): each step an agent cancels its quotes, sends a market order toward a target position (at most `max_market_order`
contracts), then quotes a bid and an ask, each `quote_size` contracts (fewer if the cap would be passed) at the `quote_offsets` entry
its head names (0 is no quote). Settlement (7d) adds `reward_scale`: with the reward overlay on, a step's profit is `reward_scale` times the
change in the agent's NAV with its position paid at the hidden value. The overlays are switched on by an env config's `research` key, not by these
values. See `gym_continuousDoubleAuction_jax/docs/phase7.md`.

---

## 5. Training config

gym-CDA's run is a `RunConfig`
([`train/train.py`](../gym_continuousDoubleAuction_jax/train/train.py)): every field is `None` until
`__post_init__` reads it from `config/train_config.json`, so the dataclass holds no values and a key
missing from the file raises. It reads five groups:

| Group | What gym-CDA takes from it |
|---|---|
| `environment` | the env config (§3), `num_agents`, `num_trained_agents`, `max_step` |
| `ppo` | `gamma`, `lambda_`, `lr`, `num_epochs`, `minibatch_size` (`null` takes `jax_ppo.minibatch_size`), the entropy schedule (`entropy_coeff`, `entropy_coeff_final`, `entropy_decay_iters`, §5.0), `num_episodes_per_iter`, and the network: `fcnet_hiddens`, `fcnet_activation`, `vf_share_layers` |
| `optimizer` | `adam_betas` and `adam_weight_decay` (§5.6.2); `null` keeps Adam's usual values |
| `league_self_play` | the champion check and the opponent pool ([08](08_self_play_league.md)), `strict_nav_check`, and the episode record's `episode_max_live_episodes` |
| `run` | iterations, checkpoints, the run directory, restore and seed (§5.2) |

The rest of PPO is in `jax_ppo` (§4.3): the clip, value and KL settings, the advantage floor, Adam's
epsilon and the gradient clip, equal to the defaults of RLlib's `PPOConfig`, which the reference
package leaves unset. The size of the batch of markets is `jax_train.num_envs`; each market runs
`ceil(train_batch_size / num_envs)` steps an iteration. `vf_share_layers` is `False` deliberately:
the trainable modules train against non-stationary league opponents, where sharing a trunk between
policy and value tends to destabilise the value estimate.

`strict_nav_check` decides what a broken money ledger does: with it true (the default) a run whose
`nav_residual` is not 0 at an episode's end stops with `NavConservationError` after the iteration
and before its checkpoint; false logs a warning and goes on. There is no tolerance: the arithmetic is
integer. The capacity guard (a full book
side, batch queue or tape) stops the run under the same key ([11](11_logging_and_observability.md)).

The episode record's other keys: `episode_data_dir` is its root (`runs/episode_data`),
`episode_sample_every` records one episode in N, `episode_max_bytes` caps what a recorder keeps
(oldest files deleted first, never the newest; `0` keeps everything), and `episode_rows_per_file`
is how many rows a file holds before it is written, never splitting an episode. A training
rollout does not write the record; `train.evaluate.roll_episode` with an `EpisodeRecorder` does
([11](11_logging_and_observability.md)).

### 5.0 The entropy bonus and the champion guard

Four keys, added for [S3-11](29_fixed_issues.md#s3-11--no-entropy-bonus-and-champion-promotion-cannot-detect-passivity-verified-fixed), all with a shipped value that
differs from what RLlib or the earlier config gave:

| Key | Group | Shipped | Meaning |
|---|---|---|---|
| `gamma` | `ppo` | 0.999 | PPO discount. RLlib's own default is 0.99, an effective horizon of about 100 steps against a 4,096-step episode; 0.999 gives about 1,000. In `(0, 1]` |
| `lambda_` | `ppo` | 0.95 | GAE parameter. RLlib's own default is 1.0, which makes the advantage pure Monte-Carlo. In `[0, 1]`. Both are in the restore fingerprint: a resume of a 0.99 / 1.0 checkpoint keeps them and says so. Set 0.99 and 1.0 for the old behaviour |
| `entropy_coeff` | `ppo` | 0.01 | PPO entropy bonus at the start of the run. RLlib's own default is 0.0 |
| `entropy_coeff_final` | `ppo` | 0.001 | The value it has fallen to after `entropy_decay_iters` iterations, held there afterwards |
| `entropy_decay_iters` | `ppo` | 16 | Iterations over which it falls, linearly in env steps (one iteration is `train_batch_size` steps, whatever `num_learners` is). At least 1 |
| `std_dev_multiplier` | `league_self_play` | 1.5 | A champion must beat `league_mean + multiplier × league_std`. Was 0.1 |
| `promotion_reference` | `league_self_play` | `pooled` | Which modules the promotion threshold is computed over: `pooled` (all, the frozen random baselines included) or `excluding_baselines` (trainable modules and champions). While the latter set is too small for `std_dev_multiplier` to be clearable (two learners and no champion) the threshold falls back to the pooled one, and `result["league"]["reference"]` says which was used |
| `min_champion_trades` | `league_self_play` | 1.0 | Mean trades per episode, over the iteration, the candidate needs to be promoted. 0 turns the guard off |

The entropy coefficient falls linearly in environment steps from `entropy_coeff` to
`entropy_coeff_final` over `train_batch_size × entropy_decay_iters` steps, then holds
(`ppo.entropy_coeff_at`); equal values give a constant. Both 0 turns the bonus off. 0.01 to 0.001 is
the usual PPO range, not a tuned value.

`std_dev_multiplier` has a ceiling that depends on the league: with n modules no module can be more
than `sqrt(n − 1)` standard deviations above the mean, which is 2.65 at the default 8. A multiplier
at or above it can never promote anyone.
The champion guard and its reasoning are in [08](08_self_play_league.md) §10.

### 5.1 `sample_timeout_s`, and the run that trains on nothing

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.2 The `run` group

These keys still mean something on a restored run. gym-CDA's flags:

| Key | gym-CDA flag | What it does |
|---|---|---|
| `num_iters` | `--iters` | The iteration to train **through**, not a number of iterations to run |
| `num_iters_is_delta` | `--delta` | Read `num_iters` as "this many more from wherever the restore landed" |
| `chkpt_freq` | `--chkpt-freq` | Save every N iterations (0 saves only at the end) |
| `chkpt_keep` | `--chkpt-keep` | How many saves to retain, newest by modification time |
| `is_restore` | `--restore` | Resume from a checkpoint rather than starting from scratch |
| `restore_path` | `--restore-path` | Which checkpoint; `null` takes the newest readable one, falling back to an older one when it cannot be read |
| `log_base_dir` | `--log-base-dir` | Root for runs (default `runs/results`) |
| `run_id` | `--run-id` | This run's directory under `log_base_dir`; `null` generates one (`YYYYMMDD-HHMMSS-` and six hex digits) |
| `seed` | `--seed` | The run's PRNG key; `null` is 0 |

A JAX run keeps everything in `<log_base_dir>/<run_id>/`: `progress.jsonl` and
`checkpoints/iter_<n>/`. Its checkpoints are inside the run directory, so a restore names the run
with `--run-id` (and `--restore`). A JAX checkpoint is arrays (`state.npz`) and JSON, nothing
pickled, so loading one runs no code. A run logs through Python's `logging` at the level its caller
sets (`train.cli` uses INFO).

### 5.3 What a restore ignores

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.4 The `encoder` group

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.5 Comparing architectures

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.6 The `optimizer` group

> gym-CDA reads `adam_betas` and `adam_weight_decay` from this group into its optax Adam (§5.6.2).

A group that changes how the network is *updated* rather than what shape it is. It ships inert:
leave it alone and a run builds Adam with its usual settings.

### 5.6.1 Why tuned Adam is separate from CBP

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.6.2 `optimizer`

| Key | Default | Meaning |
|---|---|---|
| `adam_betas` | `[0.9, 0.999]` | Adam's `betas`. The Nature paper's tuned value is `[0.99, 0.99]`; the arXiv paper keeps the default |
| `adam_weight_decay` | `0.0` | L2. The Nature paper's RL value is `1e-4` |

Both are read into optax's Adam (`ppo.optimizer`); null keeps the values in the table. They take
effect on a restored run as on a fresh one: a JAX restore rebuilds the optimiser from the current
config and loads only the arrays (register entry 52).

### 5.6.3 The `algorithm` group

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

### 5.7 The `extensions` group

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.

## 6. `tick_size`

`tick_size` is the price grid. gym-CDA holds every price as an integer number of ticks (register
entry 11 in [parity_divergences.md](../gym_continuousDoubleAuction_jax/docs/parity_divergences.md)),
so every price the action layer makes, and every price in the book, is on the grid by construction:
there is nothing to round and no off-grid price to refuse (entry 29). `tick_size` converts ticks to
price units where a price leaves the integer world, in the observation (`state_helper`) and the
info record. A batch auction clears at a half tick at most (`price2`, entry 14). The RLlib
implementation built prices as floats and had to snap them to the grid; the drift that caused is
[S3-4](29_fixed_issues.md#s3-4--the-order-books-tick_size-is-inert-verified-fixed).

---

## 7. Adding a knob

1. Add the key to the right file, in the right group, with a `_note` if the reason is not obvious. A
   new env key goes in both `env_defaults.json` and `train_config.json`'s `environment` group.
2. Read it through `config_loader` at the point of use. Do not give it a Python default.
3. If a run should be able to set it, add it to `RunConfig` (`train/train.py`) as a field that
   defaults to `None` and is read from the file in `__post_init__`, or to an override dict.
4. If the code cannot honour every value the key could take (a cardinality wired to a mapping, a
   count that has to be odd), validate it and raise at construction, naming the key. A structural
   value that is silently ignored is worse than a literal, because the file claims it works.
5. Mention it in a document: `tests/test_docs_coverage.py` fails on a key no document names.

---

## 8. Runtime profiles

> Removed with the RLlib implementation (issue #553): this section described settings only that implementation read. Its text is in `docs/18_configuration.md` at the tag `rllib-final`.
