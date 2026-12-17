# L0 arms D6, D6-noaux and D7q under panel version 5, 2026-12-07/08, Huan's PC

All three fail look 1 (0 of 18 checkpoints each). Evaluator `25f2d3f7`, validation split only,
3 seeds x 1,001,472 env steps, GPU learner, look 1 over checkpoints 392/441/489.

- `reports/report_d6/`: `l0 report` for D6 and D6-noaux (control D6-noaux), with D5 beside them.
- `D6/selfsup_last.json`: the book-only head's last-iteration loss and R² per seed and module.
  ("iterations" counts progress rows, including D6's rows retrained after the restart.)
- `reports/report_d7q/`: `l0 report` for D7q (control D7), with D7, D6 and D5 beside it.
- `D7q/selfsup_last.json`: D7q's head at the last iteration (rounded on the PC).
- `D7q/summary.md`: D7q's verdict and best-row cells, transcribed; `D7q/best_row_vs_D7_D6.md`: the PC's cell table verbatim, every cell.
- `D7q/quiet_check.py`: the cloud check below.
- The D6 noise floor (cda_rsi #30) is in [../noise_floor_D6/](../noise_floor_D6/); D7 is in
  [../l0_d3_d7_20261207/](../l0_d3_d7_20261207/).

## Does the quiet charge fire? (cloud check, 2026-12-08)

`rsi_quiet` charges a position when the agent's own observation reads under 2 prints a step.
`quiet_check.py` plays 4 episodes of 256 steps per training market with random actions and reads
`activity.rate` from agent_0's observation. Share of steps read quiet / mean rate after step 32:

| Market | All 4 seats trade | agent_0 idle, 3 trade | Only agent_0 trades |
|---|---|---|---|
| Dial markets (4) | 0.14-0.18 / 2.5-2.6 | 0.25-0.31 / 2.3 | 0.61-0.65 / 1.8 |
| No fundamental (3) | 1.00 / 0.69-0.72 | 1.00 / 0.40-0.43 | 1.00 / 0.0 |

With random play the reading separates the markets as intended, and the charge fires on every
step of the no-information markets. So the charge is not silenced by the agent's own prints in
this setting. Not checked: the trained league, where every seat is a copy of a policy trading
about 245 times an episode and the tape may read busy; that needs the PC's checkpoints.

## Who the agents trained against in the no-information markets

From D7q's `curriculum_state.json` (D6 and D7 use the same parts): `opponent_mix` is the league
alone, so in the three markets without a fundamental (3 of 7 regimes, about 43% of episodes)
every opponent seat is a copy of a trained policy (policy_2/3 or a champion snapshot), and with
`exogenous` off there are no noise, informed or market-making background traders. The agents
learn those markets only against themselves, but the panel scores them there against
meanrev_fast, mm_tight, momentum_fast and random. Their tape in training is whatever the league
prints, so "quiet" in training is not the quiet the panel shows.
