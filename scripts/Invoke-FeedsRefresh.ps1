param([int]$Limit = 25)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run Initialize-Local.ps1 first.' }
. (Join-Path $PSScriptRoot 'Compose.ps1')
Invoke-Compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') `
    exec -T collector python -m observatory.cli feeds-refresh --limit $Limit --topics --execute
