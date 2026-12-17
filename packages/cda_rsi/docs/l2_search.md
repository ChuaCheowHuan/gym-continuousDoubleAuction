# The L2 search (population-based training from D9, or from D5)

Huan approved this plan on 2026-12-09 (project guide, "Proposal (9 Dec)"). The L2 loop is RL
only, and it starts from D9. If it finds nothing within its budget, the next step is the same
search started from D5. The code is `cda_rsi/l0/search.py`, with two new gym-CDA extensions:
`rsi_poslimit` (`cda_rsi/l0/poslimit.py`) and `rsi_privileged` (`cda_rsi/l0/privileged.py`).

## Why a search

Five hand-made arms in a row, D6 to D10, failed the gate. Each one changed one knob, and a PC run
took about 5 hours to tell us so. The cloud detectability check (9 Dec) showed that the market type
is visible from the first step: the background market makers quote 2 ticks wide in the dial
markets and are absent in the no-information markets. So the failure is in learning and reward,
not in what the agent can see. A population-based search turns those knobs together, judged by the
gate's own two numbers.

## What a member is

Each member is D9's recipe: the dial market, the regime mix, the step charge, the end-of-episode
charge, and the panel's bots in the no-information markets. Each member has its own point in the
search space, and every member trains under a 50-lot position cap.

