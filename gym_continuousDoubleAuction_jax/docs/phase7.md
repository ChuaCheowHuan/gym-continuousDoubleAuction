# Phase 7: the research layer

Phase 7 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) rebuilds the market of `cda_selfplay` (the one the Stage 1 and Stage 2 results rest on) as
**optional overlays on the JAX exchange**, so that the default behavior stays gym-CDA's and the research market is a configuration of
the same engine. Nothing here is in gym-CDA, so no overlay has a differential test against it: each is checked against `cda_selfplay`
itself.

The research layer is removed: the runners and instruments in `train/` (7g-i, the `train/` part of 7g-ii, and 7h) in
[17 §234](../../docs/17_changelog.md), and the overlays in `envs/research/` with their hooks in the exchange in
[17 §235](../../docs/17_changelog.md), both on 2026-12-26. This document records how it was built; every file is in the git
history.

## What the research market has, and where it lands

| Step | The research feature (`cda_selfplay/market.py`) | Where it hooks into the exchange | State |
| --- | --- | --- | --- |
| 7a | The hidden value: a random walk with jumps and calm/volatile regimes | `envs/research/value.py`, a process beside the exogenous fundamental | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7b | Signals: each learning seat draws a quality per episode (none, low, high) and sees the value plus fresh noise of that quality | `envs/research/signals.py` and the overlay's state, four extra observation channels before the action mask, a layout-stamp entry | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7c | Need traits: a quadratic inventory penalty, a target position by a deadline with a shortfall penalty (per-seat capital and the position cap are 7f) | `envs/research/need.py`, penalties applied to the reward in `step_core`, four observation channels | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7d | Settlement at the hidden value (positions settle at the value; P&L plus fees sums to zero) | `envs/research/reward.py`, the exchange's existing `settlement_nav` applied every step; no escrow change was needed (see below) | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7e | The three-head action: a target position, a bid offset and an ask offset (cancel, market toward the target, then quote) | `envs/research/action.py`, an agent's whole turn as one arrival in `step_core`, categorical-only policy heads, an `action` entry in the layout stamp | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7f-i | Per-episode ranges of the overlays' settings, and per-agent capital (the position cap) | `envs/research/episode.py`, the overlay's drawn settings and an `effective` config, seven observation channels that tell the agent this episode's market | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7f-ii | Per-episode fee rates, per-agent fee tiers and a pro-rata draw per episode | the accounts' fee rates set at each reset, and the matching rule made a per-episode value in `step_core` | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7f-iii | Random seats, and seats that sit out an episode | `envs/research/seats.py`, accounts after the agents each with a slot in the arrival order and a scripted turn, a per-seat key, `done` for a seat that sits out | **removed** ([17 §235](../../docs/17_changelog.md)) |
| 7g-i | The instruments that read arrays (`instruments.py`): stylized facts, probes, plasticity monitors, alarms, census pass, attribution alarms | `train/instruments.py` (numpy, host side), `jax_instruments` thresholds | **removed** ([17 §234](../../docs/17_changelog.md)) |
| 7g-ii | The exchange's record of an episode, with the census, accounting and attribution over it, and the known-truth markets (`known_truth.py`, but not its training check, which is 7h) | `research.instruments` overlay, `envs/research/record.py`, `train/instruments.py`, `train/known_truth.py` | **removed** ([17 §234, §235](../../docs/17_changelog.md)) |
| 7h-i | The K1 training check (`known_truth.k1_check`, `scripts/train_k1.py`) on the Phase 5 trainer with the research PPO settings | `research.told`, `train/research_ppo.py`, `train/k1.py` | **removed** ([17 §234](../../docs/17_changelog.md)) |
| 7h-ii | The Stage 2 runner (`stage2.py`, `scripts/stage2.py`): the curriculum, resumable seeds, the final evaluation and the judge | `train/stage2.py`, `jax_stage2` (the plan and curriculum) | **removed** ([17 §234](../../docs/17_changelog.md)) |

An overlay is a key in the env config (`research`), default off, validated by name like `exogenous`; its settings are in
`config/tunable_constants.json` -> `jax_research` (rule 1) and its layout, where it changes one, is in the layout stamp, so a checkpoint
trained under an overlay is refused by a run without it. Each overlay's tests include that the default is unchanged: the whole existing
suite is that test.

How an overlay is checked. The research market cannot be imported beside this package (this one turns 64-bit mode on, and the
research draws are 32-bit), so its outputs are **golden fixtures generated in a process of its own** (`test/golden/generate_research.py`),
and a test regenerates them and compares, so a fixture cannot drift. Deterministic parts (a draw's arithmetic, a reward term, a
decode) are compared bit for bit on recorded inputs. The market as a whole is compared through the instruments and the known-truth
checks of 7g on scripted agents, as statistics.

## 7a: the hidden value

