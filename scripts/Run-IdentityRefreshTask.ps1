# Scheduled-task entry point for the weekly identity refresh (GLEIF + CVM).
$env:CAPITAL_OBSERVATORY_ENGINE = 'docker'
$root = Split-Path $PSScriptRoot -Parent
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$log = Join-Path $reportDir 'identity-refresh-task.log'
"$(Get-Date -Format o) identity-refresh starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-IdentityRefresh.ps1') *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) identity-refresh finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log
