# Register (or replace) the logon task that starts the order-book recorder after every restart.
#   powershell -ExecutionPolicy Bypass -File register_recorder.ps1 -Out C:\Users\User\cda_data\raw
# Start it now:  Start-ScheduledTask -TaskName "Order-book recorder"
# Stop it:       Stop-ScheduledTask -TaskName "Order-book recorder"   (the files stay readable)
# Remove it:     Unregister-ScheduledTask -TaskName "Order-book recorder" -Confirm:$false
param(
    [string]$Out = "C:\Users\User\cda_data\raw",
    [string]$Python = "C:\Users\User\Documents\Code\GitHub\gym_CDA\cda_rsi_rec\rec_venv\Scripts\python.exe",
    [string]$Feed = "",             # comma-separated, e.g. "binance:BTCUSDT,kraken:BTC/USD"
    [double]$MinFreeGB = 20,
    [string]$TaskName = "Order-book recorder"
)
$ErrorActionPreference = "Stop"
$script = Join-Path $PSScriptRoot "record.ps1"
$arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`" -Out `"$Out`" " +
    "-Python `"$Python`" -MinFreeGB $MinFreeGB"
if ($Feed) { $arg += " -Feed `"$Feed`"" }
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# No time limit (it records for weeks); one copy only; keeps running on battery.
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 5) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
Write-Output "registered '$TaskName': $arg"
