---
name: "rsi-pc-run"
description: "Use when starting, monitoring or resuming a long cda_rsi training/search/scoring run on Huan's Windows PC (Remote Control), with auto-resume and progress updates."
---

# Run a long RSI job on Huan's PC

## Rules (Huan's standing choices)
- Runs over ~10 min go on the PC through a Remote Control session, not the cloud container. Short smoke checks stay in the cloud.
- A run starts only when Huan TYPES the go phrase (e.g. "start G1"). A card tap is not enough.
- Every run must auto-resume after a crash, reboot or stop. Never launch without it.
- Prefer GPU when it helps; the L0 sim is CPU-bound, so CPU is usually fine.
- Never run Phase 4 (real LLMs) or the sealed test split without Huan's explicit OK.

## Before starting
1. Make sure the PR with the plan is merged. Pull cda_rsi (and gym-CDA if changed) from the GitHub URL into the LF clone `gym_CDA\rsi_src\cda_rsi` (autocrlf breaks the freeze digest). Discard any stray local edits (e.g. arms_ledger.json) first.
2. If a new entry point was added: `pip install -e . --no-build-isolation --no-deps` in `gym_CDA\rsi_venv`.
3. Check the evaluator digest matches the plan and that baselines are cached for that digest.
4. Copy plan + queue.json into `rsi_runs\out\<run>` and write a resumable driver (state on disk, skips finished work).

## Auto-resume
- Run under the headless "RSI runner" scheduled task (relaunch within 10 min) plus the "RSI watchdog" task that restarts the runner if it is marked running but dead.
- Clear stale lock files safely before each start (gym-CDA PR 415 fixed the Windows lock check).
- Env: RAY_ENABLE_UV_RUN_RUNTIME_ENV=0, USERPROFILE=rsi_runs\home, Ray object store capped at 2 GB.
- After the run ends, remove the auto-restart tasks.

## While running
- Report progress at the interval Huan asked for (state, evals done, best numbers, ETA in Huan's time, UTC+8).
- If a status goes missing, the PC app session probably ended; the run usually keeps going. Ask the PC for a fresh status.
- Label in-search numbers as tuning numbers, not evidence.

## When done
- Get the final report from the PC, record it in cda_rsi (docs PR, ledger entry), and update project memory and the project guide.