# Long runs: the queue runner and the watchdog

Long runs go on one PC (Huan's, Windows 11), where three things stop them:

| Failure | Seen | What handles it |
|---|---|---|
| The machine restarts | twice on 2026-12-04 | the runner, started again at logon, skips finished steps and resumes the current one |
| A process crashes | Ray error 1450 in Phase 2 (2026-12-01) | the runner restarts the step from its own checkpoint, up to `retries` times |
| A process hangs | Phase 3b trial T9 waited 3 hours for a Ray worker that never registered (2026-12-02) | the watchdog sees no activity for `stall_s`, kills the process tree, and the step or chunk restarts |

## The watchdog (`cda_rsi/supervise.py`)

`supervise.run(cmd, log, stall_s, watch, fail_patterns)` runs one command with its output
appended to `log`, and ends it as:

- `ok` or `exit`: it exited, with 0 or not;
- `stall`: neither the log nor any file matching a `watch` glob (`**` allowed) changed for
  `stall_s` seconds. Watch the run's `progress.jsonl` and logs, so a quiet trainer that still
  writes a row per iteration is not killed;
- `pattern`: a whole output line matched one of `fail_patterns` (regular expressions).

A stall or a pattern kills the whole process tree (`taskkill /T /F` on Windows, the process
group elsewhere), so Ray's raylet and workers go too.

`learner.budget.train_to_budget`, which every Phase 3 and 3b trainer uses, runs each chunk under
it. A chunk that stalls or exits non-zero starts again with `--restore` from the last checkpoint.
After `CDA_RSI_CHUNK_RETRIES` (default 2) failures in a row without a new iteration it raises.
`CDA_RSI_STALL_S` (default 3600 seconds; 0 turns it off) is the stall limit. One standard-tier
iteration takes minutes, so an hour of silence is a hang. A chunk that still fails raises as
before: the step exits non-zero and the runner restarts it, resuming from the same state.

## The runner (`cda_rsi/runner.py`)

```bash
python -m cda_rsi.runner run QUEUE.json        # start or resume
python -m cda_rsi.runner status QUEUE.json     # done / failed / running / waiting per step
python -m cda_rsi.runner reset QUEUE.json STEP [--done]   # clear failures (and the done stamp)
```

A queue is a JSON file: `state` (folder, relative to the queue file), `cwd`, `env`,
`defaults` and `steps`. Each step has a `name` and a `cmd` list (`{python}` is the runner's own
interpreter) and may override `stall_s`, `retries`, `backoff_s`, `poll_s`, `watch`,
`fail_patterns` and `cleanup`. Unknown keys are refused. Relative `watch` globs are against
`cwd`. [scripts/windows/queue.example.json](../scripts/windows/queue.example.json) is the PC's
setup with the Phase 3b LSTM rerun as its steps.

- Steps run in order. Exit 0 stamps `state/done/NAME`; a stamped step never runs again.
- A stall, pattern or non-zero exit counts a failure in `state/attempts/NAME`, runs `cleanup`
  (on the PC, `ray stop --force`), waits `backoff_s` (doubling per failure) and runs the step
  again. Every command in a queue must resume from its own state when run again; the phase
  commands do (Phase 3b's search from `search/arch_state.json`, trials from their checkpoints).
- After `retries` restarts it stamps `state/failed/NAME` and stops (exit 2): later steps usually
  need its output. `reset` clears it. The count is on disk, so a machine that restarts in a loop
  does not retry a broken step for ever; a machine restart itself is not a failure.
- One runner per state folder: an OS lock on `state/runner.lock`, released when the process dies.
  A second start exits 3 at once, so the logon task can start it at every logon.
- `state/run.log` has one line per event, `state/events.jsonl` the same as JSON, and
  `state/logs/NAME.log` each step's output.

## On the Windows PC

[scripts/windows/](../scripts/windows/) has `run_queue.ps1` (runs the queue with the venv's
python) and `register_task.ps1` (a logon task with no time limit, restarted by Task Scheduler
up to 5 times if the runner itself dies; the lock keeps it to one copy). To move a queue onto
the runner:

1. Wait until nothing is running (`rsi_runs\run.log` says `ALL_DONE`, or stop it).
2. Update the LF clone `rsi_src\cda_rsi` to `main` and `pip install -e .` it into `rsi_venv`.
3. Copy `queue.example.json` to `rsi_runs\queue.json` and edit the steps.
4. Disable the old task (`Disable-ScheduledTask "RSI run_all"`), then run
   `register_task.ps1 -Queue ...\rsi_runs\queue.json` and start it
   (`Start-ScheduledTask "RSI runner"`).
5. Progress: `python -m cda_rsi.runner status rsi_runs\queue.json`, or `rsi_runs\state\run.log`.
6. After `all_done`: `Unregister-ScheduledTask "RSI runner"`.
