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
| `position_limit` | 1,000 | 0 (off) | the owner. Starting cash buys 333 to 1,000 units at the opening prices, so cash is usually the tighter limit |
| `max_resting_orders` | 4 | 0 (off) | the owner; an agent can aim at 4 of its own orders a side |
| `initial_price_min`, `initial_price_max`, `init_cash` | 1,000, 3,000, 1,000,000 | 10, 100, 1,000,000 | the owner |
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
| `num_iters` | 256 | 16 | the owner: 67.1 million steps, 16,384 episodes a seed |
| `entropy_decay_iters` | 192 | 16 | exploration fades over three quarters of the run |
| `chkpt_freq`, `chkpt_keep` | 25, 0 (keep all) | 2, 3 | the learning curve needs the saves |

**The midpoint** is halfway between the best bid and the best ask of the final book. If either side is empty there is no
midpoint, and the code uses the last traded price.

## What was measured first

On 2027-01-01, with the market settings above. All of it is exploratory: one or two seeds, short runs.

**The learner wins by crashing the price.** One learner against one random trader, 20 iterations (5.2 million steps), then 32 full
games, holdings at the midpoint:

| Seed | Learner's NAV change | Random trader's | Final over opening price, median | Learner's final position, mean |
|---|---|---|---|---|
| 0 | **+70.8%** | -70.9% | **0.001** | -629 |
| 1 | **+83.0%** | -83.1% | **0.001** | -808 |

The learner sells short and drives the price to almost nothing. This is price pushing, not trading skill, and **such a seed passes
check 1 below, and probably check 2 (not tested)**. The random trader does not defend the price, and the midpoint pays the gain in full.

Two alternatives, seed 0, the same amount of training:

| Change | Learner's NAV change | Final over opening price, median |
|---|---|---|
| `terminal_valuation` `liquidation` (scored the same way) | +57.1% | 0.001 |
| opening prices 10,000 to 20,000, cash 200,000,000, `position_limit` 2,000 | -0.65% | 0.954 |

Paying the final book's value does not stop it. The higher prices with more cash did in this short run, but there the learner mostly
bought and lost. **No run has yet shown an honest profit.**

**Scripts**, 2,048 steps, 16 games, NAV change of the scripted seat:

| Script | At the midpoint | At the final book | Orders refused a step |
|---|---|---|---|
| buys only | +0.97% | -29.4% | 0.97 |
| quotes both sides | +1.15% | -4.8% | 0.99 |
| quotes, steers to flat | +2.26% | -4.6% | 0.96 |
| random | -0.55% | -12.6% | 0.17 |

- The scripts use the largest order size, which cash and the limits mostly refuse. Cash stops a position well before `position_limit`
  at most opening prices.
- The small penalties took about 0.03% from the quoting scripts' reward and 0.07% from the buyer's, less than the scripts earned at
  the midpoint. With more orders filled they would take more.

**Size and speed.** At the full size an iteration takes 4.2 to 4.8 seconds; some later test runs were slower. No order was dropped and the NAV audit was exact. With 64
champion slots in place of one it takes 7.0 seconds and about twice the memory.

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
- both checks at iterations 50, 100, 150 and 200, to show whether the run was long enough;
- the script that quotes both sides, against the same random trader.

## Early check

At iteration 25, play 32 episodes against the random trader. Stop the seed and report it if sales are under 20% or over 80% of the
learner's new orders, or if it makes under 0.05 trades a step. If it hardly trades, propose a run without the small penalties, or
without fees, as a new plan.

## Budget

- **Time:** training takes about 0.35 hours a seed, 1.4 hours for all four, from the measured seconds above.
- **Champion matches:** about 33 seconds each (measured). A lost match can be tried again at the next iteration, so from iteration
  129 there can be up to 128 a seed, about 1.2 hours. The most for all four seeds is then about 6.1 hours.
- Scoring and compiling (1 to 4 minutes a start) are not included.
- **Stop and report** if a seed is on course for more than 2 hours, runs out of memory, fails twice (one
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
- **A PASS may only show that the learner can crash the price** (measured above). The report must give the final over opening price
  beside the verdict. The owner knows this and chose to run with these values.
- The small penalties may still teach the learner to stop trading. The early check and the trades a step at every save show it.
- **The learner and its champion may both stop trading**, since every trade costs a fee. The trades a step against each opponent show it.
- There is no run without champions, so this cannot say whether they help.
- The first champion may be weak: it only has to out-earn the random trader in one iteration, about 64 games.
- A restart begins new games, so crowning waits another 64 iterations after it.
- `lambda_` 0.99 has not been compared with 0.95, so this cannot say whether it helps.
- `minibatch_size` 128 is the default and is small for 262,144 steps. Other values were not tried.
- `gamma` 0.99976 and the midpoint at the last step were tried only in short runs.