| Knob | Range | D9's value |
| --- | --- | --- |
| `method` | `ppo`, `ppo_cbp`, `ppo_discorl` | `ppo` |
| `privileged` (critic sees the fundamental in training only) | on / off | off |
| `lr` | log 1e-5 to 2e-4 | 5e-5 |
| `entropy_coeff` | log 1e-3 to 3e-2 | 0.01 |
| `flatten_coeff` (end charge in no-information markets) | log 0.01 to 0.3 | 0.02 |
| `flatten_window` | 32, 64, 128, 256 steps | 64 |
| `bots_share` (panel bots' share in no-information markets) | 0.4 to 1.0 | 0.8 |
| `no_info_weight` (share of episodes without a fundamental) | 0.2 to 0.6 | 3/7 |

Member 0 is D9 exactly, with the cap. Member 1 is D9 with the privileged critic. The other members
are drawn from the space.

- **`rsi_poslimit`** applies the evaluator's own overlay (`execution/overlay.py`, the one P5c
  scores with) to the trained seats in training: `max_position` 50, every other overlay setting
  neutral. Opponents are not capped. The fitness is scored with the same overlay, so a member
  cannot earn edge from size the cap would remove (D10's lesson).
- **`rsi_privileged`** is an asymmetric actor-critic. In training, the value head also reads five
  features that the policy never sees: whether the market has a fundamental, the gap between
  the fundamental and the mid, the position value, the exposure, and the time left. They enter
  through a zero-initialised linear map, so the member starts as plain D9. The map exists only
  on the learner's module; the policy that plays, and that the evaluator scores, is unchanged.

## One generation

1. **Train** every member `steps_per_gen` (102,400) more env steps, 3 at once. Each member's run
   is a budgeted run in chunks under the watchdog (`learner.budget.train_to_budget`).
2. **Screen**: each member's modules play 2 of each validation cell's 8 episodes through the
   frozen evaluator's episode code, with the cap. This is used for selection only, never as
   evidence.
3. **Full score**: the 2 best by screen are scored on the whole validation split
   (`evaluator.score`, with the cap).
4. **Select**: the bottom third copy a top member's weights (gym-CDA `init_weights_from`) and
   perturb its knobs (x or / 1.2, or redraw with probability 0.1). One member outside the top is
   kept out of replacement (the archive): the one whose trades per episode are furthest from the
   best member's, so the population does not collapse onto one behaviour such as near-passive.

## Fitness

For each module, then averaged over the run's modules:

    fitness = edge - 10 x max(0, -0.01% - no_harm)

Here `edge` and `no_harm` are the evaluator's `edge_score` and `no_harm_score`, and 0.01% is the
panel's `no_harm_margin`. Example: edge +0.06% with no-harm -0.03% gives 0.06 - 10 x 0.02 =
-0.14%. A member that does no harm keeps its edge; a member that loses in the no-information
markets is pushed down hard.

Two optional settings make going flat cost something: a module that trades fewer than
`min_trades` times per episode loses `idle_penalty` (both 0, so off, in S1 and S2).

A member is a **candidate** when two full scores in a row on its lineage have an edge of at least
+0.03% and a no-harm of at least -0.01%. A candidate is not a result. It is replayed from scratch
on fresh seeds and judged by the seed plan at the arms ledger's alpha, then `ledger ready`, then the
sealed test with Huan's OK. (The replay command is not built yet: `search report` writes each
member's lineage, which has everything it needs.)

## Pre-registration

`search plan` writes `plan.json` once: the settings, the space, the start points, the fitness,
the candidate rule, the stop rule, the evaluator digest and the panel version, with a sha256 over
all of them. `search run` refuses to start if the plan in the output folder differs from the
settings it would use. Search S1's plan is
[results/l2_search_s1/plan.json](results/l2_search_s1/plan.json).

Stop rule: the RL-only line ends when its budget of 35-40 PC hours (about 6 searches) is spent,
or after 2 searches in a row where no member beats D9 (member 0) by 0.03% edge at no-harm of at
least -0.01%. The next step after that is the same search started from D5.

## Cost

About 4M env steps an hour with 3 runs at once, and about 4 minutes to score a module. S1 trains
6 members x 10 generations x 102,400 steps (about 6.1M steps, 1.5 hours) and scores 6 screens and
2 full scores a generation (about 3-4 hours). Plan on about 5-6 PC hours per search; S1 took 3 hours.

## Auto-resume

Every run must resume after an interruption (Huan's standing rule, 9 Dec).

- `search_state.json` is written after each member's training and after each score. A restarted
  `search run` skips what is done and carries on from the same generation.
- Each member's training resumes from its last checkpoint (chunk checkpoints every 25
  iterations).
- On the PC, the search runs as a step of the queue runner ([runner.md](runner.md)). The runner
  restarts a step that crashes or stops writing (the watch list covers `search_state.json` and
  each member's training log and progress file), and the logon task `RSI runner` restarts the
  runner after a reboot.

## Runbook (Huan's PC)

The search starts only on Huan's typed go (for example "start S1").

1. In the LF clone (`rsi_src\cda_rsi`): `git pull`, then `pip install -e . --no-deps` (new entry
   points). Check that `cda_cbp` and `cda_discorl` import in the venv; `search run` refuses a
   method whose package is missing.
2. Copy `docs/results/l2_search_s1/` to `rsi_runs\out\l2_s1\` (it holds `plan.json` and
   `queue.json`).
3. `python -m cda_rsi.runner run rsi_runs\out\l2_s1\queue.json`, or register the logon task
   (`scripts\windows\register_task.ps1`) pointing at that queue.
4. Progress: `python -m cda_rsi.l0.search report --out rsi_runs\out\l2_s1` prints each
   generation's fitness, the best member, the candidates and each member's lineage.

Commands:

    python -m cda_rsi.l0.search plan --out OUT [--methods ppo ppo_cbp ppo_discorl] [--set k=v]
    python -m cda_rsi.l0.search run --out OUT [--workers N]
    python -m cda_rsi.l0.search report --out OUT

## Continuing a finished search

A search can start from another search's last generation instead of from D9. Set `start_from` to the
finished search's folder (relative to OUT), and set `start_sha256` to the sha256 of that search's
`search_state.json`. The plan pins both, so the start cannot change after the plan is written.

- Each member starts from the finished search's member with the same id: its knobs and its weights,
  through `init_weights_from`.
- If a member's method is not in the new search's space, it takes the knobs and weights of the best
  allowed member instead, with the knobs perturbed.
- Generation numbers restart at 0, and the report says where the search started.

## Starting from D5

With `base_arm` `"D5"`, members start from D5 instead of D9: the predictor clone's weights (through
`init_weights_from`), D5's parts and its gentle step (lr 2e-5, entropy 0.003), and `rsi_anchor`, a
KL pull towards the clone in the dial markets only. Two knobs join the space: `anchor_coeff` (the
KL weight, log-uniform 0.02-2, D5's own 0.2 at the start) and `bots_share` (0-1; D5 trained against
the league only, so its start is 0). D5 is the only arm with a real edge at normal size (+0.09%),
and it fails no-harm, so the search tunes what D5 never did.

- **The clone is pinned.** `warm_module` names the clone's folder (relative to OUT).
  `warm_digest` pins its sha256 (`dir_digest`: every file's relative path and sha256). A plan written
  away from the clone's machine leaves `warm_digest` empty: the first start pins it in
  `search_state.json`, the report prints it, and a resume refuses a clone that changed.
- **The anchor goes off.** From `anchor_off_gen` on, every member trains without `rsi_anchor`.
  Each member starts a new run from its own last checkpoint (a run's config is fixed when it
  starts), and copies made after that inherit the anchor-free run.
- **Only anchor-free generations count.** A candidate needs both of its full scores from
  generations trained with the anchor off. This is checked in two places: the run's
  `train_overrides.json` must not enable or configure `rsi_anchor`, and no row of the run's
  `progress.jsonl` may hold an `rsi_anchor` metric (with at least one row present). The report's
  Anchor column shows the weight each generation trained with.
- **A from-scratch twin.** `paired_with` names the other search of a pre-registered pair. The twin
  starts from D9, with the same settings, seed, methods, fitness and generations, and no clone. A
  D5 candidate shows the clone's head start was needed only if the twin makes none.

The weights still begin as the clone's: an anchor-free candidate has learned on its own from there,
not from nothing. That is why the twin runs too.

## Results

### S1 (9 Dec 2026, Huan's PC): no candidate

S1 ran all 10 generations in 3 h 03 min, on one runner start with no restarts. The report is
[results/l2_search_s1/report.md](results/l2_search_s1/report.md), verbatim. The copy on the PC has
CRLF line endings and sha256 d631dc3e; `search_state.json` there has sha256 fa5b234e.

- **No candidate.** No lineage had two qualifying full scores in a row. On the stop rule, this is
  miss 1 of 2.
- **Best full score.** Generation 8, member 2: PPO+CBP with the privileged critic, lr 3.5e-5,
  end charge 0.014 over 32 steps, bots' share 1.0. Its edge was +0.014% and its no-harm -0.006%,
  so it passed no-harm but was short of the +0.03% edge bar.
- **Best fitness by generation:**

  | Gen | Best fitness |
  | --- | --- |
  | 0 | -0.90% |
  | 1 | -0.52% |
  | 2 | -0.24% |
  | 3 | -0.22% |
  | 4 | -0.10% |
  | 5 | -0.29% |
  | 6 | -0.10% |
  | 7 | -0.05% |
  | 8 | +0.004% (screen) |
  | 9 | -0.07% |

- **The population moved to PPO+CBP.** It held 4 of the 6 members at the end. Trades per episode fell
  from about 230 to about 50. Every full no-harm score stayed negative.
- **Next (Huan's choice, 9 Dec):** S2 continues S1's final population for 10 more generations,
  with PPO and PPO+CBP only. The plan is [results/l2_search_s2/plan.json](results/l2_search_s2/plan.json).
  Member 3 ended S1 on PPO+DiscoRL, so it starts from the best other member.

### S2 (9-10 Dec 2026, Huan's PC): no candidate, and the population stopped trading

S2 continued S1's final population for 10 generations with PPO and PPO+CBP. It was interrupted twice and resumed both times:
- a PC crash a minute after the start (0x13A), after which the runner's task was fixed to run without a window and to relaunch every 10 minutes;
- a manual restart plus a Windows Update at generation 5, after which it resumed from the last checkpoints when the PC came back.

The report is [results/l2_search_s2/report.md](results/l2_search_s2/report.md), transcribed from the PC's paste with all 60 rows and 18 copy lines. The file on the PC is 8,837 bytes with sha256 ca510f8e; this copy is 8,744 bytes, a difference that was not traced. `search_state.json` on the PC has sha256 9e23affc.

- **No candidate.** On the stop rule this is **miss 2 of 2**: no member beat D9 by 0.03% edge while staying inside the no-harm limit, in two searches in a row. The RL-only line ends here, after about 9 of its 35-40 PC hours.
- **The best full edge was +0.028%** (generation 2, PPO with the privileged critic), but its no-harm was -0.022%. Every full score with edge above +0.02% had no-harm between -0.017% and -0.031%.
- **The population collapsed to not trading.** Trades per episode fell from 34-59 at the start to 0.5-1 from generation 7. With that, full no-harm turned slightly positive (up to +0.004%) and edge went to about 0.
  - Under this fitness, going flat is the cheapest way out of the no-harm penalty. Only the archive member, slot 0, kept trading (80-165 trades per episode), and its no-harm was -0.12% to -0.24%.
  - The archive kept a member that was different but much worse, so it did not keep useful diversity.

**What S1 and S2 say together:** RL from D9's recipe finds a small edge, about +0.02-0.03%, only together with a small leak in the no-information markets, about -0.02%. Selecting against the leak removes the edge with it: the policy does not separate "trade in dial markets" from "trade in quiet markets", although the market type is visible (step 1 check).

### S3 plan (10 Dec 2026, Huan's choice: one more RL-only search with a new fitness)

The candidate rule and the gate are unchanged: edge of at least +0.03% and no-harm of at least -0.01%, two full scores in a row. Only the fitness that steers selection changes, so that a member with a little edge and a little leak ranks above a flat one:

- **penalty 2** (was 10). S2's best, edge +0.028% with no-harm -0.022%, now scores +0.0284 - 2 x 0.0118 = **+0.005%** (it scored -0.09%);
- **min_trades 5, idle_penalty 0.05%**. A member at about 1 trade per episode scores **-0.05%** (it scored about 0);
- **archive 0**. In S2 the archive slot kept a member at -0.12% to -0.24% no-harm for all 10 generations;
- **start from S1's final population** (the members still traded there; S2's had gone flat), with PPO and PPO+CBP and base seed 20261211.

The plan is [results/l2_search_s3/plan.json](results/l2_search_s3/plan.json), and the queue sits beside it. Out folder on the PC: `rsi_runs\out\l2_s3`.

### S3 (10 Dec 2026, Huan's PC): no candidate; no-harm and edge never held together

S3 ran all 10 generations in 3 h 58 min on one runner start, with no PC crash. One member's checkpoint rename hit a Windows file lock, and the trainer's watchdog resumed it from the checkpoint before, losing about 25 iterations.

The report is [results/l2_search_s3/report.md](results/l2_search_s3/report.md), transcribed from the PC's paste with all 60 rows and 18 copy lines. The file on the PC is 8,728 bytes with sha256 d94db3e7; this copy is 8,635 bytes. As with S2's, the copy is 93 bytes short, a difference that was not traced. `search_state.json` on the PC has sha256 0b6e124f.

- **No candidate:** the third RL-only miss in a row (S1, S2, S3).
- **The new fitness stopped the collapse.** The full-scored members kept 11-46 trades per episode, against about 1 in S2, and the population moved from PPO+CBP to plain PPO.
- **No-harm passed late, without the edge.** Four full scores passed no-harm: generation 4 member 0 at -0.009%, generation 5 member 5 at -0.008%, and generation 9 members 1 and 3 at -0.006% and -0.008%. Their edge was only +0.015% to +0.020%, about half the bar.
- **The best full edge failed no-harm.** It was +0.028% (generation 2), with no-harm -0.027%.
- **The trade-off held for all 10 generations:** the trading that earns in the dial markets also loses in the quiet ones.

**What three searches say:** with D9's recipe, PPO finds about +0.02-0.03% edge, and a policy that keeps it also leaks about 0.02% where there is no information. Neither a harsh penalty (S1, S2) nor a gentle one with an idle charge (S3) separated the two behaviours. The edge found is also far below what a public-feature predictor earns in the same market, about +0.10%.

### S4 plan (10 Dec 2026, Huan's choice: the D5-start search, with the anchor off and a twin)

Huan chose the D5-start search after S3, and asked for a strict check that the anchor reached zero
and a from-scratch run to compare with. Two plans, run one after the other on the PC:

- **S4** ([results/l2_search_s4/plan.json](results/l2_search_s4/plan.json), sha256 e15cd66b): from
  D5, the clone `../p_20261206/l0/D2/clone/module` (D5's own warm module: D2's cloned predictor,
  three files, as D5's `arm.json` and `train_overrides.json` on the PC name it), pinned in the plan
  by digest c3714e57, computed on the PC. The anchor is off from generation 5, so generations 5-9 can make a
  candidate.
- **S4c** ([results/l2_search_s4c/plan.json](results/l2_search_s4c/plan.json), sha256 35737019):
  the twin, from D9.
- **Both:** PPO and PPO+CBP, population 6, 10 generations of 102,400 steps, penalty 2, min_trades 5,
  idle_penalty 0.05%, no archive, base seed 20261212, the 50-lot cap. The candidate rule's bar is
  unchanged (+0.03% edge, no-harm at least -0.01%, two full scores in a row).
- **Cost:** about 4 PC hours each, so about 8 of the 22-27 PC hours left in the budget (S1-S3 used about 13).

Out folders on the PC: `rsi_runs\out\l2_s4` and `rsi_runs\out\l2_s4c`; the queues sit beside the
plans.

### S4 and S4c (10 Dec 2026, Huan's PC): no candidate; the clone did not help once its anchor was off

Neither search made a candidate. The reports are [results/l2_search_s4/report.md](results/l2_search_s4/report.md) and [results/l2_search_s4c/report.md](results/l2_search_s4c/report.md), transcribed from the PC's pastes. The PC writes Windows line endings: with them restored, each copy's sha256 matches the PC file exactly (S4 7f0a2434, 9,286 bytes; S4c edea85f8, 8,640 bytes). That also explains the 93 bytes S2 and S3's copies were short: one carriage return per line. `search_state.json` on the PC: S4 6b97565f, S4c 90f50497.

**S4 (from D5's clone):**
- **Anchor on (generations 0-4):** every full score had +0.051% to +0.062% edge, the highest of any search, with no-harm -0.041% to -0.069% at 65-79 trades per episode.
- **Anchor off (generations 5-9):** the edge was gone within two generations. Generation 5's best full edge was +0.043% (no-harm -0.051%). From generation 6 the population traded 4-13 times per episode, with +0.001% to +0.018% edge and no-harm about -0.01%.

**S4c (the twin, from D9):**
- It started far worse: 89-272 trades per episode, edge -0.06% to +0.005%, no-harm -0.07% to -0.20%.
- It improved steadily, down to 17-30 trades per episode by generations 7-9.
- Its late full scores were the closest any search has come: generation 8 member 1 +0.0292% edge with no-harm -0.0041% (0.0008% short of the bar); generation 8 member 0 +0.0288% / -0.0114%; generation 9 members 0 and 1 +0.0249% / -0.0055% and +0.0269% / -0.0095%.
- The one full score at or above +0.03% edge (generation 6 member 2, +0.0308%) failed no-harm at -0.0278%.

**The pair, read by its pre-registered rule:** S4 made no anchor-free candidate, so the rule's question (was the clone's head start needed?) does not arise. Without the rule, S4c ended ahead of S4's anchor-free generations. Two caveats: the twins share settings and seed, but members 2-5 were drawn differently, because S4 draws one more knob (`anchor_coeff`); and in-search scores carry the winner's curse.

**Runs:** S4 took 3 h 54 min; its search process crashed once on a race in the state write, and the runner resumed it (fixed in cda_rsi PR 92). S4c took 5 h 26 min, including a 1 h 40 min stop: a trainer crashed natively and left a lock that gym-CDA's Windows liveness check could not clear (gym-CDA #414, fixed in PR 415). The PC now clears stale locks before each start, and a second task restarts a runner that is marked running but is not. The test split was not unsealed.

### Inside the PPO networks (13 Dec 2026, Huan's PC, read-only)

Huan asked whether broken weights explained the RL failures. The PC session inspected S4c
generation 8 member 1, a collapsed S2 member, D9 (seed 0, `policy_0`, iteration 392) and D10
(seed 2, iteration 489), with D5 as the reference; nothing was trained or changed. Notes:
[weights_inspect_20261213/summary.md](results/weights_inspect_20261213/summary.md) (the scripts
and outputs stay on the PC in `rsi_runs\out\weights_inspect`).

- **The weights are healthy:** no NaN or inf, largest |w| 0.32, norms moved 32% to 102% from
  initialisation, no dead units, at most 0.4% saturated, no rank collapse.
- **The signal gets in, and D9 learned part of it.** A ridge probe on the second hidden layer
  predicts the next move as well as the raw observation (R² about 0.25). The raw buy-minus-sell
  logits correlate with the next move at +0.42 (D5), +0.25 (D9), +0.14 (S4c), +0.09 (S2) and
  about 0 (D10). In D9's actions a constant lean to buying (P(buy) 0.73, P(sell) 0.04) cuts that
  to +0.08.
- **Two failure modes:** never trading (S2 passes 99.9% of steps; all 12 of S4's modules about
  100%) and betting one way (D10 buys on 92% of steps, about 1,200 lots; 4 of S4c's 12 modules
  lean to buying, several S3 modules never sell).
- **Setup problems:** the position enters the observation as tanh(pos / 1500), so 20 lots read
  0.013; the logged entropy (7.36) is summed over the action heads and hid S2's collapse; the
  value head explains about 5% of the variance of fresh returns (0.74 to 0.97 in training logs),
  since settlement dominates the reward; no observation normalisation, and 77 to 96 of the 281
  features are constant.

Suggested for the next RL arm (not built): buy/sell mirror symmetry, a smaller action set such as
a target position, a position scale of about 50 to 100, and per-iteration logs of the trade
head's entropy, P(buy), P(sell) and the logit-to-move correlation, stopping early if that stays
below 0.1.

## Known weaknesses

The guide lists them in full. In short: the in-search scores suffer from the winner's curse
(about +0.04% at 1.3 standard errors), so only a fresh-seed replay counts; a population of 6 is
small; D9 itself has almost no edge; and the market-type tell (the background market makers'
spread) is a simulator artefact that may not transfer.
