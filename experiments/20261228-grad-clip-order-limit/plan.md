# Does clipping gradients at 0.5 help or harm training? (with a limit on resting orders)

This replaces `20261227-grad-clip`, which gave no result.

## Why a new plan

The first plan ran on 2026-12-28 from commit `4dd4346`. Its first run, `clip-s0`, stopped at iteration 18, and again at
iteration 20 after its one restart, both times because a side of the order book was full (`CapacityError`). The plan said to
stop there. No other run was started and nothing was scored.

The book holds 64 orders a side, a size chosen from random play. The agents saved at iteration 18 were then replayed,
without training, in 32 markets for each row. The first line used 192 slots over 1,792 steps; the second, the settings
of this plan over 1,024 steps:

| Book | 8 random | 2 trained, 6 random | 8 trained |
|---|---|---|---|
| no limit, 192 slots: most orders on a side | 19 | 69 | 192, and 5 orders dropped |
| 7 orders an agent, 64 slots: most orders on a side | 18 | 29 | 55, none dropped |

## What is different

Every market sets `max_resting_orders` to 7, in both arms and in the scoring. An agent with 7 orders resting on a side
cannot add another there. Eight agents then hold at most 56 orders a side, so 64 slots cannot fill. Everything else is
as in [the first plan](../20261227-grad-clip/plan.md), and `run.py` runs that plan's script.

## Question

`jax_ppo.grad_clip` went from null to 0.5 on 2026-12-27 without a run that compared them. **Hypothesis:** little
difference, because Adam mostly cancels a steady change of the gradient's scale.

## Arms

| Arm | `grad_clip` |
|---|---|
| `clip` | 0.5, the present default |
| `none` | null, the baseline |

Seeds 0, 1, 2, 3 and 4 for each arm; the two runs of a seed start from the same weights. 1,024 markets, 64 episodes (262,144
steps) an iteration, 38 iterations: 9.96 million steps a run. The champions' ratings are off.

## Metric and pass bar

`run.py score` loads the last checkpoint of all 10 runs and plays 1,920 full episodes with fixed seats:

- **Head to head (decides).** For each seed and trained agent, 128 episodes with the two versions in alternate seats, four
  each, swapped every episode. A seed's score is the mean NAV change of the `clip` seats less that of the `none` seats, as
  a fraction of starting NAV, averaged over the two agents.
- **Against random traders (a check that anything was learned).** 32 episodes for each trained agent, with seven random seats.

The interval is the two-sided 95% t interval over the five seeds (t = 2.776).

| Verdict | When | What follows |
|---|---|---|
| **PASS** | the whole head-to-head interval is above 0 | keep 0.5 |
| **FAIL** | the whole interval is below 0 | propose going back to null |
| **INCONCLUSIVE** | the interval includes 0, or neither arm's interval against random is above 0 | keep 0.5, and report the largest harm the interval allows |

## Budget

- **Device:** Huan's RTX 4060, in WSL2. The PC has to stay awake, and nothing else may use the GPU (ComfyUI, Ollama, games).
- **Time:** about 2.5 to 8 hours of training, then about 10 to 20 minutes of scoring. An iteration took about 22 s in the
  first attempt. From about iteration 16 the league may also test a candidate champion, about 90 s each time and at most
  once an iteration.
- **Stop early** if a run fails twice (it is restarted once, from its last checkpoint), if the NAV audit or the capacity
  guard stops a run, or if training is not finished after 12 hours. Stopped and failed runs are kept and reported.

## Commands

From the merged commit, in WSL, in the CUDA environment. Merging does not start it: Huan is asked first.

```bash
export XLA_PYTHON_CLIENT_PREALLOCATE=false
python experiments/20261228-grad-clip-order-limit/run.py train --commit <commit>
python experiments/20261228-grad-clip-order-limit/run.py score
```

Output goes to `runs/20261228-grad-clip-order-limit/`.

## Limits

- Five seeds show only a large difference, and 10 million steps is the low end of what good play probably needs.
- The result holds for a market with the order limit, not for the default one, which has none.
- The limit was checked on agents of one run at 4.7 million steps. The bound of 56 does not depend on that.
- A restarted run draws new markets from its checkpoint on. The manifest shows it.
