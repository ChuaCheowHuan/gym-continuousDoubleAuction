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

Everything runs from the gym-CDA checkout `gym_CDA\gym-continuousDoubleAuction` and its
`.venv`; outputs go to `gym_CDA\runs`, outside the repository. [scripts/windows/](../scripts/windows/)
has `run_queue.ps1` (runs the queue with the venv's python), `register_task.ps1` (a logon task with
no time limit, restarted by Task Scheduler up to 5 times if the runner itself dies; the lock keeps it
to one copy) and `register_watchdog.ps1` (every 10 minutes, `rsi_watchdog.py` restarts the run task
if Task Scheduler says it is Running but no runner process exists, on two checks in a row).

The checkout must have `core.autocrlf=false`: the evaluator's freeze check hashes its files' bytes,
so a CRLF checkout refuses to score. The venv, once, from the checkout (PowerShell):

```powershell
git config core.autocrlf false; git submodule update --init
py -3.12 -m venv .venv
$env:PIP_NO_CACHE_DIR = "1"   # pip hangs writing its cache on this PC; the env var reaches its build step too
.venv\Scripts\python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cu132
# the lock file without its torch line, then every package editable
(Get-Content requirements-lock.txt) -notmatch '^torch==' | Set-Content lock_no_torch.txt
$env:GIT_CONFIG_COUNT = "1"; $env:GIT_CONFIG_KEY_0 = "core.autocrlf"; $env:GIT_CONFIG_VALUE_0 = "false"
.venv\Scripts\python -m pip install -r lock_no_torch.txt -e ".[plot]" -e "packages/cda_jepa[test,lejepa]" `
    -e "packages/cda_cbp[dev]" -e "packages/cda_disco_rl[test]" -e "packages/cda_rsi[dev,live,calibrate]" `
    pytest hypothesis pytest-cov mypy==2.4.1 ruff==0.17.4 pyflakes==4.1.0
Remove-Item lock_no_torch.txt
```

The `GIT_CONFIG_*` variables keep the `lejepa` extra's git checkout LF, as cda_jepa's byte check
expects. Check with `python -m cda_rsi.evaluator.freeze` (it prints the digest). To move a queue
onto the runner:

1. Wait until nothing is running (the queue's `state\run.log` says `ALL_DONE`, or stop it).
2. `git pull` the checkout. After a new entry point, `pip install -e packages/cda_rsi --no-deps`
   into `.venv`.
3. Copy `queue.example.json` to `gym_CDA\runs\queue.json` and edit the steps.
4. Run `register_task.ps1 -Queue ...\runs\queue.json` and `register_watchdog.ps1`, then start it
   (`Start-ScheduledTask "RSI runner"`).
5. Progress: `python -m cda_rsi.runner status ...\runs\queue.json`, or the queue's
   `state\run.log`; a gate search's numbers so far: `python -m cda_rsi.gate_search report --out OUT` (it rewrites
   `OUT\report.md` from what is on disk).
6. After `all_done`: `Unregister-ScheduledTask "RSI runner"` and `Unregister-ScheduledTask "RSI watchdog"`.

A runner that died leaves its checkpoint folder's `.run.lock`; gym-CDA treats a lock whose process
is gone as stale and takes it over (gym-CDA #414), so a restart needs no manual clean-up.