`envs/research/value.py`: `ValueConfig`, `ValueState` (value in ticks, `float32`, and the regime), `Draws`, `draw(key)`,
`advance(cfg, state, draws)` (a pure function of the draws) and `path(cfg, key, start, n)`.

- Each step the regime flips with probability `regime_switch_prob`; then, with `vol` the regime's multiplier, the value moves by a
  normal draw of sd `value_step_sd x vol` and, with probability `jump_prob`, a jump of sd `jump_sd x vol`.
- It is `float32`, and `draw` takes its four numbers from the splits of the step key that the research market takes them from, so a
  recorded path of `cda_selfplay` is reproduced bit for bit. The exchange is `float64`; this module is not, on purpose.
- `from_config` reads `jax_research` (the defaults are the research market's) and refuses a setting outside the range
  `cda_selfplay` allows, or one that is not a setting, by name.

Not in 7a: using it. The exchange does not call it yet: 7b to 7d give it something to act on (signals read it, settlement uses it).
Register entry 56.

### How 7a is checked

`test/test_research_value.py`: four recorded paths of `cda_selfplay` (default settings, noisy with jumps, with regimes, and no noise)
replayed bit for bit, each step alone from the recorded state and chained; the fixture regenerated from `cda_selfplay` in a subprocess
and compared; the defaults and the ranges equal to `cda_selfplay`'s; out-of-range and unknown settings refused; the arithmetic is
`float32` with 64-bit mode on; and the process has the configured noise, jump frequency and regime occupancy, volatile steps moving `mult`
times as much.

Planted bugs, one at a time (measured): 13 of 13 failed the tests; one survived at first (the start price ignored, which the fixtures all
share) and got a case.

## The overlay mechanism (7b)

`envs/research/overlay.py` is the hook the later steps use.

- **Switch.** An env config's `research` key: `{"value": {...}, "signals": {...}}`. Absent is no overlay; `research` given at all runs the
  hidden value; `signals` present (even `{}`) adds signals. An unknown overlay or setting is refused by name.
- **State.** `EnvState.res` is `None` without an overlay (so the pytree of every default run is unchanged), else a `ResState`: the
  value's state, each agent's quality and current signal. The step key's research split (`fold_in(key, RESEARCH_SALT)`) is made only with an
  overlay on, so the exchange's own draws are the same on or off.
- **Observation.** The overlay's channels go **before the action mask**, which must stay last: the policy reads it there. `obs_dim` grows by
  the channels' width.
- **Layout stamp.** `layout_stamp(..., overlays)` adds an `overlays` entry (name to fields) only when an overlay adds fields, so the default
  stamp is gym-CDA's; `check_layout_stamp(..., overlays=)` refuses a checkpoint trained under another set of overlays, both ways, and the run
  driver saves and checks it.
- **Value.** In price units (the same as the reference price), starting at the episode's opening price; it is the step's `fundamental`
  when there is no exogenous market. With `tick_size` 1 the research market's ticks are the same units.

## 7b: signals

`envs/research/signals.py`: `SignalConfig` (`signal_p_none`, `signal_p_high`, `signal_sd_low`, `signal_sd_high`), `draw_quality`,
`signal`, `draw_signal`, `block`.

- A quality (`NONE`, `LOW`, `HIGH`) is drawn per agent per episode with the probabilities `[none, low, high]` (low is the rest); an agent's
  signal is the value plus normal noise of the quality's sd, refreshed each step, and nothing at all for none.
- The observation has four channels, `signal` (the signal's distance from the reference price in units of `signal_sd_low`, 0 for none) and
  the three quality flags.
- `float32` and the research market's draws (a quality is a `choice` with `float32` probabilities from split 0 of the reset key split eleven
  ways; a signal's noise is split 6 of the step key split eight ways), so a recorded `cda_selfplay` episode is reproduced bit for bit under
  `jit`, as its step is.

Register entry 57.

### How 7b is checked

`test/test_research_signals.py`: four recorded `cda_selfplay` episodes (default, other probabilities and sds, all-none, all-high with
regimes) replayed bit for bit (qualities, signals, observation channels, from the recorded key and reference price); the defaults and ranges
equal to `cda_selfplay`'s and every bad setting refused by name; the quality probabilities and signal noise statistically; and the wiring:
with the value alone, or with signals, the exchange's own observation (minus the channels), rewards and dones are bit-identical to a run with no
overlay, the action mask is still last, the channels are the block of the step's state, a batch resets qualities per episode, the layout stamp
names the overlay and refuses a checkpoint under another, and a run trains with signals on and a restore without them is refused.

Planted bugs, one at a time (measured): 20 of 20 failed the tests, among them each draw's key split, the noise sd of each quality, the block's scale, mask and flags, the channels placed after the action mask, a signal that is not refreshed, an overlay missing from the stamp or from its check, and a stale block at a step.

## 7c: need traits

`envs/research/need.py`: `NeedConfig`, `Traits` (risk, has-target, target, deadline per agent), `draw_traits`, `risk_term`, `deadline_term`, `block`.

- **Drawn per agent per episode** from the reset key: a risk aversion uniform in `[0, risk_max]`; with probability `target_prob` a target
  position, from the grid of `target_bins` positions evenly spaced over `[-position_cap, position_cap]`, among the nonzero ones within
  `target_max` (so it can be met exactly), and a deadline step uniform from `deadline_min_frac` of the episode (the exchange's horizon, so a
  `random` episode length works) to its end.
- **Reward.** Each step loses `risk x position^2` (the position after the step); at its deadline step an agent loses
  `target_penalty x |target - position|`. They are applied as `(reward - risk_term) - deadline_term`, the research market's order, in the
  exchange's reward units; `Info`'s reward is the penalised one, and the six `reward_terms` stay the exchange's. (Replacing the exchange's
  reward by the research market's `reward_scale x profit` form is 7d.)
- **Observation.** Four channels after the signals' (`CHANNELS`): the risk as a share of `risk_max`, whether there is a target, the target as a
  share of the cap, and the time left to the deadline as a share of the episode. The stamp's `overlays` entry lists them, and the overlay order
  is signals, then need.
- Every agent's cap is `position_cap` here; per-agent capital comes with 7f.

Register entry 58.

### How 7c is checked

`test/test_research_need.py`: four recorded `cda_selfplay` episodes (default, many targets with a heavy risk and penalty, no targets and no risk,
late deadlines): traits, initial and per-step channels bit for bit (eagerly), and each step's penalties equal to the recorded reward to the last place
(the profit term is made negligible there, with `reward_scale` 1e-30, because the research step's profit cannot be recomputed outside its jitted step to the
last place); defaults and ranges equal to `cda_selfplay`'s and bad settings refused by name; the trait distributions; and the wiring: with need on the
exchange's own observation (minus the channels) and dones are bit-identical to a run without it and the reward differs by exactly the two penalties in
order, with both overlays the channels are in order before the mask and the stamp refuses any other set, a random horizon contains every deadline and a batch redraws
traits, and a run trains with both overlays on.

Planted bugs, one at a time (measured): 21 of 21 failed the tests, among them each draw's key split, the zero target and the `target_max` limit, the deadline's floor and clip, the penalties' square, comparison and sign, each channel's scale, the overlay order, a reward that is not penalised, and a stale step count in the penalty or the observation; one survived at first (the observation's step count) and got a case.

## 7d: settlement at the hidden value

`envs/research/reward.py`: `RewardConfig(reward_scale)`, `from_config`, `profit(cfg, nav_after, nav_before)`.

- In the research market a position settles at the hidden value, not at a market price. With `research.reward` on, an agent's NAV is its cash with its
  position paid at the value (the exchange's `terminal_value.settlement_nav`, until now used only at an episode's end by the `settlement` terminal
  valuation) and a step's reward is `reward_scale x` the change in that NAV, in tick-contracts. It **replaces the exchange's six-term reward**; the need
  penalties, if on, come off it in the research market's order. `ResState.nav` carries each agent's last NAV at the value.
- The NAV change is exact in the ledger's integer units and only then scaled, so this is `float64`, where the research market accumulates the same in `float32`.
- Cash moves only between agents and to fees, so profit plus fees sums to zero over the agents: the agents' NAVs at the value plus the fees they paid
  are what they started with (exactly while the value stands still, to the rounding of each position's payment otherwise).
- **No escrow change.** The research market holds positions without escrow; the exchange holds cash against resting orders and margin against shorts. With
  the research market's starting cash (`init_cash` 1,000,000 against positions of at most 50 contracts at about 1,000) neither binds, so the exchange's
  approval and margin rules are left as they are: a run that sets a tight `init_cash` meets them, and that is the difference register entry 59 records.
- The overlay adds no observation field, so it is not in the layout stamp.

### How 7d is checked

`test/test_research_reward.py`: the reward is the scaled change in the NAV at the value, step by step, with money conserved at the value (NAVs plus fees equal
the starting cash); with the value still, profit plus fees sums to zero exactly (to zero with no fees) over the agents, and the NAVs plus fees equal the start
exactly; a moving value pays the position (reward follows position times the value's change) and still nets to zero with no fees; with need the penalties come
off the profit in order and the `Info` row carries the penalised reward; the overlay changes only the reward (observation, dones and terminations bit-identical);
the scale default and refusals; and a run trains with every overlay on at once;

a `tick_size` of 2 conserves money too, and an agent that does not trade is paid its position times the value's move in ticks (at tick sizes 1 and 2).

Planted bugs, one at a time (measured): 14 of 14 failed the tests (13 in this file, the unknown-overlay refusal in `test_research_signals.py`), among them the scale, its sign and unit, the change reversed, the starting NAV, the NAV not carried to the next step, the six-term NAV used, the value in price units instead of ticks, and the value of the step before; the last two survived the conservation checks (positions net to zero, so the value cancels) and got the per-agent case.

## 7e: the three-head action

`envs/research/action.py`: `ActionConfig`, `Action` (target, bid offset, ask offset), `decode`, `market_order`, `quote_size`, `reference_ticks`,
`last_after`, `target_grid`, `head_sizes`, `sample`, `flat`. The `research.action` overlay replaces the exchange's five-head action.

- **The turn.** Each step an agent cancels its resting quotes, sends a market order toward its target (at most `max_market_order`), posts a bid and posts an
  ask. The exchange's step had one order per agent; an agent's slot in the arrival order is now its whole turn (`exchg_helper._research_turn`), so the
  random order of the agents is the research market's, and one agent's orders are not interleaved with another's. The market order is worked out from
  the position the agent has when its turn comes (another agent may have traded with it since the step began), and a quote's size from the position
  after the orders before it, so no order takes the agent past the cap.
- **The research market's reference price.** A quote hangs from the mid of the best bid and ask rounded **down** to a tick (the exchange rounds half to
  even), or from the last trade price with a side empty. That last price is the research market's: the **volume-weighted average of the last order that
  traded, rounded** (the exchange's tape keeps the last fill's price), so the overlay keeps its own in `ResState.last`.
- **The policy.** The heads are three categorical ones (`ResearchHeads`: target, bid offset, ask offset), with no continuous head and no action mask: the
  action distribution, the model, the random baseline and the rollout are generic over the heads, and the five-head ones are unchanged (their tests
  pass). `env.action_kind`, `env.action_heads` and `env.action_from` carry the choice; the run driver passes them to the model.
- **The layout stamp** replaces `action_keys` and `action_sizes` and lists the heads under `overlays`, so a checkpoint trained under the other action is refused
  both ways (`layout_stamp(research=)`, `check_layout_stamp(research=)`).
- `need` and `action` must agree on `position_cap` and `target_bins` (a target is a position of the action's grid). Batch clearing is refused (an agent's turn
  is one arrival there is no batch equivalent of).

Register entry 60.

### How 7e is checked

`test/test_research_action.py`: four recorded `cda_selfplay` episodes (default settings, other offsets, sizes and cap, no fees, a small cap) of three agents, no random
seats: the exchange is fed the same actions and the same arrival order the research market drew, and after each of 25 steps has the same positions, the same book
(price, size and owner of every resting order, in priority order), the research last price, and cash and fees equal to the research market's `float32` accounting; the
defaults and ranges equal to `cda_selfplay`'s and every bad setting refused by name; the turn arithmetic (the grid, the clip, the side, quote sizes under the cap, and
that the market order reads the live position); positions under random play stay within a quote of the cap; the stamp, the policy heads (width, no mask, a fresh network
near uniform, KL zero against itself) and `env.action_heads`; a run trains under the action with every other overlay and a restore without it is refused; batch clearing is refused.

an agent that is out of the episode does not act; and the stamp, policy heads and mask.

Planted bugs, one at a time (measured): 26 of 27 failed the tests; the survivor is equivalent (posting the ask before the bid: the two sides never cross, so nothing differs). Among the others: the grid, the clip, the market order's side, the quote sizes and their room, the reference price's rounding and fallback, the VWAP last price, each configuration check, the cancel, the quote prices, the market order read from the step's starting position, the research last price not kept, a done agent acting, the stamp's keys and sizes, and a mask applied to the research heads; three survived at first (a negative quote size, a done agent, the mask on one path) and got cases.

## 7f-i: per-episode ranges and capital

`envs/research/episode.py`: `NAMES`, `BOUNDS`, `LATER`, `parse`, `draw`, `Drawn`, `CHANNELS`, `block`. `research.ranges = {name: [low, high]}` lists settings drawn afresh each episode,
uniformly in the range (whole numbers for the whole-number settings), instead of taking their configured value.

- **Which settings.** The ones the overlays in use read: the value's five, the signals' four, the need's five (`risk_max`, `target_prob`, `target_max`, `target_penalty`,
  `deadline_min_frac`), the action's two (`quote_size`, `max_market_order`), `position_cap` and `capital_mult`. A range needs its overlay on, and `position_cap` may not
  rise above the configured one. The tick size and episode length are refused by name (they are static in the exchange: register entry 63).
- **Capital.** Each agent draws its own `capital_mult`; its position cap is `max(round(episode position_cap x multiple), 1)`, and its target grid, targets and quote sizes
  scale with it. The cap is per agent (an array) in the need and action settings.
- **The draw** is the research market's: split 9 of the reset key split eleven ways, split again `len(NAMES) + 3` ways with one key per setting by its place in `NAMES`, capital
  from `fold_in(key, 7)`. The drawn settings live in `ResState.ep`; `overlay.effective(cfg, drawn)` lays them over the configured ones, and the overlays' step functions read that.
  Only what has a range is drawn, so a run without ranges has no extra state.
- **Observation.** Seven more channels (`episode.CHANNELS`) tell the agent this episode's market: the share of the episode left, the maker and taker fee (percent), its capital, its
  cap as a share of the configured cap, the tick size and whether matching is pro-rata. Like the research market's observation, the signal, risk and cap channels scale by the *configured*
  settings, not the drawn ones.
- The settings with a range are the draw's, so with the three-head action the exchange itself differs from a run without (caps and quote sizes change what is posted); with the five-head
  action a range on the value, signals or traits changes only the overlay.

Register entry 61.

### How 7f-i is checked

`test/test_research_ranges.py`: four recorded `cda_selfplay` episodes with ranges (the value's settings; the signals' and the need's; the action's, the cap and capital; a mix): every drawn
setting, each agent's capital and cap, the signal probabilities (to the last place: the research market builds them inside a jitted reset), the traits, qualities and first signals, and at
every step the value, the signals and all fifteen observation channels, bit for bit; parsing and every refusal by name; the draw uniform over its range and whole numbers whole; the exchange's
own observation (minus the channels), rewards and dones bit-identical with a range on the value and signals; each agent's cap following its capital and bounding its position;
the stamp's episode entry and a batch that redraws every episode; a cap of at least one that starts from the configured cap; a resting quote sized to its own agent's room, not another's;
and a run that trains with ranges on every overlay.

Planted bugs, one at a time (measured): 25 of 25 failed the tests, among them the key of each setting and of capital, the open end of an integer range, the cap's rounding and floor, every
parsing check, the key of the episode draw, the base or drawn settings read at the wrong place, the cap not per agent (in the overlay and in the turn), the channels' scaling, order and
presence; three survived at first (the cap's floor, the configured cap, the cap in the turn) and got cases.

## 7f-ii: fee rates, fee tiers and the matching draw

`research.ranges` also takes `maker_fee_bps`, `taker_fee_bps`, `fee_tier_spread` and `pro_rata_prob`.

- **Fees.** An episode's maker and taker rate are the drawn ones (the env config's if not ranged). Each agent's own rate is that times its **tier**, `1 + uniform(-1, 1) x
  fee_tier_spread` (spread 0, the default, gives everyone the same fee). At each reset the agents' accounts get those rates (`episode.rate_units`: basis points with the
  ledger's four decimals); the exchange already charged a fee by account, so nothing else changed. The fee channels of the episode block show the agent's tiered fee.
- **Matching.** With a `pro_rata_prob` range the episode matches pro-rata with that drawn probability and first-in first-out otherwise, per episode (`overlay.matching_rule`
  feeds the rule into the order placement as a traced value: the order book already took it as a value). Without the range the env config's `matching_rule` stands; the
  episode block's matching channel shows whichever applies.
- Batch clearing with a pro-rata range is refused (the batch clearing's rule is static).

Register entry 62.

### How 7f-ii is checked

`test/test_research_fees.py` (and the replay of `test_research_ranges.py`, which now covers the tier and matching draws and their channels): recorded `cda_selfplay` episodes of three agents
under the three-head action with ranges on fees, tiers and the pro-rata chance, **including an episode that matched pro-rata with a crowded book**. The exchange is reset from the research
market's key, draws the same fee rates, tiers and matching, is fed the same actions and arrival order, and reaches the same positions, book and last price after every one of 60 steps, with
cash and fees equal to the research market's accounting; the accounts hold the drawn rates (tier included, to the unit); the same pro-rata episode run first-in first-out *differs* (so the
test does exercise pro-rata); the exchange's own five-head action plays a pro-rata draw exactly as a pro-rata configuration (and not as first-in first-out); without fee ranges the configured rates stay; the rule is the drawn one only when `pro_rata_prob` has a range; batch clearing with it is refused; and a
run trains with every overlay and fee, tier and matching ranges.

Planted bugs, one at a time (measured): 18 of 18 failed the tests (the key of the tier and of the matching draw, the drawn spread and probability, the rate scale, the tier left off either rate, maker and taker swapped, the channels, the rule static or inverted, the accounts' rates not set, batch pro-rata allowed); two survived at first (the configured maker rate when only the taker is ranged, and the rule in the ordinary placement path) and got cases.

## 7f-iii: random seats and sitting out

`envs/research/seats.py`: `SeatsConfig`, `from_config`, `draw_active`, `draw_rate`, `order`. `research.seats = {random_seats, random_seats_min, learning_min, random_order_prob_max,
random_max_size, random_max_offset}`; the three settings after the counts can have per-episode ranges.

- **Seats.** `random_seats` scripted accounts sit after the agents (the exchange's accounts, `n_traders = agents + random seats`), each with a slot in the arrival order beside the agents', so the
  research market's random permutation of all seats is the exchange's. The seats and the agents are one set for the draws of capital, caps and fee tiers.
- **Who takes part.** At each reset a count of each kind is drawn (`random_seats_min`..`random_seats`; `learning_min`..all agents) and which seats they are is drawn by a random ranking (split 8 of the
  reset key). An agent that sits out is **out of the episode from the start**: its observation is zero, it is not reported, it sends no orders and gets no reward; a random seat that sits out sends nothing.
- **A random seat's turn.** With the episode's probability (uniform in `[0, random_order_prob_max]`, split 5 of the reset key) it cancels its resting orders and sends one order: a bid or an ask, a limit or a
  market order, each with equal chance, `1` to `random_max_offset` ticks from the step's reference price and `1` to `random_max_size` contracts, cut to its room under its cap. Its draws come from its own key, one of
  split 5 of the step key split once per seat. The order and the last price it leaves are the research market's.
- **Refused.** Random seats with the exogenous market (both add accounts after the agents) and with batch clearing; a `tick_size` or `episode_len` range (static in the exchange).

Register entry 63.

### How 7f-iii is checked

`test/test_research_seats.py`: recorded `cda_selfplay` episodes of three learning seats and random seats (all taking part; seats sitting out and a lower rate; ranges on the random seats' settings and on capital; ranges on
the cap and fees): the exchange, reset from the research market's key and given the same learning seats' actions, arrival order and step key, has the same active seats and rate, the same caps, and after each of 40 steps the same
positions of **every seat**, the same book and last price, with cash and fees to the research market's accounting; a seat that sits out never trades; the settings' parsing and every refusal; a random seat's action rate, side, kind,
offset and size distributions and its cut to its room; the draw's counts and even choice of seats; a seat that sits out has no observation, report, order, reward or position, with the three-head action and the exchange's own; money is conserved
across agents and random seats; and a run trains with random seats and sitting out.

Planted bugs, one at a time (measured): 31 of 31 failed the tests (the polarity and keys of each draw of a random seat's order, the offset's and the count's open ends, the room's sign and clip, the ranking of seats, the sitting-out flag and its observation, the slot dispatch, the seat key's split, a cancel that always happens, the price's sign, each seat's own cap and rates, the last price a random seat leaves, and every refusal); three survived at first (the ranking of random seats, a seat's own cap, and a symmetric polarity) until the fixtures gained episodes where a random seat sits out and caps differ.

## 7g-i: the instruments that read arrays

`train/instruments.py`, a port of the part of `cda_selfplay/instruments.py` that needs no record of an episode: `stylized_facts` and `facts_in_bands` (kurtosis, volatility clustering, bounce, 10-step absolute autocorrelation and the
imbalance-price correlation, with a dead market giving nan and so failing every band), `probe` (ridge against a shuffled-label baseline, regression or classes), `lean_move`, `pos_gap`, `dormant_share`, `grad_norms`, `fixed_probe_fit`,
`collapse_alarm`, `model_exploitation_alarm`, `census_pass`, `rule_pnl_alarm` and `pnl_by_class`. Numpy on the host: nothing here touches the exchange's step or an agent. The thresholds are `stage0.md`'s provisional ones, now in
`config/tunable_constants.json` -> `jax_instruments` (rule 1), where the research market had literal keyword defaults; each is still a keyword argument. 7g-ii adds what needs the exchange's record: the census itself, the accounting and position alarms, attribution,
`market_facts`, `trade_floor` and the known-truth markets.

### How 7g-i is checked

`test_instruments.py`: `generate_instruments.py` runs `cda_selfplay.instruments` on seeded inputs (heavy-tailed, reverting, clustered, dead, short and flat-imbalance series; regression, noise and class probes with other penalties, shuffle counts and seeds; activations, a
nested gradient tree, latents that are healthy, collapsed and correlated; random and degenerate census arrays and an attribution) and stores inputs and outputs, and the test reproduces every number. By hand: the block statistic's minimum, the bands being open,
dormancy ignoring sign, lean-move and position gap on constructed series, the census pass on a hand-made table. Planted bugs, one at a time (measured): 40 of 40 (the constants of each statistic, the series alignment, the ridge's centring, penalty and standardization,
the probe's floor, baseline, seed and decision rule, the census's cells, slice and sat-out handling, each alarm's direction) failed the tests but two equivalent mutants (a guard on a comparison that is false for nan and infinity anyway, and the boundary of an
already-nan result); five survivors at first got cases.

## 7g-ii: the record of an episode, and known truth

`research.instruments: {}` (it has no settings and needs the `action` overlay) keeps `envs/research/record.Record` in `ResState.rec`: who traded with whom (`flow_q`, `flow_n`), what each seat did as the resting and the aggressing side
(`maker_q`, `spread_cap`, `quoted_q`, `slip`, `two_sided`), position/mispricing sums (`align`, `inv`), the position at each agent's deadline, and the mid, touch imbalance and fills of every step. The counters ride in the research last
price's slot of the order loop, so an agent's turn and a random seat's turn update them as they go and the step closes them after the hidden value moves. They are in price units (ticks times the tick size) and float32, as the research market keeps them.

`train/instruments.py` gains, over a finished episode (`snapshot(cfg, state)` reads one state or a batch into an `Episode`; cash is the NAV at the value less the starting NAV and the position at the value, net of fees): `accounting_residual`, `check_accounting`,
`check_positions`, `attribution`, `census` (six measures and the cell of every seat: maker, informed taker, need-driven executor, other, sat out), `market_facts` and `trade_floor`, with the thresholds in `jax_instruments`.
`train/known_truth.py` has the told-value market of K1: `reset_told` (seat 0 told the value to within 1e-6, no risk or target, taking part even if drawn to sit out; the edit is applied to the research state before the first observation is built, `xh.reset(res_edit=)`),
`told_actions` (the scripted told seat buys past three taker fees below the value, sells past three above, else holds the grid point nearest its position; the others act at random), `scripted_episodes` (a batch) and `nav_at_value`. The training check `k1_check` is 7h.

### How 7g-ii is checked

`test_research_record.py`: six recorded `cda_selfplay` episodes (three learning seats, random seats, seats sitting out, ranges on capital, fees, caps and the random seats' settings; need on; the value moving) are replayed in the exchange from the research market's reset key
with its actions, arrival orders and step keys; the final record (every field), accounts, instrument outputs (accounting residual, attribution, the census's measures and cells, stylized facts, trade floor, rule-P&L alarm) are the research market's, with a seat in each of the
maker, informed, other and sat-out cells. `test_known_truth.py`: three recorded K1 episodes: the told seat's scripted action is the research market's at every one of 40 states, every seat's position after every step and the final NAV match, the thresholds are hand-checked,
a batch of scripted episodes plays and the told seat earns, and the refusals. Planted bugs, one at a time (measured): 26 of 26 failed the tests (every counter's sign, index and mask in the record, the flags that tell a limit order from a market order, the two-sided share, the deadline and history indices, the instruments' cash, half-life, attribution, trade-floor and cell rules, and each rule of the told script); one survived at first (the told seat staying out when it was drawn to sit out) and got a test.

## 7h-i: the K1 training check

`research.told: {}` (needs `signals`, `need` and `action`) tells seat 0 the hidden value and gives it no need at **every** reset, the automatic ones of a training run included (`exchg_helper.reset_from` applies `envs/research/told.told`); `train/known_truth.reset_told` is the same edit made on demand.
`train/research_ppo.py` lays the research market's PPO settings (`config.json` of `cda_selfplay`, now `jax_research_ppo` in the config) over the trainer's `PPOConfig`: `minibatches` minibatches an epoch of the iteration's samples, a constant
entropy bonus, no KL penalty, the gradient clipped, two tanh layers of 256 for separate policy and value networks. `train/k1.py` builds the K1 market (`env_config`: the overlays and the research market's agents, capital, price, length and fees from `jax_research_ppo.market`),
trains seat 0 with `trainer.init` (one trainable module in seat 0, the random baseline in the others) and `trainer.iteration`, then plays fresh episodes under the greedy and the sampled policy and the scripted told seat on the same reset keys, and applies the research check
(`k1_verdict`: at least `share` of the scripted seat's mean P&L and more than zero by 3 standard errors). `python -m gym_continuousDoubleAuction_jax.train.k1 --iterations 300 --seed 0 --eval-episodes 256 --out k1.json`.

What is **not** shown here: that the trained seat passes. The research market's own loop and this trainer differ in advantage handling, the value loss and the entropy schedule's bookkeeping, so the K1 result needs a GPU run on the author's PC (it takes minutes at the research settings, hundreds of iterations); the tests run the whole path for two iterations.

### How 7h-i is checked

`test_k1.py`: the settings against the research file's values, the market's keys and the refusals, every reset (the automatic ones too) telling seat 0 the value, seat 0 playing the network and the other seats the random baseline, the verdict by hand (the share and the three standard errors at their boundaries, a negative scripted mean, no scripted earnings), and a two-iteration run end to end: seeded and repeatable, greedy play repeatable
and on the scripted seat's reset draws, fees paid. Planted bugs, one at a time (measured): 19 of 19 failed the tests (the verdict's share, standard-error multiple and divisor, the market's fee-free signal and agents, each research PPO setting, the told default at reset and its overlay requirements, which seat plays the network, greedy against sampled, the random baseline's source and the evaluation key); five survived at first and got cases.

## 7h-ii: the Stage 2 runner

`train/stage2.py` is `cda_selfplay/stage2.py` and `scripts/stage2.py` on the Phase 5 rollout and update. The plan (`seeds`, `seeds_required`, the curriculum phases and schedule, `final_eval_episodes`, the criteria's thresholds) is the group
`jax_stage2` of `config/tunable_constants.json` (rule 1), the values of `docs/stage2_plan.json` and `curriculum.json`; `--plan FILE` reads one of the same shape, and the run logs the sha-256 of the plan it used (`plan_digest`, over the canonical JSON,
not over the file's bytes). A phase says what it changes: `market` (env-config keys: the fees) and `research` (overlay settings: phase a's `signal_probs` of `[0.5, 0, 0.5]` is `signals: {signal_p_none: 0.5, signal_p_high: 0.5}`, low taking the rest).

- **The market.** `env_config(phase)` is the research market's settings (`jax_research_ppo.market`) with the overlays `value`, `signals`, `need`, `reward`, `action`, `seats` (the two random seats) and `instruments` (the record), then the phase's changes. The final evaluation sets the random seats' `random_order_prob_max` to 0.
- **Training.** One network plays every learning seat (`init_state` seats module 0 in every agent seat; the trainer itself seats one module per seat). `iterate` is one `rollout.collect` and one `update.update_module` over `shared_batch`: value targets and advantages per seat,
  the advantages standardised once over every reported sample of every seat, the seats' samples flattened together (`minibatches` minibatches of `n_envs x rollout_len x seats` samples, as the research loop). The phases, the streak, the stall rule, the evaluations (`eval_every`, and
  at a phase's last iteration), the keys (`fold_in(PRNGKey(seed), iteration)`; the final evaluation `PRNGKey(1_000_000 + seed)`) and the result's fields are the research runner's.
- **Resuming.** A seed saves a checkpoint at every evaluation and when a phase ends: the parameters and the optimizer's state as flat arrays in an `.npz` and the schedule in a JSON sidecar, no pickle, rebuilt on a fresh `init`'s tree. A finished seed's `result.json` is returned without training.
- **Measures.** `play` runs whole episodes of a batch (greedy or sampled, or the random baseline) with `env.step` and no auto-reset, and reads them as an `Episode` (`snapshot`, which now also carries each agent's signal quality and each seat's maker fee per contract at the opening price). `quick_eval` (the trade floor and
  need-driven completion), `strict_cells` (a maker must capture more per contract than its own maker fee, or it falls to the next cell it qualifies for), `presence` (informed takers among markets with a high-signal seat, executors among markets with a target), `final_measures`, `random_baseline`.
- **The judge.** `seed_criteria` and `judge` are the research functions' text; the thresholds are the plan's.

`python -m gym_continuousDoubleAuction_jax.train.stage2 --out RUN_DIR` (the plan of the config; eight seeds of up to 4,000 iterations each at the research settings is a GPU run on the author's PC; Stage 2 is paused, so nothing was run).

What is **not** shown: that a population passes. The trainer differs from the research loop (register entries 66 and 67), and the tests train for a handful of iterations.

### How 7h-ii is checked

`test_stage2.py` (26 tests): the plan and the curriculum against the research files' values; the plan's refusals and digest; the market each phase builds; the criteria and the verdict against `golden/stage2_judge.json` (32 made-up results on both sides of every threshold, `generate_stage2.py`);
the cells, the presence shares and the batch by hand; the schedule (advance after the streak, a failed evaluation resetting it, stalling, the last phase running its iterations, an evaluation at a phase's end, the evaluation keys and random share) and the checkpoints (an interrupted seed resumes to the same history, parameters and key; a finished seed is not trained again)
with the network and the markets stubbed; one iteration, `play` and a small seed through the real trainer. `test_research_record.py` (two more tests, and the recorded episodes now run with `signals`): on the five recorded `cda_selfplay` episodes, the strict cells, the target metrics, the presence shares and the whole of `final_eval`'s output (the research function run on the recorded final state) are the research market's;
the medians over markets by hand. Planted bugs, one at a time (measured): 37 of 37 failed the tests (the learning target's two comparisons, the streak reset, the advance and stall rules, the phase limits, the evaluation at a phase's end, the evaluation and final keys, the final evaluation's random share, the cost pair, the finished seed's skip, the restored key,
the plan's checks and digest, what a phase changes, each overlay of the market, the judge's comparisons, the shared seating, the batch's mask, flattening and discount, the strict maker rule, the fallback cell, the presence denominators, the target metrics' mask, the position cap, the P&L, the median over markets, the maker fee and the quality in the episode);
six survived at first (the restored key, the judge at a count met exactly, the seating, the fallback's alignment, the executor denominator, the median) and got tests. A first version of the evaluation stepped with the batch step, which resets a finished episode, so every evaluation read a fresh market: the episode-length assertion in the `play` test caught it.
