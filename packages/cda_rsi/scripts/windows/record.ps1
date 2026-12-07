# Run the order-book recorder on Windows for weeks, restarting it if Python itself dies
# (docs/recorder.md, "Run it on the Windows PC").
#   powershell -ExecutionPolicy Bypass -File record.ps1 -Out C:\Users\User\cda_data\raw
# The recorder reconnects on its own; this loop only covers a crash of the process. It runs
# at below-normal priority so training on the same PC keeps the CPU. Exit codes: 2 = disk below
# -MinFreeGB (stop, do not restart), 3 = another recorder already writes to -Out (stop).
param(
    [string]$Out = "C:\Users\User\cda_data\raw",
    [string]$Python = "C:\Users\User\Documents\Code\GitHub\gym_CDA\cda_rsi_rec\rec_venv\Scripts\python.exe",
    [string]$Feed = "",             # comma-separated, e.g. "binance:BTCUSDT,kraken:BTC/USD"; "" = defaults
    [double]$MinFreeGB = 20,
    [int]$RestartDelayS = 30
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Python)) { throw "no python at $Python" }
$logs = Join-Path (Split-Path $Out -Parent) "recorder_logs"
New-Item -ItemType Directory -Force -Path $Out, $logs | Out-Null
$argv = @("-m", "cda_rsi.live.recorder", "--out", "`"$Out`"", "--min-free-gb", "$MinFreeGB")
foreach ($f in ($Feed -split "," | Where-Object { $_.Trim() })) { $argv += @("--feed", $f.Trim()) }
while ($true) {
    $log = Join-Path $logs ("recorder_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
    $p = Start-Process -FilePath $Python -ArgumentList $argv -NoNewWindow -PassThru `
        -RedirectStandardError $log
    try { $p.PriorityClass = "BelowNormal" } catch { }
    $p.WaitForExit()
    $code = $p.ExitCode
    Add-Content -Path $log -Value ("record.ps1: recorder exited with code {0} at {1:u}" -f $code, (Get-Date))
    if ($code -eq 2 -or $code -eq 3) { exit $code }
    Start-Sleep -Seconds $RestartDelayS
}
