# Stage 1: can PPO from scratch learn to trade on the hidden value?

Phase A and the first stage of Phase B of the pure-RL roadmap (design review §11,
2026-12-13). Huan chose to build them on 2026-12-13 ("Build them"): write and test the code, then
ask before anything runs on his PC. Code: `cda_rsi/stage1.py` and five gym-CDA extensions in
`cda_rsi/l0/`. Plan: [results/stage1_20261213/plan.json](results/stage1_20261213/plan.json)
(sha256 `8015a989…`, evaluator `a3113ee5`, panel version 6). **Nothing has run on the PC yet.**

## Why this stage

Every L0 arm so far collapsed to about one trade an episode in the panel's markets. The design
review traced that to four things the agent could not get past: a reward that pays a good trade
only at the end of the episode, inside noise; an action space of 9 categories × 5 slots × 10
prices × 3 offsets where almost every draw is a loss; a position input squashed by
`tanh(net / 1500)` so a 50-lot position reads 0.03; and nothing that says a mirrored market should
get the mirrored action. Stage 1 fixes the four and tries the easiest market that still has a
hidden value. If PPO cannot learn here, climbing the curriculum is pointless.

## The market

The panel's dial market (`arms.training_market`: the fundamental moves 2 ticks a step, jumps 16
ticks, settlement at the fundamental) with the informed traders **16 steps late** instead of 4,
so a mispricing lasts four times as long. The protocol's order sizes and 16-print tape. The two
trained seats trade against the env's background traders (market makers, noise traders, the
informed trader); the two other seats are `idle`, through an `rsi_curriculum` state with one
regime and one opponent. In this market a seat that reads the fundamental (oracle) earns about
+0.53% an episode (reward check, 32 episodes), against +0.22% at lag 4.

## Phase A: the add-ons

Each is a gym-CDA extension (entry point under `gym_cda.extensions`), so the evaluator is
unchanged and not re-frozen.

| Extension | Kind | What it does |
|---|---|---|
| `rsi_fundreward` | env wrapper | Reward on every step: the change in the seat's NAV with its position valued at the expected settlement value, less the ramped order charge. Writes one row per trained seat per episode to `episodes/` |
| `rsi_takeonly` | module mixin | Closes every category but pass, market buy and market sell |
| `rsi_posscale` | module mixin | Adds the position in lots (`1500·atanh(x) / 50`, clipped to ±4) and the time left as inputs to `pi` and `vf`, through zero-initialised maps |
| `rsi_mirror` | learner mixin | A loss term (weight 0.1): the policy on the mirrored observation should match the policy with buy and sell swapped |
| `rsi_headlog` | learner mixin | Logs, per module and iteration: category entropy, P(pass/buy/sell), how far the buy-minus-sell lean correlates with the mid's move 16 steps later (`lean_move`) and with the mispricing (`lean_gap`), and position against mispricing (`pos_gap`). Changes nothing |

**The order charge**, as Huan chose (2026-12-13): full weight 5e-6 of starting NAV per order
(about half a one-tick spread on a 5-lot order). Training starts at a quarter of it and it rises
to full as the trained seats' average return at the fundamental reaches +0.03% an episode
(an EMA over episodes, 0.05 weight on the newest). Each env runner keeps its own average, and it
starts again at a quarter after a restart. In `S1`, gym-CDA's own charges (order, trade,
drawdown, passive bonus, dead action) are 0 and the loss multiplier 1.

## Arms

