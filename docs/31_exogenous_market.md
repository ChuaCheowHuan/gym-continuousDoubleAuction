# 31. The Exogenous Market: a Hidden Fundamental and Traders That Do Not Learn

A league of learning agents that trade only with each other is a closed zero-sum game. There is
no value for the book to discover and no flow from outside, so the only information in the book
is the other agents' behaviour ([13](13_perspective_financial_trader.md) §10, item 12). The
`exogenous` config key adds what such a market lacks, the mix agent-based market simulators such
as ABIDES use:

- a **fundamental** value, hidden from every observation, that the position settles at;
- **noise traders**: liquidity demand from outside the league;
- **informed traders**, who see the fundamental late and noisy (Kyle 1985, Glosten and Milgrom
  1985);
- **market makers**, whose quotes move against their inventory, which is how informed flow
  moves the price;
- a **replay** trader that reposts a recorded order book every step.

It is off by default (`enabled: false`), and then nothing is built and nothing is drawn, so a run
that does not enable it is the run it was before. The code is
[`envs/exchg/exogenous.py`](../gym_continuousDoubleAuction_jax/envs/exchg/exogenous.py), the tests
[`test_exogenous.py`](../gym_continuousDoubleAuction_jax/test/test_exogenous.py), which check the
JAX background market against the RLlib reference's given the same draws. The RLlib version of
this page is [deprecated/docs/31_exogenous_market.md](../deprecated/docs/31_exogenous_market.md).

```mermaid
flowchart LR
    F["fundamental V<br/>ou_jump or replay"]
    subgraph BG["background traders: accounts after the agents"]
        MM["market makers<br/>quote around anchor − λ·inventory"]
        IN["informed<br/>see V late and noisy"]
        NO["noise<br/>random market orders"]
        RP["replay<br/>reposts a recorded book"]
    end
    AG["learning agents<br/>observe the book only"]
    BOOK[("order book")]
    F --> IN
    F -->|"settlement at the last step"| AG
    MM --> BOOK
    IN --> BOOK
    NO --> BOOK
    RP --> BOOK
    AG <--> BOOK

    classDef learn fill:#2E4986,stroke:#1F3366,color:#fff
    classDef book fill:#0E6F58,stroke:#0A5242,color:#fff
    classDef neutral fill:#49515F,stroke:#2F353F,color:#fff
    class AG learn
    class BOOK,MM,IN,NO,RP book
    class F neutral
```

## 1. The fundamental

`fundamental.process` picks it:

- **`ou_jump`** (default): it starts at the episode's price anchor and each step moves
  `mean_reversion × (anchor − V)` back towards it, plus a normal step of `volatility_ticks`
  ticks and, with probability `jump_prob`, a normal jump of `jump_ticks` ticks. It is floored at
  one tick. With the defaults (0.002, 0.5, 0.01, 4) its stationary spread is about 11 ticks and
  over a 512-step episode it is close to a random walk.
- **`replay`**: the recorded mid of the replay file's row for the step, times
  `replay.price_scale` (§4).

No agent observes it. Every agent's `info` carries it as `fundamental`, at reset and on every
step, so a probe or a log can read it.

### 1.1 Settlement: `terminal_valuation: "settlement"`

On the episode's last step the open position is paid at the fundamental:
`terminal_value.settlement_nav` replaces the marked value of the position with `|q| × V` (a
long receives it, a short pays it). This is how a cash-settled future expires. No book is read
and no fee is charged, so `terminal_haircut` does not apply. As with `"liquidation"`
([18](18_configuration.md) §3.0.5) only the final step's `nav_term` changes: no trade is made
and no account moves. `"settlement"` is refused unless `exogenous.enabled` is true.

Settlement removes the mark exploit at its root ([29](29_fixed_issues.md) S2-16): a position
built by pushing the mid away from the fundamental is paid at the fundamental, not at the
pushed mid.

## 2. The background traders

Each is an ordinary `Trader`, numbered after the agents in the order market makers, informed
traders, noise traders, replay, each with its own `cash`. So the cash checks, self-match
prevention, matching, fees, the margin and liquidation rules and NAV conservation cover them as
they cover the agents: `sum(NAV) + fees_collected` equals the starting cash of every account,
agents and background together. Training's per-episode audit sums the same accounts
([29](29_fixed_issues.md) S2-17). Only the agents (`env.agent_traders`) get observations,
rewards, terminations and infos; the spaces are the same with the key on or off.

