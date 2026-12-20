"""Restart the run task when Task Scheduler says it is Running but no runner process exists.

Written on the PC on 2026-12-10, after S4c hung: the runner got a Ctrl+C, its launcher sat at
"Terminate batch job (Y/N)?" in the headless console, and the "RSI runner" task stayed Running,
so Task Scheduler never started it again (gym-CDA #414 removed that Ctrl+C). A runner can
still die in a way that leaves its task marked Running, so this checks every 10 minutes
(`register_watchdog.ps1`). Two checks in a row with no runner end the task, stop its launcher and
start the task again.

usage: pythonw rsi_watchdog.py [--runs DIR] [--task NAME] [--runner-pattern RE]
                               [--launcher-pattern RE]
It logs to RUNS\\watchdog.log and keeps its one bit of state in RUNS\\watchdog.suspect.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from typing import Optional

DEFAULT_RUNS = r"C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction\runs"
CREATE_NO_WINDOW = 0x08000000


def decide(state: Optional[str], runners: int, suspect: bool) -> str:
    """What to do: "restart", "suspect" (check again next time), "clear" or "ok"."""
    if state == "Running" and runners == 0:
        return "restart" if suspect else "suspect"
    return "clear" if suspect else "ok"


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--runs", default=DEFAULT_RUNS, help="folder for watchdog.log and its state")
    p.add_argument("--task", default="RSI runner", help="the scheduled task that runs the queue")
    p.add_argument(
        "--runner-pattern",
        default=r"cda_rsi\.runner run",
        help="regex for a live runner's python command line",
    )
    p.add_argument(
        "--launcher-pattern",
        default=r"run_queue\.ps1",
        help="regex for the launcher process to stop before the restart",
    )
    return p.parse_args(argv)


def _ps(command: str) -> str:
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        timeout=120,
        creationflags=flags,
    ).stdout.strip()


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    os.makedirs(args.runs, exist_ok=True)
    log = os.path.join(args.runs, "watchdog.log")
    flag = os.path.join(args.runs, "watchdog.suspect")

    def note(msg: str) -> None:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%dT%H:%M:%SZ ", time.gmtime()) + msg + "\n")

    state = _ps(f"(Get-ScheduledTask -TaskName '{args.task}' -ErrorAction SilentlyContinue).State")
    count = _ps(
        "@(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        f"Where-Object {{ $_.CommandLine -match '{args.runner_pattern}' }}).Count"
    )
    runners = int(count) if count.isdigit() else 0
    action = decide(state or None, runners, os.path.exists(flag))
    if action == "restart":
        note(f"task '{args.task}' Running with no runner on two checks: restarting it")
        _ps(
            f"Stop-ScheduledTask -TaskName '{args.task}'; "
            "Get-CimInstance Win32_Process | "
            f"Where-Object {{ $_.CommandLine -match '{args.launcher_pattern}' }} | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep 5; "
            f"Start-ScheduledTask -TaskName '{args.task}'"
        )
        os.remove(flag)
    elif action == "suspect":
        note(f"task '{args.task}' Running with no runner: suspect, checking again next time")
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    elif action == "clear":
        os.remove(flag)
    return 0


if __name__ == "__main__":
    sys.exit(main())
