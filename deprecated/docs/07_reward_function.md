# 7. Reward Function

> **Deprecated.** This is the RLlib implementation's version of this document, kept as it was when the RLlib implementation was deprecated ([MOVED.md](../MOVED.md)). The current gym-CDA is the JAX implementation, and its version is [docs/07_reward_function.md](../../docs/07_reward_function.md).

The six-term formula (five that shape trading and a sixth, shipped at zero, that can charge dead order-management actions), the account plumbing that feeds it, its measured decomposition, and how to
tune it.

Related: [04_accounting.md](04_accounting.md) (where the inputs come from),
[12_perspective_rl_researcher.md](12_perspective_rl_researcher.md) §3 (the analysis),
[10_testing.md](10_testing.md) §5.

---

## 1. Stated objectives

From the function's own docstring
([`reward_helper.py`](../gym_continuousDoubleAuction/envs/exchg/reward_helper.py)),
the reward is shaped to encourage five behaviours:

1. **Maximize NAV** — the primary growth objective.
2. **Reduce the number of trades** — a per-fill penalty on execution.
3. **Selective order placement** — a penalty for entering the market at all, making "hold" the
   default best action unless conviction is high.
4. **Lower drawdown risk** — a drawdown penalty plus asymmetric loss aversion.
5. **Capture spread** — a bonus for passive fills, to encourage liquidity provision.
6. **Do not fire dead order-management actions** — `dead_action_penalty`, per `modify`/`cancel`
   that named no resting order. **Ships at 0.0**: any positive value makes the game negative-sum
   (S1-3), so it is a knob for a measured run, not a default; the miss already reaches the policy
   through the `unmatched_last_step` observation field, which costs nothing
   ([S3-24](../../docs/29_fixed_issues.md#s3-24--modify-and-cancel-cannot-be-aimed-so-they-are-mostly-dead-actions-verified-fixed), phase 3).

The intent is sound and reads like it was written by someone who trades. §5 shows how much of it
actually binds.

---

## 2. The formula

From
[`reward_helper.py`](../gym_continuousDoubleAuction/envs/exchg/reward_helper.py).
The six coefficients are `env_config` keys, set on the helper in
[`reward_helper.py`](../gym_continuousDoubleAuction/envs/exchg/reward_helper.py) —
see [18_configuration.md](18_configuration.md) §2.2:

```python
# Everything NAV-derived is a FRACTION OF STARTING CAPITAL, not dollars.
scale = float(trader.acc.init_nav)
nav_change = float(trader.acc.nav - trader.acc.prev_nav) / scale

# Set from the env config; the values below are the defaults.
order_penalty = self.order_penalty  # 1e-05  (0.1 bps of init capital)
trade_penalty = self.trade_penalty  # 2e-05  (0.2 bps)
drawdown_penalty = self.drawdown_penalty  # 0.2
passive_bonus = self.passive_bonus  # 2e-05  (0.2 bps)
loss_multiplier = self.loss_multiplier  # 1.0    (see below: 1.0 or nothing)

# 1. Loss aversion, currently off
nav_term = nav_change * (loss_multiplier if nav_change < 0 else 1.0)

# 2. The SIGNED CHANGE in distance from peak NAV, not the distance
previous_drawdown = float(trader.acc.drawdown)
current_drawdown = float(max(0, trader.acc.max_nav - trader.acc.nav))
drawdown_change = (current_drawdown - previous_drawdown) / scale

# 3. Comprehensive reward formula
reward = (
    nav_term
    - order_penalty * trader.acc.order_step_placed
    - trade_penalty * trader.acc.num_trades_step
    - drawdown_penalty * drawdown_change
    + passive_bonus * trader.acc.num_passive_fills_step
)
```

| Term | Sign | Driven by |
|---|---|---|
| `nav_term` | ± | NAV change as a fraction of starting capital |
| Order penalty | − | `order_step_placed` — 1 if a market or limit order was approved this step |
| Trade penalty | − | `num_trades_step` — actual fill events this step |
| Drawdown penalty | ± | the *change* in `max_nav - nav`; negative as drawdown opens, positive as it closes |
| Passive bonus | + | `num_passive_fills_step` — fills where this agent was the `counter_party` |

### 2.1 Three properties this formula has and the previous one did not

**Value targets are O(1).** Dividing by `acc.init_nav` — the account's own record of what the
trader started with, so it cannot drift from the ledger — is what unblocked the critic. PPO clamps
the value loss at `vf_clip_param` (RLlib's default 10.0), and dollar-scale NAV targets in the
10⁴–10⁷ range made `clamp(vf_loss, 0, 10)` flat, so the critic's gradient was exactly zero.
That is [S1-1](../../docs/29_fixed_issues.md#s1-1--ppos-critic-receives-zero-gradient-verified-fixed), and `integration/test_progress_and_vf.py` now asserts against it live rather than
pinning it as an expected failure.

**The drawdown charge telescopes.** Charging the *level* billed one early loss on every one of an
episode's 4,096 remaining steps, even to an agent that never traded again ([S2-1](../../docs/29_fixed_issues.md#s2-1--drawdown-is-penalised-as-a-level-not-an-increment-verified-fixed)). The signed
change sums over an episode to exactly `-drawdown_penalty × final_drawdown`, whatever path was
taken to get there.

The sign matters as much as the switch to a change. Clipping at `max(0, Δ)` — charging only newly
*opened* drawdown — reads like the cautious option and is not: below the peak it bills `nav_term`
a second time on every losing step and refunds nothing on the way back up, so a round trip costs
`drawdown_penalty × X`. That is an asymmetric loss multiplier wearing a different hat, and it
reintroduces precisely the negative-sum bias `loss_multiplier: 1.0` exists to remove.

**The reward is zero-sum when NAV is.** Total NAV is conserved exactly, so `Σ nav_change = 0`
across agents — and measured over 1,000 random-agent steps, `nav_term` now sums to **exactly
0.000000**. Any `loss_multiplier > 1` breaks that, which is what made passing dominant for every
agent ([S1-3](../../docs/29_fixed_issues.md#s1-3--doing-nothing-is-a-dominant-strategy-verified-fixed)).

The five coefficients **are** configuration now. They were function-local literals with a code
comment acknowledging they "can be moved to config"; they are `env_config` keys, set on
`RewardModel.__init__`, defaulting from `config/env_defaults.json` and supplied by
`TrainConfig.env_config` from the `environment` group of `config/train_config.json`. They are
therefore captured in the checkpoint's config and sweepable — which matters, because for a
research repository reward shaping is the primary experimental axis.

The formula is also accumulated **as a dict of signed terms**, not as one expression:

```python
terms = {
    "nav_term": ...,
    "order_penalty": ...,
    "trade_penalty": ...,
    "drawdown_penalty": ...,
    "passive_bonus": ...,
}
reward = 0.0
for value in terms.values():
    reward += value
```

Two deliberate consequences. Iterating the dict means a term added later cannot be logged but left
out of the reward. And the left-to-right accumulation is *not* `sum()`: on Python 3.12+ the
builtin applies Neumaier compensated summation to floats, which is more accurate and disagrees
with the original expression on ~44% of random inputs — instrumenting the reward must not change
what the agent is trained on.

> **`nav_term` is zero-sum; the whole reward is not quite.** §2.1 measured `nav_term` summing to
> exactly `0.000000` across agents, which is the property that matters and the one that was
> broken. The four shaping terms are still not conserved — the three penalties are strictly
> negative and `passive_bonus` strictly positive — so returns remain *slightly* incomparable
> across policies playing different roles. The magnitude is what changed: the shaping terms are
> now ~0.5–1% of a typical NAV move rather than 2.4× it, so a policy can no longer clear the
> league's pooled `mean + k·std` threshold by trading *less* rather than *better*. The
> comparability caveat survives as a caveat; it is no longer a dominant strategy — see
> [12_perspective_rl_researcher.md](12_perspective_rl_researcher.md) §3.2.

---

```mermaid
flowchart LR
    NAV["nav - prev_nav<br/>(set inside mark_to_mkt)"] --> SC["/ acc.init_nav<br/>a FRACTION of starting capital"]
    SC --> LA{"< 0?"}
    LA -->|"yes"| NT1["x loss_multiplier (1.0 - off)"]
    LA -->|"no"| NT2["x 1.0"]
    NT1 --> T1["nav_term"]
    NT2 --> T1

    OSP["order_step_placed (0 or 1)"] --> T2["- order_penalty x it"]
    NTS["num_trades_step"] --> T3["- trade_penalty x it"]
    DDN["max(0, max_nav - nav)<br/>this step"] --> DDD["minus acc.drawdown<br/>(last step's level)<br/>/ acc.init_nav"]
    DDD --> T4["- drawdown_penalty x the SIGNED CHANGE"]
    NPF["num_passive_fills_step"] --> T5["+ passive_bonus x it"]

    T1 --> SUM["reward = sum of the six, left to right<br/>(dead_action_penalty is -0.0 at the shipped coefficient)"]
    T2 --> SUM
    T3 --> SUM
    T4 --> SUM
    T5 --> SUM

    SUM --> RD["rewards[agent_id]"]
    SUM --> ACC["acc.reward, acc.reward_terms, acc.drawdown"]
    ACC --> INFO["info['reward_terms']"]
    INFO --> MET["reward_term_mean_* and<br/>reward_term_var_share_* metrics"]
    INFO --> PARQ["reward_term_* columns in the Parquet record"]
```

### 2.2 The last step: `terminal_valuation`

An episode ends with positions still open, and the last step's `nav_term` is the change to a NAV
that values them at the mark. Under `terminal_valuation: "liquidation"` that one step measures the
change to `terminal_value.terminal_nav` instead: the position valued at what the final book would
pay for it, best price first, the trader's own orders skipped, the taker fee paid, and the
contracts the book cannot take at the deepest price reached moved `terminal_haircut` against the
holder ([`terminal_value.py`](../gym_continuousDoubleAuction/envs/exchg/terminal_value.py),
[18](18_configuration.md) §3.0.5). Nothing is traded and no account changes; the other five terms
and every earlier step are as before. Holders on one side share the book (`liquidation_sharing`,
default `"pro_rata"`): the longs close into the bids together and the shorts into the asks
together, each resting order split between the holders still closing in proportion to what each
has left, the order's owner left out, as one closing auction sells every position into the same
book (`terminal_value.terminal_navs`). `"independent"` values each holder against the whole book,
so two longs are both credited the same bids, the behaviour before
[#392](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/issues/392) was fixed
([29](../../docs/29_fixed_issues.md)).

Under `terminal_valuation: "settlement"`, which needs the `exogenous` key, the last step measures
the change to `terminal_value.settlement_nav`: the position paid at the hidden fundamental, with
no book read and no fee ([31](31_exogenous_market.md) §1.1). Across all accounts the settlement
payments sum to zero, so that last step stays zero-sum.

### 2.3 Every step against the book: `step_valuation`

With `step_valuation: "liquidation"` the steps before the last measure `nav_term` against
`terminal_value.terminal_nav` too: each step's term is the change in the trader's NAV with its
position valued against that step's book, and the last step still ends at `terminal_valuation`'s
value. The changes telescope, so an episode's total `nav_term` is the same as under `"mark"`; what
moves is when the charge for a position the book cannot absorb is felt, which is while it is held
rather than all on the last step. It exists because cda_rsi's L0 agents, trained under
`terminal_valuation: "liquidation"`, still ended 512-step episodes in thin books holding 85 to 360
lots and lost 0.2 to 1.4% at liquidation value while about breaking even at the mark. The other
five terms, the accounts and NAV conservation are unchanged ([18](18_configuration.md) §3.0.5).

Over an episode the `nav_term`s telescope to `terminal_nav - init_nav` instead of
`nav - init_nav`. The difference is what a holder would lose closing out, so the last step is
negative-sum by exactly the spread and haircut paid on positions the book could not absorb. That is
the purpose, and it is not the S1-3 collapse: a flat trader, or one whose position the book can
take at the mark, loses nothing. A bare env defaults to `"mark"`, the previous behaviour, because the
switch changes the game; training defaults to `"liquidation"` (`train_config.json`)
([S2-16](../../docs/29_fixed_issues.md#s2-16--an-open-position-is-paid-at-the-mark-however-little-the-book-would-pay-for-it-verified-fixed)).

---

## 3. Account plumbing

The formula needs per-step and high-water-mark state that the account did not originally track.

**[`account.py`](../gym_continuousDoubleAuction/envs/account/account.py)** — added:

- `max_nav` — historical peak NAV, for the drawdown term.
- `num_trades_step` — fill events within one environment step.
- `num_passive_fills_step` — fills where the agent was the passive `counter_party`.
- `order_step_placed` — flag (0/1), set when a new market or limit order is approved.
- `num_rejected_step` — orders `_order_approved` refused this step. Not a reward input; it exists
  because `order_step_placed` is 0 both for an agent that never tried and for one whose every
  order was refused, and those are opposite behaviours.
- `reward`, `reward_terms`, `drawdown` — what the reward *was*, kept so it can be reported.

**[`calculate.py`](../gym_continuousDoubleAuction/envs/account/calculate.py)** — `cal_nav`
recomputes NAV and `update_peak` raises `max_nav` to it; the env calls `update_peak` once per step,
after the liquidation cascade, so a NAV that existed only between two re-marks is never a peak
(R-4 in [29](../../docs/29_fixed_issues.md#from-the-2026-10-07-review)).

**[`trader.py`](../gym_continuousDoubleAuction/envs/agent/trader.py)** — in `place_order`,
`order_step_placed` is set **only** for `market` and `limit` types. `modify` and `cancel` are
cost-free, so an agent can manage risk without being penalised for it.

**[`exchg_helper.py`](../gym_continuousDoubleAuction/envs/exchg/exchg_helper.py)** — the per-step
counters (now six, with `num_rejected_step`, `num_unmatched_step` and `num_obs_clipped_step`) are reset to 0 at the end of each step, *after*
`set_reward` **and** `set_info` have read them. That ordering is correct and easy to break.

Two fields exist purely so the reward is observable rather than only computed: `acc.reward_terms`
holds the five signed contributions, and `acc.drawdown` holds the level the penalty charged. Both
were previously derived inside `set_reward` and thrown away, which is what made §6.4 impossible to
measure.

---

## 4. Measured behaviour

**[verified]** — 4 agents, `init_cash = 1,000,000`, 300 steps of uniformly random actions, before
and after the normalisation described in §2.1. Rewards are in different units on the two sides
(dollars then, fractions of starting capital now), so read the *ratio to the all-pass baseline*,
which is exactly zero in both.

| | before | after |
|---|---|---|
| all agents pass, total return | `0.0` | `0.0` |
| random trading, total return | **−591,027** | **−0.0104** |
| total NAV, both policies | 4,000,000.00 | 4,000,000.00 |

The passivity bias is down by seven orders of magnitude, and NAV conservation is untouched — it is
a ledger invariant and the reward never touched it.

Decomposition over 1,000 random-agent steps × 4 agents, after:

```
term                 signed total    share of |magnitude|
nav_term                +0.000000                   81.9%
drawdown_penalty        -0.003909                   16.3%
trade_penalty           -0.028560                    0.9%
order_penalty           -0.017850                    0.6%
passive_bonus           +0.014280                    0.4%
```

Three things to read off it. `nav_term` sums to **exactly zero** across agents — the zero-sum
property is now visible in the reward, not only in the ledger. It also carries 82% of the total
magnitude, so the P&L signal dominates the shaping terms rather than the other way round. And
`passive_bonus` is exactly half `trade_penalty`, because every fill has one aggressor and one
passive side; that identity is a useful check that the counters are being attributed correctly.

Residual friction is −0.036 over 4,000 agent-steps, or −9e-6 per agent-step, against per-step NAV
moves of ~2e-3. Roughly 0.5% of the signal: a cost, not a tax.

### 4.1 The drawdown term is a signed change

The term charges the **change** in distance from peak NAV, not the distance:

```python
previous_drawdown = float(trader.acc.drawdown)
current_drawdown = float(max(0, trader.acc.max_nav - trader.acc.nav))
drawdown_change = (current_drawdown - previous_drawdown) / scale
```

The per-step charges telescope: over an episode they sum to `-drawdown_penalty × final_drawdown`
regardless of path. A round trip is free, ending in drawdown is still penalised, and the term
cannot be farmed — the sum is bounded above by zero because drawdown itself is. Why the change is
signed rather than clipped at zero is §2.1. `max_nav` itself is in the observation ([05](05_observation_space.md)), so the term is
not a function of anything the agent cannot see.

`trader.acc.drawdown` is load-bearing twice: it is the diagnostic docs/11 §2.3 wanted recorded,
**and** it is what the next step reads back as `previous_drawdown`. Dropping it would silently
restore a level penalty, since the "change" would then equal the level on every step.

The level penalty this replaced, charged every step until NAV recovered and measured at 2.4× the
NAV term, is [S2-1](../../docs/29_fixed_issues.md#s2-1--drawdown-is-penalised-as-a-level-not-an-increment-verified-fixed).

### 4.2 The micro-terms are calibrated to a typical NAV move

`order_penalty`, `trade_penalty` and `passive_bonus` are expressed in the same units as everything
else — fractions of starting capital, where `1e-04` is one basis point, so
`1e-05` is 0.1 bp. Calibration came from
measurement rather than choice: over 8,000 random-agent steps, 37% of steps move NAV at all, and
one that does moves it by a median **1.9e-03** of starting capital (p90 7.3e-03). The penalties sit
at 0.5–1% of that median move.

`passive_bonus` is set equal to `trade_penalty`, so a passive fill is net-free while an aggressive
one costs 0.2 bps. That is objective 5 ("capture spread") expressed as a price rather than as a
separate bonus competing with the trade penalty. When they were raw currency amounts they were 5–6
orders of magnitude too small to matter ([S2-3](../../docs/29_fixed_issues.md#s2-3--transaction-cost-proxies-are-10⁵-too-small-verified-fixed)).

### 4.3 Passing scores zero, and trading is not dominated

Passing every step scores exactly zero; random trading scores −0.0104 on the same 4 agents × 300
steps. That is correct rather than a defect — in a zero-sum market no reward can make trading
positive-sum *on average*, and it should not try. What matters is that the residual friction
(~0.5% of a typical NAV move) is far smaller than the edge an agent with any skill can capture, so
trading is not dominated for an agent that has one. Whether that is enough to produce a liquid
market in practice is a training question, and it is what [23](23_probe_harness.md) and a real run
are for. The reward under which doing nothing *was* the dominant strategy, and the two changes that
removed it, are [S1-3](../../docs/29_fixed_issues.md#s1-3--doing-nothing-is-a-dominant-strategy-verified-fixed).

---

## 5. Stated objectives versus realised ones

| Stated objective | Achieved? |
|---|---|
| "Maximizing NAV" | Yes — `nav_change` is the dominant signed term |
| "Reducing number of trades" | No — the 0.05 penalty is ~10⁵× too small |
| "Selective order placement" | No — same, the 0.1 penalty |
| "Lowering drawdown risk" | **Over-achieved** — the penalty is ~2× the entire NAV term **[verified]** and drives the policy to inaction |
| "Capturing spread" | No — the 0.1 passive bonus is negligible, and with zero fees there are no spread economics to capture |

The implementation collapses to "NAV change, minus an enormous drawdown tax". Putting every term
on a common scale — fractional-NAV units — would make the stated objective the realised one.

---

## 6. Tuning guide

Objective values for these scalars come from aligning them with the environment's financial scale
(tick size, order size, initial cash).

### 6.1 Conviction threshold — `order_penalty`

Defines the minimum expected profit required to justify moving at all.

```
order_penalty ≈ Avg_Expected_Profit_Per_Share × Min_Trade_Size
```

If an agent should only enter for a 2-tick move on 10 shares at a 0.01 tick:
`0.01 × 2 × 10 = 0.20`.

Recommended range: **0.01% – 0.1% of the average capital deployed per trade**.

### 6.2 Loss aversion — `loss_multiplier`

Prospect theory puts human loss aversion at roughly 2×.

| Setting | Value |
|---|---|
| Conservative | 1.5 |
| Standard | 2.0 |

Multipliers above 1.0 create a gravity toward neutral positions, discouraging high-variance
gambling. Note the interaction with §4.3: because NAV is conserved across the population, any
multiplier above 1.0 makes the *summed* reward strictly negative, which is part of what makes
passivity dominant. That is why the default is 1.0, and why a value above it changes the game
rather than tuning it ([S1-3](../../docs/29_fixed_issues.md#s1-3--doing-nothing-is-a-dominant-strategy-verified-fixed)).

### 6.3 Drawdown matching

Scale `drawdown_penalty` so that a deep drawdown (say 5%) exerts negative pressure equivalent to
several steps of normal profit:

1. Estimate `Avg_Profit_Per_Step`.
2. Set the coefficient so `Penalty(5% drawdown) ≈ 2 × Avg_Profit_Per_Step`.

**Warning:** set too high, the agent becomes catatonic the moment a drawdown begins — which is
the current state. Fix the level-versus-delta problem (§4.1) *before* tuning the coefficient;
otherwise you are tuning a term whose magnitude depends on `max_step`.

### 6.4 Component balance

During training, monitor each term's contribution to total reward variance. A healthy split:

| Component | Target share of variance |
|---|---|
| NAV change | ~70% |
| Penalties | ~20% |
| Bonuses | ~10% |

All six terms are logged individually, in `info["reward_terms"]`, as signed contributions that
sum exactly to the reward. They are also **already reduced**: `reward_term_mean_<term>` and
`reward_term_var_share_<term>` are emitted per episode, the shares normalised across the six so
they sum to 1. "The drawdown penalty is now 80% of the signal" is therefore something a run says
while it is happening, not something recovered afterwards from a file. See
[11_logging_and_observability.md](11_logging_and_observability.md) §1.2 and §2.4.

### 6.5 Make coefficients scale-invariant

Instead of hardcoding `0.1`, use a relative value such as `0.0001 * trader.acc.init_nav`.
Hyperparameters then stay meaningful regardless of the absolute cash level of the simulation.

The NAV-derived terms already work this way: everything is divided by `acc.init_nav` (§2), so
rewards are O(10⁻³) and returns O(1). That normalisation is what fixed [S1-1](../../docs/29_fixed_issues.md#s1-1--ppos-critic-receives-zero-gradient-verified-fixed),
[S2-1](../../docs/29_fixed_issues.md#s2-1--drawdown-is-penalised-as-a-level-not-an-increment-verified-fixed) and [S2-3](../../docs/29_fixed_issues.md#s2-3--transaction-cost-proxies-are-10⁵-too-small-verified-fixed) together.
