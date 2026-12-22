# Phase 7: the research layer

Phase 7 of [parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) rebuilds the market of `cda_selfplay` (the one the Stage 1 and Stage 2 results rest on) as
**optional overlays on the JAX exchange**, so that the default behavior stays gym-CDA's and the research market is a configuration of
the same engine. Nothing here is in gym-CDA, so no overlay has a differential test against it: each is checked against `cda_selfplay`
itself.

## What the research market has, and where it lands

| Step | The research feature (`cda_selfplay/market.py`) | Where it hooks into the exchange | State |
| --- | --- | --- | --- |
| 7a | The hidden value: a random walk with jumps and calm/volatile regimes | `envs/research/value.py`, a process beside the exogenous fundamental | **done below** |
| 7b | Signals: each learning seat draws a quality per episode (none, low, high) and sees the value plus fresh noise of that quality | extra channels in the private observation block, behind a layout-version bump when on | not started |
| 7c | Need traits: a quadratic inventory penalty, a target position by a deadline with a shortfall penalty, per-seat capital that sets the position cap | reward terms (`reward_helper`) and per-seat caps in the trader's approval | not started |
| 7d | Settlement at the hidden value (positions settle at the value; P&L plus fees sums to zero) and positions held without escrow | `terminal_value` and the ledger's settlement mode | not started |
| 7e | The three-head action: a target position, a bid offset and an ask offset (cancel, market toward the target, then quote) | an alternative decode in `action_helper` | not started |
| 7f | Per-episode ranges of the settings, fee tiers per seat, a pro-rata draw per episode, random seats and seats sitting out | an `EpisodeParams` draw at reset, and a random-seat policy | not started |
| 7g | The instruments and the known-truth checks (`instruments.py`, `known_truth.py`) | `train/` tools over the exchange's records | not started |
| 7h | The K1 and Stage 2 runners (`stage2.py`, `scripts/`) | on the Phase 5 trainer, with the research market's PPO settings | not started |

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
