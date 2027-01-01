# Can one agent learn to trade against a random trader and its own past self?

## Question

One learner plays one opponent in a closed market: a random trader at first, later also a frozen copy of itself. Does it learn to
beat the random trader, and does it end up better than the untrained network it began as?

**Hypothesis:** it does both, in all four seeds.

**This plan covers one stage only.** Groups of learners and loading saved agents are left for later plans. An earlier
version of this file held them (commit `6f8bf03`); nothing of it was run.

## Setup

- **2 agents:** 1 learner, starting from a new network, and 1 opponent. Only the learner is trained.
- **Four seeds (0 to 3).** Each is a separate run.

### The opponent

A **champion** is a frozen copy of the learner. It is an opponent only: it never trains and never replaces the learner.

1. Until there is a champion, every game is against the random trader.
2. **First champion:** the learner is copied when its mean return over an iteration's finished games is above the random trader's.
   There is no match, because there is no champion to beat yet.
3. **From then on each new game draws its opponent:** the champion or the random trader, half and half.
4. **Next champion:** the learner must again stand out in an iteration's returns, and then beat the champion on mean NAV change over
   128 games. The new copy takes the old one's place, so there is one champion at a time.

If the learner never beats the random trader, no champion appears and the run stays as it began.

**When this happens.** An episode of 4,096 steps lasts 64 iterations, and only whole games count. So:

- the first champion can appear at iteration 65 at the earliest, the second at 129, the third at 193;
- opponents change only when a game ends, so the share of champion games climbs to half over the 64 iterations after the first
  crowning.

## Settings

Values not listed stay at `config/train_config.json`.

| Setting | Value | Default | Why |
|---|---|---|---|
| `num_agents`, `num_trained_agents` | 2, 1 | 8, 2 | the owner |
| market preset | `closed` | `closed` | the owner |
| `matching_rule`, `step_clearing` | `fifo`, `sequential` | same | the owner |
| `liquidation`, `initial_margin`, `market_variety` | `market_adl`, 1.0, `{}` | same | the owner |
| `terminal_valuation` | `mark` | `liquidation` | the owner: the last step values holdings at the midpoint, like every other step |
| `taker_fee_bps`, `maker_fee_bps` | 2, 0 | 0, 0 | fees on: the owner; the size is judgement |
| `position_limit` | 2,000 | 0 (off) | on: the owner; 10% to 20% of starting cash at the opening prices below |
| `max_resting_orders` | 4 | 0 (off) | the owner; an agent can aim at 4 of its own orders a side |
| `initial_price_min`, `initial_price_max`, `init_cash` | 10,000, 20,000, 200,000,000 | 10, 100, 1,000,000 | prices: the owner; the cash keeps `position_limit` at 10% to 20% of it |
| `order_penalty`, `trade_penalty`, `passive_bonus` | 0.00001, 0.00002, 0.00002 | same | the owner: keep the defaults (risk below) |
| `max_step` | 4,096 | 4,096 | long episodes: the owner |
| `gamma` | 0.99976 | 0.999 | the last reward has about 37% weight in the full discounted return from step one |
| `lambda_` | 0.99 | 0.95 | within a 64-step rollout, the last TD error has 52% weight in the first advantage (4% at 0.95). GAE stops at the boundary and bootstraps from the critic for continuing episodes |
| `num_envs` | 4,096 | 64 | the fastest size measured (8 agents, `realistic`); 8,192 was slower |
| `num_episodes_per_iter` | 64 | 4 | 262,144 steps an iteration, 64 from each market |
| `num_epochs`, `minibatch_size` | 4, 128 | same | the learner learns from its 262,144 steps an iteration, 4 times, 128 at a time: 8,192 updates |
| `std_dev_multiplier` | 0.5 | 1.5 | with 2 agents nobody is more than 1 standard deviation above the mean, so 1.5 never crowns anyone |
| `max_champions` | 1 | 8 | one champion, so that the draw stays half and half |
| `champion_weight`, `original_opponent_weight` | 1, 1 | 3, 1 | half and half: the owner |
| `min_iterations_between_champions` | 64 | 2 | every game against an old champion ends before its slot is used again |
| `gate_episodes` | 128 | 4 | 4 games are too few to tell a better learner from a lucky one |
| `num_iters` | 200 | 16 | 52.4 million steps, 12,800 episodes a seed |
| `entropy_decay_iters` | 150 | 16 | exploration fades over three quarters of the run |
| `chkpt_freq`, `chkpt_keep` | 25, 0 (keep all) | 2, 3 | the learning curve needs the saves |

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

