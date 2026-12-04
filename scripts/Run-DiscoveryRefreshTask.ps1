# Scheduled-task entry point for the daily community/news discovery refresh.
$env:CAPITAL_OBSERVATORY_ENGINE = 'docker'
$root = Split-Path $PSScriptRoot -Parent
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$log = Join-Path $reportDir 'discovery-refresh-task.log'
"$(Get-Date -Format o) discovery refresh starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-DiscoveryRefresh.ps1') -Query '13F holdings' -Limit 10 *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) discovery refresh finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log

"$(Get-Date -Format o) global feeds refresh starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-FeedsRefresh.ps1') -Limit 25 *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) global feeds refresh finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log
