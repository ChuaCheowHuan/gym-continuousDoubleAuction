# cda_disco_rl#16: Assert that Disco103's episode lengths match the batch rows

- Kind: issue
- State: closed (completed)
- Author: ChuaCheowHuan
- Opened: 2026-11-07T08:47:40Z
- Closed: 2026-11-09T05:35:13Z
- Labels: enhancement, S4-minor, agent
- Original: https://github.com/ChuaCheowHuan/cda_disco_rl/issues/16

## Description

## What happens

`Disco103Targets.__call__` (`cda_discorl/disco103/learner.py`, around line 114) works out each episode's length from `single_agent_episode_iterator` and assumes the module's batch rows are those episodes, in that order. `_to_time_major` and `_from_time_major` then rebuild trajectories from that assumption.

I checked it holds on Ray 2.56.1. A patched connector compared row count, `LOSS_MASK` boundaries and observations against each episode:

- local env runner: lens `[51, 51, 51]`, 153 rows, boundaries and observations matched
- 2 remote env runners with chunked episodes: lens `[51, 26, 51, 26]` and `[26, 51, 26, 51]`, 154 rows, all matched

Nothing in the code checks it, though. If a Ray change reordered rows or changed how the bootstrap step is added, the rule would get misaligned trajectories without any error. `_to_time_major` slices by `start:start+n` and does not complain when `sum(lens)` differs from the row count.

## Suggested fix

In `_d103_write_targets`, assert `sum(lens) == mbatch[Columns.REWARDS].shape[0]`. Optionally also assert that the `LOSS_MASK` False positions equal `cumsum(lens) - 1`. Add a test that runs it with remote env runners. `TestInARealRun` in `test_disco103.py` uses only the local runner.
