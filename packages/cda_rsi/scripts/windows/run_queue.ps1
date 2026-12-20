# Start or resume a cda_rsi run queue on Windows, under the watchdog (docs/runner.md).
#   powershell -ExecutionPolicy Bypass -File run_queue.ps1 -Queue C:\...\gym_CDA\gym-continuousDoubleAuction\runs\queue.json
# Safe to start twice or at every logon: a second runner on the same state folder exits (3).
param(
    [Parameter(Mandatory = $true)][string]$Queue,
    [string]$Python = "C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction\.venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Queue)) { throw "no queue file at $Queue" }
if (-not (Test-Path $Python)) { throw "no python at $Python" }
& $Python -m cda_rsi.runner run $Queue
exit $LASTEXITCODE
