# Scheduled-task entry point for the F33 (N-PORT) watchlist refresh.
# Depth is read from the F33 settings (nport-config), so changing it does not
# require re-registering the task.
$env:CAPITAL_OBSERVATORY_ENGINE = 'docker'
$root = Split-Path $PSScriptRoot -Parent
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$log = Join-Path $reportDir 'nport-refresh-task.log'
"$(Get-Date -Format o) nport refresh starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-NportRefresh.ps1') *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) nport refresh finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log