| Kind | Each step |
|---|---|
| `market_makers` | Cancel every own order, then post `levels` bids and asks, `level_size` each, the touch `half_spread_ticks` from a centre of `anchor − inventory_skew_ticks × tick × inventory` (bids rounded down, asks up). The centre is the maker's price impact, Kyle's λ: a maker that has sold quotes higher. |
| `informed_traders` | See the fundamental `lag_steps` late plus normal noise of `signal_noise_ticks` ticks, turn it into the expected settlement value (the deviation from the anchor decays by `(1 − mean_reversion)` per remaining step), and buy at market if that beats the best ask by `threshold_ticks` ticks, or sell if it is that far under the best bid. The size is at most `max_size`, the touch's volume, and what keeps the position within `max_position`. With `size_mode` `max` (the default) it asks for `max_size`; with `uniform` it asks for a size drawn from 1 to `max_size`, as a noise trader does, on a generator of its own, so the fundamental and every other draw are the same as under `max`. Under `max` with the default makers every informed print is 20 lots and every noise print at most 10, so print size alone names the informed trader; `uniform` removes that tell (cda_rsi found its panel v5 predictor leaned on it). |
| `noise_traders` | With probability `arrival_prob`, a market order of random side and a size drawn from 1 to `max_size`. |
| replay | Cancel every own order and post the replay file's row for the step (§4). |

The makers and the replay trader requote at the top of the step, before the agents' orders, as
fast liquidity does. The informed and noise traders' market orders join the agents' decoded
orders in the step's shuffle. The agents decode their actions against the book they observed,
before the makers requote.

Every draw (the fundamental, the noise traders, the informed traders' noise, the replay start)
comes from the key: each step draws one `Draws` record from the step's key, and the replay start is
drawn at reset. The draws do not depend on what the agents do, so a key fixes the fundamental's
path whatever the policy. The distributions are the RLlib reference's; the random stream is JAX's,
so a JAX run and an RLlib run with the same seed see different paths, and are equal given the same
draws (register entry 41). Prices on the tick grid are rounded from float64, which agrees with the
reference at a tick of 1 (entry 42).

### 2.1 What the defaults produce

Measured on the RLlib reference, whose background market the JAX one reproduces, with the agents
passing, so the market is the background alone (2 agents, 512 steps, 24 seeds, default settings): the mid's correlation with the fundamental averaged 0.83; the
informed trader made +919 ± 323 per episode at settlement, the makers +3,450 ± 221, and the
noise traders, who pay the spread, lost about 2,000 each.

The informed trader's `max_size` (50) is what keeps the price informative once agents trade.
With two agents sending random orders, an informed trader limited to 10 contracts a step was
drowned out (the correlation fell to 0.2); at 50 it was 0.74, and with three informed traders
0.80 (cda_rsi `phase1` probe, 16 seeds). The reference's `test_exogenous.py` checks the sign of
the informed P&L and a correlation above 0.5 on a shorter run.

## 3. Configuration

The whole group, with its defaults, is `exogenous` in
[`env_defaults.json`](../config/env_defaults.json) and
[`train_config.json`](../config/train_config.json). A config names only what it changes; the
rest is laid over from the default, and a key the default lacks raises by its dotted name:

```json
"exogenous": {"enabled": true, "noise_traders": {"count": 4}},
"terminal_valuation": "settlement"
```

The JAX trainer has a named market that turns this on: `--market-preset realistic` (group `jax_market_presets` in
[`tunable_constants.json`](../config/tunable_constants.json); [18](18_configuration.md)) opens at 1,000-2,000 and
settles at the fundamental. It is not the default.

Every bound is checked at construction (`exogenous.validate`), naming the key. Values in ticks
are multiples of `tick_size`, so the same settings mean the same thing on any price grid.

## 4. Replay mode

`replay.path` names a CSV of book snapshots, one row per step, best level first:

| Column | Meaning |
|---|---|
| `bid_px_k`, `bid_sz_k` | The k-th bid's price and size, k from 1 |
| `ask_px_k`, `ask_sz_k` | The k-th ask's price and size |

Other columns (a timestamp) are ignored, an empty cell is a missing level, and a row with no
price on either side is refused when the file is loaded. Prices are multiplied by `price_scale`
and snapped to the tick grid outwards (bids down, asks up); sizes are multiplied by
`size_scale` and rounded, and a level that rounds to 0 is skipped. At most `levels` levels a
side are posted.

At reset the episode starts at a random row that leaves room for the horizon (`start:
"random"`) or at the first (`"first"`), and the price anchor moves to that row's mid. With
`fundamental.process: "replay"` the fundamental is the recorded mid, so settlement pays the
recording's final mid. The replay trader has `replay.cash` and takes the other side of every
fill against its levels.

This is replay with reset, the simplest kind: an agent's fill removes liquidity only until the
next step, when the recorded book is posted again, so an agent's market impact on the replayed
book lasts one step. Use it for out-of-sample checks, not to measure impact.

The file format is this repository's; converting an exchange's feed or a public dataset into it
is the job of the tool that records or downloads it (cda_rsi's `cda_rsi.market` converters).

## 5. Limits

- The makers' anchor is the episode's price anchor, not a learned estimate: they learn the
  fundamental only through the inventory the informed flow leaves them with.
- The informed traders know the process's mean reversion and the horizon; they are a scripted
  benchmark, not a model of a real informed trader.
- Background traders are not liquidated differently from agents; with their default cash they
  are never near the margin.
- `train.evaluate` builds its env from the checkpoint's `env_config`, so it plays with the same
  `exogenous` settings the run trained with.
