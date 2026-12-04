[CmdletBinding()]
param(
    [ValidateRange(2008, 2100)][int]$StartYear = 2008,
    [ValidateRange(2008, 2100)][int]$EndYear = [datetime]::UtcNow.Year,
    [ValidateRange(0, 10000)][int]$DelayMilliseconds = 1000
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "HouseDisclosureSource.psm1") -Force
Get-HouseDisclosureInventory -StartYear $StartYear -EndYear $EndYear -DelayMilliseconds $DelayMilliseconds |
    ConvertTo-Json -Depth 6
