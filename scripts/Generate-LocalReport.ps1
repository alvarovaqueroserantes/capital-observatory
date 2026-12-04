$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run Initialize-Local.ps1 first.' }
$reportDir = Join-Path $root 'data/reports'
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$output = Join-Path $reportDir "$stamp-status.json"
. (Join-Path $PSScriptRoot 'Compose.ps1')
Invoke-Compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') exec -T collector python -m observatory.cli status |
  Set-Content -LiteralPath $output -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw 'Status query failed.' }
Write-Output $output
