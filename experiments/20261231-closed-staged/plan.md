# Can agents learn to trade by playing each other in growing groups?

## Question

One learner first plays one random trader. After that only learners play, in groups that double: 2, 4, 8, 16. Does one learner
come to beat the others at each size, and does it keep getting better?

**Hypothesis:** at each stage one learner beats the rest, still beats random traders, and beats itself as it was when the stage
began.

This comes before `20261227-serious-training` (8 agents from scratch, `realistic` market), which stays as it is.

**Choose a plan before training.** The original protocol below is Plan A. [Plan B](#plan-b) compares three
Stage 1 configurations and requires gains to survive liquidation. Record the choice in the manifest.
Both plans need the owner's approval before each stage.

## Stages

| Stage | Agents | Who trains and plays | Learners start from |
|---|---|---|---|
| 1 | 2 | 1 learner, 1 random | nothing (new network) |
| 2 | 2 | 2 learners | two copies of the stage 1 learner |
| 3 | 4 | 4 learners | two copies of each stage 2 learner |
| 4 | 8 | 8 learners | two copies of each stage 3 learner |
| 5 | 16 | 16 learners | two copies of each stage 4 learner |

- **No random trader trains with the learners after stage 1.** Random traders are used again only in test matches.
- **16 agents is the most.** The plan ends there.
- **Four seeds (0 to 3) at every stage.** Each seed goes through the stages on its own; the four never mix.
- **A stage starts only if the one before it is a PASS** and the owner agrees.
- Copies start equal and separate because each is updated on its own trades. All learners are carried on, not only the winner, so
  that a group does not become one strategy repeated.
- Only the network's weights move on. The optimizer and the exploration schedule start again at each stage.

## Champions replace learners that fall behind

A seed's **champion** is the best learner it has had so far in the stage. Champions never take a seat in training: they are a
store of good weights. At iterations 50, 100 and 150:

1. **Pick.** The learners play a match against each other. The one with the highest mean NAV change is the candidate (at stage 1,
   the only learner).
2. **Crown.** The first candidate becomes the champion. Later ones must beat the champion: half the seats each, and a 95% interval
   of the difference wholly above 0.
3. **Replace.** Each learner plays the champion in the same way. One that loses, with the interval wholly below 0, takes the
   champion's weights and trains on with a new optimizer. At most a quarter of the learners, and at least one, is replaced at a time,
   the biggest losers first.

- The limit of a quarter keeps the group from becoming copies of one agent.
- Nothing is replaced after iteration 150, so the last 50 iterations train the learners that the pass bar judges.
- These matches are 128 episodes each, on episode seeds used nowhere else. Every crowning and replacement is logged.
- The league's own promotion is switched off with `std_dev_multiplier` 4 (16 seats allow at most 3.87). It exists to fill
  opponent seats, and here every seat is a learner.

## Settings

The same at every stage, except for stage 5 (below). Values not listed stay at `config/train_config.json`.

| Setting | Value | Default | Why |
|---|---|---|---|
| market preset | `closed` | `closed` | the owner |
| `matching_rule`, `step_clearing` | `fifo`, `sequential` | same | the owner |
| `liquidation`, `initial_margin`, `market_variety` | `market_adl`, 1.0, `{}` | same | the owner |
| `terminal_valuation` | `mark` | `liquidation` | the owner: the last step values holdings at the midpoint, like every other step |
| `taker_fee_bps`, `maker_fee_bps` | 2, 0 | 0, 0 | fees on: the owner; the size is judgement |
| `position_limit` | 2,000 | 0 (off) | on: the owner; 10% to 20% of starting cash at the opening prices below |
| `max_resting_orders` | 4 | 0 (off) | the owner; an agent can aim at 4 of its own orders a side, and 16 x 4 fills the 64 slots exactly |
| `initial_price_min`, `initial_price_max`, `init_cash` | 10,000, 20,000, 200,000,000 | 10, 100, 1,000,000 | prices: the owner; the cash keeps `position_limit` at 10% to 20% of it |
| `order_penalty`, `trade_penalty`, `passive_bonus` | 0.00001, 0.00002, 0.00002 | same | the owner: keep the defaults (risk below) |
| `max_step` | 4,096 | 4,096 | long episodes: the owner |
| `gamma` | 0.99976 | 0.999 | the last reward has about 37% weight in the full discounted return from step one |
| `lambda_` | 0.99 | 0.95 | within a 64-step rollout, the last TD error has 52% weight in the first advantage (4% at 0.95). GAE stops at the boundary and bootstraps from the critic for continuing episodes |
| `num_envs` | 4,096 | 64 | the fastest size measured (8 agents, `realistic`); 8,192 was slower |
| `num_episodes_per_iter` | 64 | 4 | 262,144 steps an iteration, 64 from each market |
| `num_epochs`, `minibatch_size` | 4, 128 | same | each learner learns from its own 262,144 steps an iteration, 4 times, 128 at a time: 8,192 updates |
| `num_iters` | 200 | 16 | 52.4 million steps, 12,800 episodes a seed and stage |
| `entropy_decay_iters` | 150 | 16 | exploration fades over three quarters of the stage |
| `chkpt_freq`, `chkpt_keep` | 25, 0 (keep all) | 2, 3 | the learning curve needs the saves |

**Stage 5** does not fit in memory at this size. It uses 2,048 markets, 32 episodes an iteration and 400 iterations, which is the same
number of steps, episodes and updates. Every iteration number in this plan, `entropy_decay_iters` and `chkpt_freq` double for it.

**The midpoint** is halfway between the best bid and the best ask of the final book. If either side is empty there is no
midpoint, and the code uses the last traded price.

## What was measured first

On 2026-12-31 at commit `aae4561`, with fees, `position_limit` 2,000 and `gamma` as above, but `lambda_` at its default 0.95. All of it
is exploratory: one or two seeds, short runs.

**The opening price, and price pushing.** One learner against one random trader, 0.39 million steps, midpoint at the
last step, 32 episodes scored, one seed each:

| Opening price | Small penalties | Learner's NAV change | Final over opening price, median |
|---|---|---|---|
| 1,000 to 2,000 | on | +10.2% | **0.006** |
| 1,000 to 2,000 | off | +11.1% | **0.002** |
| 10,000 to 20,000 | on | -0.21% | 0.986 |
| 10,000 to 20,000 | off | -0.30% | 0.982 |

At 1,000 to 2,000 the learner went short and the price fell to almost nothing: its gain is price pushing. At 10 to 100 the price ran
away even with nobody trained. At 10,000 to 20,000 a push of the same number of ticks is worth about a tenth as much, but longer
training may still find it. **No run has yet shown learning at these prices.**

**The small penalties.** A script that quotes both sides against one random trader, midpoint, 16 markets of 2,048 steps:

| Lowest opening price, starting cash | Real NAV change | Reward it is paid |
|---|---|---|
| 10, 200,000 | +31.5% | +30.9% |
| 1,000, 20 million | +0.31% | -0.22% |
| 10,000, 200 million | +0.03% | **-0.50%** |

`order_penalty`, `trade_penalty` and `passive_bonus` are fixed fractions of starting cash. At these prices the penalties are larger than
an honest profit, so the reward says that doing nothing is best. In the short training runs, one seed each, switching them off made no
clear difference.

**Midpoint against final book.** Scripts at opening prices of 1,000 to 2,000, 4,096 steps, reward in % of starting NAV: only buying
scored -0.10 at the midpoint and -6.5 at the final book. With the midpoint, holding what nobody would buy costs almost nothing.

**Size and speed** at the full size of an iteration, no order dropped, NAV audit exact:

| Agents, learners | Markets | Steps an iteration | Fits | Seconds an iteration |
|---|---|---|---|---|
| 2, 1 | 4,096 | 262,144 | yes | 4.8 |
| 2, 2 | 4,096 | 262,144 | yes | 6.9 |
| 4, 4 | 4,096 | 262,144 | yes | 14 |
| 8, 8 | 4,096 | 262,144 | yes | 27 |
| 12, 12 | 4,096 | 262,144 | no | |
| 16, 16 | 4,096 | 262,144 | no | |
| **16, 16** | **2,048** | 131,072 | yes | 32 |

## Metric and pass bar (Plan A)

NAV change is a fraction of starting NAV, holdings at the midpoint. A match is 256 full episodes with seats rotated. All
checks use the last save and need a 95% interval over episodes wholly above 0.

**The winner.** At stages 2 to 5 all learners of a seed play each other. The one with the highest mean NAV change in a first
match is the candidate; it is then tested in a second match with new episodes, so that luck in the first cannot decide.
At stage 1 the candidate is the only learner.

A seed is **good** when its candidate:

1. **beats the others:** its NAV change less the mean of the other learners' (stages 2 to 5);
2. **beats random traders:** its NAV change less the mean of the random seats, with random traders in all other seats;
3. **beats its old self:** its NAV change less that of the version it grew from at the start of the stage, half the seats each. At
   stage 1 that is the untrained network. For a replaced learner it is the version that its champion grew from.

| Verdict of a stage | When | What follows |
|---|---|---|
| **PASS** | all four seeds are good | the next stage, if the owner agrees |
| **INCONCLUSIVE** | three are, or a seed fails only check 1 | stop and ask the owner |
| **FAIL** | anything else | find out why before going on |

Failing only check 1 means that no learner stands out. That can be a sign of equally good learners, so it is not a FAIL.

**Reported at every stage, deciding nothing:**

- **the same scores at the final book's value.** If a seed is good at the midpoint and not at the final book, the report says
  that its gain may exist only on paper;
- final over opening price, final positions, and the share of sales in new orders. If the final price is above 1.1 times or below
  0.9 times the opening in more than a quarter of a seed's episodes, the report says that it may be price pushing;
- trades a step at every save. Learners alone may stop trading, since fees make every trade a loss for the group;
- the three checks at iterations 50, 100 and 150, to show whether the stage was long enough;
- the script that quotes both sides, against the same random traders.

## Early check (Plan A)

At iteration 25, play 32 episodes with the seats of the stage. Stop the seed and report it if sales are under 20% or over 80% of
the learners' new orders together, or if they make under 0.05 trades a step each. If they hardly trade, propose a run without the
small penalties, or without fees, as a new plan.

## Budget

- **Time:** from the measured seconds above. Matches, scoring and compiling (1 to 4 minutes a start) are not included.

| Stage | Hours a seed | Hours for four seeds |
|---|---|---|
| 1 | 0.3 | 1.1 |
| 2 | 0.4 | 1.5 |
| 3 | 0.8 | 3.1 |
| 4 | 1.5 | 6.0 |
| 5 | 3.5 | 14.1 |
| **All** | | **about 26** |

- **Stop and report** if a seed is on course for more than twice its time above, runs out of memory, fails twice (one
  restart, from its last save), or is stopped by the NAV or capacity audit. Failed runs are kept.

## What has to be built first

By the Maker. Merging this plan starts nothing: the owner is asked before each stage.

1. **Starting a learner from any saved learner or champion** (issue #610). The network fits 2 to 16 agents unchanged, but today
   a restore refuses a save with another number of agents or learners. Every stage needs this, stage 1 for its replacements.
2. **The runner and its settings file** (issue #613) cover the original protocol. Plan B needs the additions below.

## Limits of Plan A

- In a closed market agents only win from each other, less fees. Beating the others shows relative skill, not real-market skill.
- There is no arm without the champion rule, so this cannot say whether replacing learners helps.
- `minibatch_size` 128 is the default and is small for 262,144 steps. Other values were not tried.
- There is no run of 8 or 16 learners from scratch, so this cannot say that stages are better than starting big.
- **The small penalties may teach agents to stop trading**, because at these prices they are larger than an honest profit. The early
  check and the trades a step at every save are there to show it. If it happens, propose a run without them, as a new plan.
- `lambda_` 0.99 has not been compared with 0.95, so this cannot say whether it helps.
- `gamma` 0.99976 and the midpoint at the last step were tried only in short runs.

## Plan B

Can a learner earn positive returns against random traders after fees and liquidation, and keep improving
as the group grows? We expect removing the small penalties and passive bonus to encourage trading.
We also test whether increasing `lambda_` helps when those three terms are zero.

Keep the stages, market, champion rule, training sizes, audits and reporting above except where this
section overrides them. The letters A, B and C below identify **arms within Plan B**.

### Stage 1 arms

Train each arm from scratch against one random trader for seeds 0, 1, 2 and 3. Use the same initial
network and training seed across arms for each seed number. Keep separate checkpoints and manifests.

| Arm | `order_penalty` | `trade_penalty` | `passive_bonus` | `lambda_` |
|---|---:|---:|---:|---:|
| A — original settings | 0.00001 | 0.00002 | 0.00002 | 0.99 |
| B — remove all three terms | 0 | 0 | 0 | 0.99 |
| C — lower lambda | 0 | 0 | 0 | 0.95 |

All arms keep the 2 bps taker fee, zero maker fee, drawdown penalty 0.2, `gamma` 0.99976 and
`terminal_valuation` set to `mark` for training. Compare B minus A for the combined reward change
and B minus C for lambda. Report paired differences by training seed in final-book return against
random traders and trades per step. Four seeds give limited evidence. These arms cannot separate the
three reward terms or estimate the interaction between reward settings and lambda.

### Early checks at every stage

At iteration 25, play 32 fresh full episodes with the training lineup. Warn if the learners' combined
sell share of new orders is outside 20% to 80%, they place no orders, or any learner averages fewer
than 0.05 trades per step. Exclude random seats. Repeat with 32 fresh episodes at iteration 50 before
crowning or replacing anyone. Stop the seed only if both checks warn. Log both results and keep the
save. At Stage 5 use iterations 50 and 100. Audit, memory, time and crash stops still apply immediately
under the original budget rules.

### Revised pass criteria at every stage

Use the last scheduled save. Keep the original candidate selection and ancestry rules. Freeze the
candidate before testing. Use 256 fresh, seat-rotated episodes per test matchup. Score the same
trajectories at the midpoint and at final-book liquidation, including fees, without reward shaping.
For each episode calculate each applicable row under **both** valuations.

| Test | Quantity that must be positive | Stages |
|---|---|---|
| Peers | Candidate return minus the mean return of the remaining learners | 2–5 |
| Random | Candidate return minus the mean return of the random seats | All |
| Absolute profit | Candidate's own NAV change divided by starting NAV in that same random match | All |
| Previous policy | Mean return of candidate seats minus mean return of ancestor seats, half the seats each | All |

Use fractional NAV changes throughout. Require the lower bound of the two-sided 95% interval
(`mean - 1.96 × sample standard deviation / sqrt(256)`) to exceed zero for every applicable row
under each valuation. Compute differences within episodes before estimating uncertainty.
Keep seeds separate. A missing or non-finite score cannot pass.

Also withhold advancement for possible price pushing if **any** final test matchup has more than
64 of 256 episodes with final/opening price outside [0.9, 1.1]. Use the final midpoint with the
last-trade fallback. Report counts by matchup. This flag calls for inspection and does not prove manipulation.

Apply these rules in order to each Stage 1 arm and to each later stage.

1. **INCONCLUSIVE** if a seed stopped early or any required result is missing or invalid.
2. **PASS** if all four seeds clear every applicable test at both valuations and none triggers the price flag.
3. **INCONCLUSIVE** if exactly three seeds clear all requirements, or if all four clear every requirement
   except possibly the peer test or price flag.
4. **FAIL** otherwise.

Only PASS may advance, with owner approval. A non-passing arm does not stop the other Stage 1 arms.
Stop and report a non-passing stage. Plan B has no override
for INCONCLUSIVE. The intermediate scores at saves 50, 100 and 150 (double at Stage 5) remain diagnostic.

### Choosing one arm for Stages 2–5

Finish the comparison across all three arms. Among passing arms choose the highest equal-weight
average of the four seeds' mean final-book NAV changes against random traders (signed fractions of
starting NAV, before subtracting the opponents' returns). Break exact ties
in A, B, C order. If none pass, Stage 1 is INCONCLUSIVE if any arm is inconclusive and FAIL otherwise.

Confirm the chosen arm once on fresh test episodes for all four seeds using the same pass criteria.
Its confirmation verdict decides Stage 1. Do not try another arm if confirmation falls short.
This checks episode luck with the same trained policies. It provides no additional training seeds.
Stage 2 copies each seed's own winning-arm learner twice. Carry that arm's reward settings and lambda
through Stage 5. Never choose different arms for different seeds.

### Budget and runner additions

On the owner's GPU in WSL2, allow about **3.3 hours** for 12 Stage 1 runs and **28 hours** for the
full sequence if one arm advances (3.3 + 1.5 + 3.1 + 6.0 + 14.1). Compilation, champion matches,
early checks, scoring and confirmation are extra. Apply the original time limit per seed per arm.

- Put the arm overrides, check schedule and thresholds in the runner settings. Record plan, arm,
  seed, parent checkpoint and evaluation keys. Keep evaluation episodes disjoint across purposes,
  arms, seeds, stages and iterations. Save the selection and confirmation scores separately.
- At every save report value loss, explained variance, KL divergence and fraction of updates with
  gradient clipping. Track distinct ancestors from the start of the stage and mean pairwise disagreement of the
  learners' most likely order types on the same saved observations. Mark single-learner diversity
  as inapplicable. These diagnostics do not decide advancement.
- Save champion and ancestry with the post-replacement checkpoint. Test that a restart restores
  learner and optimizer state, champion, ancestry, counters and training key at that save. Log the
  restart. Markets start fresh, so subsequent training can diverge from uninterrupted training.