- `S1`: all five add-ons.
- `S1c`, the control: the same market, seats and log, with the reward the D arms trained on
  (gym-CDA's mark-to-market reward and default charges, settlement at the end); `rsi_fundreward`
  only logs and `rsi_headlog` only reads. It tests Phase A as a bundle; it does not say which
  fix mattered.

Both: 1M env steps per seed, seeds 0-2, `small_orders`, `trade_tape`, `long_explore`.

## The rules (pre-registered)

**Reward check**, before any training: in stage 1's market against three idle seats, 32
episodes per seat. Each episode's summed training reward (full charge) must equal the seat's
return at settlement less the charge, within 1e-9; oracle must out-earn idle, and idle a
random seat, each paired by episode seed with one-sided p < 0.05. `train` refuses to start
until it has passed.

**Stop rule**, every 100k steps from 300k: a seed whose trained seats averaged under 2 trades an
episode over their last 50 episodes while the category entropy is under 0.05 nats has
collapsed and stops.

**Pass rule**, per `S1` seed, all four:

1. `lean_move` ≥ 0.2 (mean of the two modules over the last 5 iterations);
2. position follows the mispricing: per-episode corr(position, gap) ≥ 0.2, mean over the last
   100 trained-seat episodes;
3. ≥ 10 trades an episode in the evaluation;
4. an edge over passing: in 64 evaluation episodes per module (final checkpoint, both modules,
   against three idle seats, sampled actions, seeds from 20261213) the mean return at settlement
   is above 0, an idle seat's exactly, with one-sided p < 0.05.

Stage 1 passes if 2 of 3 seeds pass. `S1c` is reported beside it.

## Decision log

- **2026-12-13, the target-position action is a stand-in.** The roadmap's "target position"
  action (the agent names the position it wants) would change the action space the evaluator
  reads, which is a re-freeze. `rsi_takeonly` gets most of the same effect inside the module:
  three choices instead of thousands, every one of which moves the position. The real
  target-position action waits until stage 1 shows whether this is enough.
- **2026-12-13, the predictor is information only in the reward check.** The design review's
  check ranked oracle > predictor > idle > random. Against three idle seats the predictor
  (`model_c1`, fitted against the panel's opponents and noise seats) loses money at lag 16
  (-0.04% at threshold 2) and also at the panel's lag 4 (-0.09%; -0.02% at threshold 4; 32
  episodes each, standard error about 0.06%). That is the model not transferring to a market with
  no other seats trading, not the reward: the reward's sums matched to 1e-18. The check now ranks
  oracle > idle > random with significance and reports the predictor.
- **2026-12-13, the reward check caught a bug.** gym-CDA zeroes an account's step counters before
  `step` returns, so `rsi_fundreward` first read 0 orders on every step and charged nothing. It
  now reads `order_step_placed` and `num_trades_step` from the step's info. A test plays an oracle
  and a random seat and checks the charge sees their orders.
- **2026-12-13, the mirror is approximate in one place.** `log_mid` (the log mid less the centre of
  the price range) is negated, which reflects the price level about the range's centre rather
  than the current mid. Everything else (book sides, tape signs, own orders, the action mask) is
  an exact swap, and a test checks the reflection is its own inverse.
- **2026-12-13, single regime, idle opponents.** "Background traders only" as the roadmap says:
  the trained seats meet each other and the env's flow, nothing scripted that could be exploited.

## Cloud smoke run (2026-12-13)

Two iterations (4,096 steps) of each arm, seed 0, 4 cores: both start, resume from the
checkpoint with `--restore --iters-is-delta`, write `progress.jsonl` with the head log and the
mirror term (`rsi_mirror_kl` about 0.002 at the start), write `episodes/`, evaluate (the
evaluator's module seat loads `ExtCDAPPOTorchRLModule` with both mixins) and report. Category
entropy at the start is ln 3 (1.098) under `S1`, as the three open categories predict.
Iterations took 7.0 s under `S1` and 6.1 s under `S1c`: the mirror's extra forward pass costs
about 15%. The smoke numbers mean nothing as results; the evaluation ran 4 episodes.

## Cost

On the PC (Ryzen 5 7500F, three seeds at once, about 45 min per 1M-step seed in earlier L0 runs):
`S1` about 52 min, `S1c` about 45 min, evaluation (768 episodes, 6 workers) about 15 min, the
reward check about a minute. **About 2 hours** in all, less if `S1` seeds stop early.

## Runbook (Huan's PC)

Starts only on Huan's typed go, through Remote Control.

1. In the clone: `git pull`, then `pip install -e . --no-deps` (five new entry points).
2. Copy `docs/results/stage1_20261213/` to `rsi_runs\out\stage1\` (it holds `plan.json` and
   `queue.json`).
3. `python -m cda_rsi.runner run rsi_runs\out\stage1\queue.json` (or the logon task pointing at
   that queue). It runs the reward check, `S1`, `S1c`, the evaluation and the report, and picks
   up where it stopped after a restart.
4. Progress: `python -m cda_rsi.stage1 report --out rsi_runs\out\stage1` at any time; the
   per-seed `status.json` says `completed` or `collapsed`.
5. When it ends: judge and record with the rsi-judge-and-record skill; the result goes in a new
   section below, never over this page.

Commands:

    python -m cda_rsi.stage1 plan --out OUT
    python -m cda_rsi.stage1 reward-check --out OUT [--episodes 32] [--workers 4]
    python -m cda_rsi.stage1 train --out OUT --arm S1|S1c [--seeds 0 1 2] [--parallel 3]
    python -m cda_rsi.stage1 evaluate --out OUT [--episodes 64] [--workers 4]
    python -m cda_rsi.stage1 report --out OUT

`train` with `--steps` or `--chunk` other than the plan's prints that it is a smoke run.

## Results

Run on Huan's PC, 2026-12-13, 07:53 to 10:23 UTC (2 h 30 min), one runner start with no
queue restart. Three seeds (S1 seeds 0, 2 and S1c seed 2) each hit a Windows file lock on a
checkpoint once and resumed by themselves. Report: [report.md](results/stage1_20261213/report.md).

**Stage 1 did not pass.** S1 passed 0 of 3 seeds (2 needed); S1c passed 0 of 3. The reward
check passed (oracle > idle p 5.9e-7, idle > random p 5.5e-8), as in the cloud.

| Arm | Seed | Steps | Entropy | Lean-move | Pos-gap | Eval trades | Eval return | p | Train return | Ramp |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 0 | 1,077,248 | 0.812 | **0.242** | 0.001 | 417.2 | -0.0194% | 0.524 | +0.841% | 0.81 |
| S1 | 1 | 1,003,520 | 0.937 | **0.273** | -0.015 | 358.8 | -0.0016% | 0.504 | +0.113% | 0.72 |
| S1 | 2 | 1,003,520 | 0.921 | **0.221** | 0.036 | 350.5 | -0.0906% | 0.794 | +0.076% | 0.52 |
| S1c | 0 | 1,003,520 | 0.653 | -0.075 | 0.060 | 20.9 | -0.0135% | 0.915 | -0.005% | 0.26 |
| S1c | 1 | 1,003,520 | 0.461 | 0.052 | 0.099 | 24.6 | -0.0063% | 0.653 | +0.004% | 0.30 |
| S1c | 2 | 1,019,904 | 0.945 | -0.028 | 0.063 | 46.0 | -0.0389% | 0.869 | +0.096% | 0.63 |

Train return is `train_fund_return`, the mean settled return of the last 100 episode rows
(50 episodes, both trained seats). Ramp is the mean order-charge level over the same rows.

**What it shows.**

- The Phase A fixes did what they were for: S1 no longer collapses to passing (350-420 trades an
  episode, entropy about 0.9) and it leans the way the mid moves next (lean-move 0.22-0.27, bar
  0.2). The control, with the D arms' reward and action set, does neither.
- The lean is real, not the agent's own price impact: an uninformed taker that holds a random
  lean (cloud, 24 episodes, stage 1's market, 3 idle seats) scores lean-move -0.03 and loses
  0.33% over 283 trades. S1 makes more trades and ends near 0, so its short-term skill about
  pays its spread.
- It does not hold the position the mispricing calls for (pos-gap about 0, bar 0.2). The PC
  report has S1 seed 0 ending evaluation episodes about 1,000 lots short on average, so
  position size swamps a small edge.
- Training and evaluation measure the same thing: both are the settled return with no order
  charge, both sample actions, both use the 512-step stage 1 market. The differences are the
  sample (50 training episodes against 128 evaluation episodes per seed) and the seats (training
  always has both trained modules in the market; evaluation puts one module alone, in seat 0,
  with 3 idle seats).
- The training return is probably carried by a few large episodes (inference, not checked): a
  steady +0.84% would hold the ramp at 1.0 within one episode of each restart, and it averaged
  0.81. Each 100k-step chunk restart sets the ramp back to a quarter, which also pulls the
  average down, but only for a few episodes per chunk.

**Open checks.** (1) A read-only read of the episode logs on the PC: median, mean without the
top 5 and maximum position over the last 100 rows, to confirm or rule out the large-episode
reading. (2) If that does not explain the gap, evaluate both modules together with 2 idle seats,
as they trained (about 3 minutes on the PC). (3) A position limit or position charge, so the
agent has to trade in and out rather than pile up one side (a new arm, pre-registered first).

Not in the ledger yet: `ledger add` needs the PC's report files.
