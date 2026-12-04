[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force
Get-PrivateDisclosureStatus | ConvertTo-Json -Depth 4
