# Does clipping gradients at 0.5 help or harm training?

## Question

`jax_ppo.grad_clip` went from null to 0.5 on 2026-12-27 (issue #594) without a run that compared them.
In a 16-iteration run at the shipped settings (one seed), 86% of updates had a gradient norm above 0.5; the median
was 0.6 to 0.7 and the largest 3.2. So the clip is active on most updates, and it is not only a guard against
spikes.

**Hypothesis:** little difference, because Adam mostly cancels a steady change of the gradient's scale.

## Arms

| Arm | `grad_clip` |
|---|---|
| `clip` | 0.5, the present default |
| `none` | null, the baseline |

All else is equal and comes from `config/`, except what `config.json` here sets for both arms: 1,024 markets, 64
episodes (262,144 steps) an iteration, 38 iterations, which is 9.96 million steps a run. The champions'
ratings (`jax_league.payoff_every`) are off, which saves time and changes nothing in training. Seeds 0, 1, 2, 3 and 4 for
each arm. The two runs of a seed start from the same weights.

## Metric and pass bar

`run.py score` loads the last checkpoint of all 10 runs and plays 1,920 full episodes with fixed seats:

- **Head to head (decides).** For each seed and each of the two trained agents, 128 episodes with the `clip` and `none`
  versions in alternate seats, four each, swapped every episode. The score of a seed is the mean NAV change of the `clip` seats less that
  of the `none` seats, as a fraction of starting NAV, averaged over the two agents.
- **Against random traders (a check that anything was learned).** 32 episodes for each trained agent with one of it and seven random seats.

A training seed is one observation, so there are five. The interval is the two-sided 95% t interval over seeds
(t = 2.776).

| Verdict | When | What follows |
|---|---|---|
| **PASS** | the whole head-to-head interval is above 0 | keep 0.5 |
| **FAIL** | the whole interval is below 0 | propose going back to null |
| **INCONCLUSIVE** | the interval includes 0, or neither arm's interval against random is above 0 | keep 0.5, and report the largest harm the interval allows |

`run.py` applies these rules itself. Anything else computed later is exploratory.

## Budget

- **Device:** Huan's RTX 4060, in WSL2. The PC has to stay awake, and **nothing else may use the GPU**: ComfyUI, Ollama
  models and games closed. A run takes about 7.7 of its 8 GB. In a pilot on 2026-12-27 (seed 99, 14 iterations) one
  iteration took 885 s, at the time of a GPU driver error; ComfyUI was found holding 5.5 GB just after.
- **Time:** about 3.5 to 9 hours of training, then about 10 to 20 minutes of scoring. An iteration took about 30 s in
  the pilot, so a run is at least 20 minutes. From about iteration 16, when the first whole episodes end, the league
  may also test a candidate champion head to head, about 90 s each time and at most once an iteration. How often it
  will is not known.
- **Stop early** if a run fails twice (it is restarted once, from its last checkpoint), if the NAV audit stops a
  run, or if training is not finished after 12 hours. Stopped and failed runs are kept and reported.

## Commands

From the merged commit, in WSL, in the CUDA environment:

```bash
export XLA_PYTHON_CLIENT_PREALLOCATE=false
python experiments/20261227-grad-clip/run.py train --commit <commit>
python experiments/20261227-grad-clip/run.py score
```

Output goes to `runs/20261227-grad-clip/`: `manifest.json`, one folder and log a run, `score.json` and
`score_episodes.npz`.

## Limits

- Five seeds show only a large difference.
- 10 million steps is the low end of what good play probably needs ([docs/12](../../docs/12_perspective_rl_researcher.md)).
- It uses 1,024 markets, not the shipped 64, so it does not test the shipped run size.
- A restarted run draws new markets from its checkpoint on, so it is not the run it would have been. The manifest shows it.
