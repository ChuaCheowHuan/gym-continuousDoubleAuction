# Register (or replace) the task that runs rsi_watchdog.py every 10 minutes (docs/runner.md).
#   powershell -ExecutionPolicy Bypass -File register_watchdog.ps1
# Remove it with the runner:  Unregister-ScheduledTask -TaskName "RSI watchdog" -Confirm:$false
param(
    [string]$TaskName = "RSI watchdog",
    [string]$Runs = "C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction\runs",
    [string]$RunnerTask = "RSI runner",
    # pythonw: no console window every 10 minutes
    [string]$Python = "C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction\.venv\Scripts\pythonw.exe"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Python)) { throw "no python at $Python" }
$script = Join-Path $PSScriptRoot "rsi_watchdog.py"
$arg = "`"$script`" --runs `"$Runs`" --task `"$RunnerTask`""
$action = New-ScheduledTaskAction -Execute $Python -Argument $arg
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 5) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
Write-Output "registered '$TaskName': $Python $arg"