**Size and speed.** At the full size, 4,096 markets and 262,144 steps, an iteration takes 4.8 seconds. No order was dropped and the
NAV audit was exact. On 2027-01-01, with `std_dev_multiplier` 0.5 and one champion slot, six iterations took 4.2 seconds each; no champion
appeared, as no whole game had ended.

## Metric and pass bar

NAV change is a fraction of starting NAV, holdings at the midpoint. A match is 256 full episodes with the two seats swapped every
episode. Both checks use the last save and need a 95% interval over episodes wholly above 0.

A seed is **good** when the learner:

1. **beats the random trader:** its NAV change less the random trader's;
2. **beats its old self:** its NAV change less that of the untrained network it began as.

| Verdict | When |
|---|---|
| **PASS** | all four seeds are good |
| **INCONCLUSIVE** | three are |
| **FAIL** | two or fewer are |

A seed stopped by the early check counts as not good. Whatever the verdict, the next step is a new plan.

**Reported, deciding nothing:**

- the learner's own NAV change against the random trader. Fees can make both lose, so beating the random trader is not yet a profit;
- **the same scores at the final book's value.** If a seed is good at the midpoint and not at the final book, the report says
  that its gain may exist only on paper;
- final over opening price, final positions, and the share of sales in new orders. If the final price is above 1.1 times or below
  0.9 times the opening in more than a quarter of a seed's episodes, the report says that it may be price pushing;
- trades a step at every save;
- the iteration of every crowning with its match result, and the share of games against the champion at every save;
- the last learner against each champion, and its trades a step against the champion and the random trader separately;
- both checks at iterations 50, 100 and 150, to show whether the run was long enough;
- the script that quotes both sides, against the same random trader.

## Early check

At iteration 25, play 32 episodes against the random trader. Stop the seed and report it if sales are under 20% or over 80% of the
learner's new orders, or if it makes under 0.05 trades a step. If it hardly trades, propose a run without the small penalties, or
without fees, as a new plan.

## Budget

- **Time:** training takes about 0.3 hours a seed, 1.1 hours for all four, from the measured seconds above.
- **Champion matches:** about 33 seconds each (measured). A lost match can be tried again at the next iteration, so from iteration
  129 there can be up to 72 a seed, about 0.7 hours. The most for all four seeds is then about 3.7 hours.
- Scoring and compiling (1 to 4 minutes a start) are not included.
- **Stop and report** if a seed is on course for more than 1.2 hours, runs out of memory, fails twice (one
  restart, from its last save), or is stopped by the NAV or capacity audit. Failed runs are kept.

## What has to be built first

By the Maker:

1. **A fix in the league, before the run.** When the champion store is full, a new champion fails with "no free champion slot": the
   new one is added before the old one is removed, and the store has no spare slot. The first champion would stay for the whole run.
   Seen with 1 and with 2 slots. The fix needs a spare slot, and must also keep the old champion's weights until its games have
   ended: today they are set to zero at once, while games against it go on. Both need a test that fails on the present code.
2. **`run.py` and `config.json`** in this folder, modelled on `experiments/20261227-serious-training/`. The untrained network of
   check 2 is not among the saves; it is rebuilt from the seed.

Merging this plan starts nothing: the owner is asked before the run.

## Limits

- A random trader and a past self are weak opponents. A PASS shows that the learner can learn in this market, not that it has real-market skill.
- **The small penalties may teach the learner to stop trading**, because at these prices they are larger than an honest profit. The
  early check and the trades a step at every save are there to show it. If it happens, propose a run without them, as a new plan.
- **The learner and its champion may both stop trading**, since every trade costs a fee. The trades a step against each opponent show it.
- There is no run without champions, so this cannot say whether they help.
- The first champion may be weak: it only has to out-earn the random trader in one iteration, about 64 games.
- A restart begins new games, so crowning waits another 64 iterations after it.
- `lambda_` 0.99 has not been compared with 0.95, so this cannot say whether it helps.
- `minibatch_size` 128 is the default and is small for 262,144 steps. Other values were not tried.
- `gamma` 0.99976 and the midpoint at the last step were tried only in short runs.
