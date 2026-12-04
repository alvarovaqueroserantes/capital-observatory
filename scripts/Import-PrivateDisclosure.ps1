[CmdletBinding()]
param(
    [ValidateSet("F05", "F06", "F07")][string]$SourceId,
    [string]$SourceUrl,
    [string]$PdfPath,
    [string]$FilingDate
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force

if ([string]::IsNullOrWhiteSpace($SourceId)) {
    $SourceId = Read-Host "Source ID (F05, F06, or F07)"
}
if ([string]::IsNullOrWhiteSpace($SourceUrl)) {
    $SourceUrl = Read-Host "Official HTTPS report URL (input stays out of PowerShell command history)"
}
if ([string]::IsNullOrWhiteSpace($PdfPath)) {
    $PdfPath = Read-Host "Local path to the selected PDF"
}

$result = Import-PrivateDisclosurePdf -SourceId $SourceId -SourceUrl $SourceUrl -Path $PdfPath -FilingDate $FilingDate
Write-Output ("{0}: {1}; opaque document ID {2}. Report contents and filer metadata were not displayed." -f $result.SourceId, $result.Result, $result.DocumentId)
