# Scheduled-task entry point for the daily SEC refresh.
# Forces the Docker engine (avoids probing Podman in a non-interactive session)
# and writes a log so the run can be inspected.
$env:CAPITAL_OBSERVATORY_ENGINE = 'docker'
$root = Split-Path $PSScriptRoot -Parent
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$log = Join-Path $reportDir 'sec-refresh-task.log'
"$(Get-Date -Format o) refresh starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-SecRefresh.ps1') -SinceDays 3 *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) refresh finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log
