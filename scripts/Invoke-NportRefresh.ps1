param([int]$SinceDays = 0, [int]$MaxFilings = 0)
# Collect every watched F33 fund over a bounded recent window. Depth comes from
# the F33 settings (nport.since_days / nport.max_filings) unless overridden here.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run Initialize-Local.ps1 first.' }
. (Join-Path $PSScriptRoot 'Compose.ps1')
$arguments = @('nport-refresh', '--execute')
if ($SinceDays -gt 0) { $arguments += @('--since-days', $SinceDays) }
if ($MaxFilings -gt 0) { $arguments += @('--max-filings', $MaxFilings) }
Invoke-Compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') `
    exec -T collector python -m observatory.cli @arguments
