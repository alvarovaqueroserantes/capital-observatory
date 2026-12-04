param([int]$SinceDays = 7)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run Initialize-Local.ps1 first.' }
. (Join-Path $PSScriptRoot 'Compose.ps1')
Invoke-Compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') `
    exec -T collector python -m observatory.cli refresh --since-days $SinceDays
