[CmdletBinding()]
param(
    [ValidateRange(2008, 2100)][int]$Year = [datetime]::UtcNow.Year,
    [ValidateRange(1, 5000)][int]$MaxDocuments = 25,
    [ValidateRange(0, 10000)][int]$DelayMilliseconds = 2000,
    [switch]$Download,
    [switch]$AcceptPrivateLocalResearch,
    [string]$StoreRoot
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "HouseDisclosureSource.psm1") -Force
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force

if (-not $Download -and $AcceptPrivateLocalResearch) {
    throw "-AcceptPrivateLocalResearch is only meaningful together with -Download."
}
if ($Download -and -not $AcceptPrivateLocalResearch) {
    throw "Report downloads require both -Download and -AcceptPrivateLocalResearch. The second switch records the private/local-use decision at invocation time."
}

$index = Get-HouseAnnualDisclosureRows -Year $Year
$ptrRows = @($index.Rows | Where-Object { $_.FilingType -eq "P" })
$storedReferences = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($reference in @(Get-PrivateDisclosureReportReferences -SourceId F05 -StoreRoot $StoreRoot)) {
    [void]$storedReferences.Add([string]$reference)
}

$pending = @($ptrRows | Where-Object {
    -not $storedReferences.Contains(("House:F05:{0}:{1}" -f $Year, $_.DocumentId))
})
$batch = @($pending | Select-Object -First $MaxDocuments)

$result = [ordered]@{
    SourceId = "F05"
    SourceState = "research / not_connected"
    Year = $Year
    IndexBytes = [int]$index.ArchiveBytes
    IndexedReports = @($index.Rows).Count
    PeriodicTransactionReportsInIndex = $ptrRows.Count
    AlreadyCapturedByReference = $ptrRows.Count - $pending.Count
    PendingPeriodicTransactionReports = $pending.Count
    BatchLimit = $MaxDocuments
    PlannedInThisBatch = $batch.Count
    Mode = if ($Download) { "private_local_capture" } else { "preview_only" }
    Imported = 0
    Duplicates = 0
    Failed = 0
    FailureClasses = @{}
    PersonLevelRecordsPrinted = $false
}

if ($Download) {
    if ($batch.Count -gt 0) {
        Initialize-PrivateDisclosureStore -Root $StoreRoot | Out-Null
    }

    $failureClasses = @{}
    for ($i = 0; $i -lt $batch.Count; $i++) {
        if ($i -gt 0 -and $DelayMilliseconds -gt 0) {
            Start-Sleep -Milliseconds $DelayMilliseconds
        }

        $row = $batch[$i]
        $sourceUrl = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{0}/{1}.pdf" -f $Year, $row.DocumentId
        $reportReference = "House:F05:{0}:{1}" -f $Year, $row.DocumentId
        $pdfBytes = $null
        try {
            $pdfBytes = Get-HousePtrPdfBytes -Year $Year -DocumentId $row.DocumentId
            $saved = Import-PrivateDisclosurePdfBytes `
                -SourceId F05 `
                -SourceUrl $sourceUrl `
                -Bytes $pdfBytes `
                -FilingDate $row.FilingDate `
                -ReportReference $reportReference `
                -StoreRoot $StoreRoot
            if ($saved.Result -eq "imported") {
                $result.Imported++
            }
            else {
                $result.Duplicates++
            }
        }
        catch {
            $result.Failed++
            $class = $_.Exception.GetType().Name
            if (-not $failureClasses.ContainsKey($class)) {
                $failureClasses[$class] = 0
            }
            $failureClasses[$class]++
        }
        finally {
            if ($null -ne $pdfBytes) {
                [Array]::Clear($pdfBytes, 0, $pdfBytes.Length)
            }
        }
    }
    $result.FailureClasses = $failureClasses
}

[pscustomobject]$result | ConvertTo-Json -Depth 6
