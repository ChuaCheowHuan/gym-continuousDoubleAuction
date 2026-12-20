# Register (or replace) the logon task that starts the run queue after every restart.
#   powershell -ExecutionPolicy Bypass -File register_task.ps1 -Queue C:\...\gym_CDA\gym-continuousDoubleAuction\runs\queue.json
# Remove it when the queue is done:  Unregister-ScheduledTask -TaskName "RSI runner" -Confirm:$false
param(
    [Parameter(Mandatory = $true)][string]$Queue,
    [string]$TaskName = "RSI runner",
    [string]$Python = "C:\Users\User\Documents\Code\GitHub\gym_CDA\gym-continuousDoubleAuction\.venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$script = Join-Path $PSScriptRoot "run_queue.ps1"
$arg = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Queue `"$Queue`" -Python `"$Python`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# No time limit (a queue runs for days); if the runner itself dies, Task Scheduler starts it
# again up to 5 times, 5 minutes apart. The runner's lock keeps it to one copy.
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 5) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
Write-Output "registered '$TaskName': $arg"
