# Scheduled-task entry point for the daily multilingual lead embedding.
$env:CAPITAL_OBSERVATORY_ENGINE = 'docker'
$root = Split-Path $PSScriptRoot -Parent
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$log = Join-Path $reportDir 'embed-leads-task.log'
"$(Get-Date -Format o) embed-leads starting" | Add-Content -LiteralPath $log
& (Join-Path $PSScriptRoot 'Invoke-EmbedLeads.ps1') *>&1 |
    Tee-Object -FilePath $log -Append
"$(Get-Date -Format o) embed-leads finished with exit=$LASTEXITCODE" | Add-Content -LiteralPath $log
