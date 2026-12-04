# Verifies the shared container-engine helper resolves without starting the
# stack. Safe to run at any time; it only inspects engine availability.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Compose.ps1')

$engine = Get-ContainerEngine
if ($engine -notin @('podman', 'docker')) {
    throw "Unexpected container engine resolved: '$engine'."
}
Write-Output "Selected container engine: $engine"
Write-Output "Override with `$env:CAPITAL_OBSERVATORY_ENGINE = 'podman' | 'docker'."
