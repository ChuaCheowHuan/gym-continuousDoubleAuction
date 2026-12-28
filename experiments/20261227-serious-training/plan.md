# Does a run of 105 million steps learn to trade well?

## Question

The default run is 262,144 market steps, enough to check that training works. Good play probably needs 10 to 100
million ([docs/12](../../docs/12_perspective_rl_researcher.md)). No run of that size has been made with this code.

**Hypothesis:** after 105 million steps in the `realistic` market, the trained agents make money against random traders,
and they beat their own version from a quarter of the way through.

## Settings

One arm, three seeds (0, 1, 2). There is no second arm: the comparisons are with random traders, with doing nothing,
and with earlier saves of the same run. All values come from `config/`, except those that `config.json` here sets:

| Setting | Default | Here | Why |
|---|---|---|---|
| market preset | `closed` | `realistic` | outside traders and a hidden value to learn from; in the closed market agents only win from each other |
| `num_envs` | 64 | 1,024 | about 7 times the steps a second on the RTX 4060 |
| `num_episodes_per_iter` | 4 | 64 | 262,144 steps an iteration, 256 from each market |
| `num_iters` | 16 | 400 | 104.9 million steps |
| `max_resting_orders` | 0 (off) | 7 | without it trained agents fill the order book and the run stops |
| `entropy_decay_iters` | 16 | 300 | exploration fades over three quarters of the run, not its first 4% |
| `min_iterations_between_champions` | 2 | 10 | champions that differ more |
| `gate_episodes` | 4 | 32 | four matches are a noisy test |
| `payoff_every` | 4 | 20 | the champions' ratings take about two minutes each time |
| `chkpt_freq`, `chkpt_keep` | 2, 3 | 10, 0 (keep all) | the score needs earlier saves; about 14 MB each, 1.7 GB in all |
| `grad_clip` | 0.5 | 0.5, fixed here | a later change of the default does not change this plan |

These are judgement, not tuned values. The learning rate, discount, network, minibatch and reward stay at their
defaults, because nothing measured here favours others.

**The order limit** was added on 2026-12-28, before any run of this plan. `20261227-grad-clip` had stopped at iteration 18
because its agents filled a side of the book (64 slots). With at most 7 orders each, 8 agents hold 56 a side, and the market
maker adds 3 quotes, so 64 slots cannot fill. The scoring uses the same limit.

## Metric and pass bar

`run.py score` loads the saves of iterations 100, 200, 300 and 400 of each seed and plays full episodes with fixed
seats. Each trained agent is scored alone, and a seed's score is the mean of its two agents. All numbers are NAV change as
a fraction of starting NAV.

| Check | Episodes for each agent | Number |
|---|---|---|
| **Beats doing nothing** | 64, one trained seat and seven random | the trained seat's NAV change; an agent that never trades scores exactly 0 |
| **Beats random traders** | the same 64 | the trained seat's NAV change less the random seats' |
| **Still improving** | 64, iteration 400 against iteration 100 in alternate seats | iteration 400's NAV change less iteration 100's |

A seed is one observation. Each interval is the two-sided 95% t interval over three seeds (t = 4.303).

| Verdict | When | What follows |
|---|---|---|
| **PASS** | all three intervals are above 0 | propose these settings as the project's serious run |
| **FAIL** | any of the three is wholly below 0 | find out why before any longer run |
| **INCONCLUSIVE** | anything else | report which check was unclear; propose more seeds or a changed plan |

`run.py` applies these rules. The same numbers at iterations 200 and 300 are reported as a learning curve and decide
nothing. Anything else computed later is exploratory.

## Budget

- **Device:** Huan's RTX 4060, in WSL2. The PC has to stay awake, and **nothing else may use the GPU** (ComfyUI, Ollama,
  games).
- **Time:** roughly 5 to 7 hours a seed, so 15 to 21 hours in all. This is an estimate: 400 iterations at about 30 s, plus
  league matches. In `20261228-grad-clip-order-limit` an iteration took about 23 s, and each champion match about 107 s more,
  with few candidates refused. It was measured in the **closed** market; `realistic` has not been timed, nor its GPU memory checked.
  A refused champion may be tested again the next iteration, which could add hours. Scoring: not measured, perhaps 30
  minutes.
- **One seed at a time** is possible (`--seed`), so that the PC is free in between.

Stop and report, without changing the plan, if:

- the first seed's median iteration over its first 10 is above 60 s (`times.jsonl`), or it runs out of GPU memory;
- a seed takes more than 12 hours;
- a seed fails twice (it is restarted once, from its last save), or the NAV audit stops it.

Stopped and failed runs are kept and reported.

## Commands

From the merged commit, in WSL, in the CUDA environment. Merging this plan does not start it: Huan is asked before each start.

```bash
export XLA_PYTHON_CLIENT_PREALLOCATE=false
python experiments/20261227-serious-training/run.py train --commit <commit> --seed 0   # then 1 and 2
python experiments/20261227-serious-training/run.py score
```

Output goes to `runs/20261227-serious-training/`: `manifest.json`, one folder and log a seed, `score.json` and
`score_episodes.npz`.

## Limits

- Three seeds show only a large, steady effect, and an unclear result is likely if the seeds differ much.
- Beating random traders is a low bar. It does not show good play against skilled traders or in a real market.
- With one arm, the run cannot say which setting helped.
- `20261228-grad-clip-order-limit` found no clear difference between clipping at 0.5 and none, in the closed market, so the
  clip stays.
- The result holds for a market with the order limit, not for the default one, which has none.
- A restarted run draws new markets from its save on, so it is not the run it would have been. The manifest shows it.
