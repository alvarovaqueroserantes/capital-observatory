[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
    [ValidateRange(1, 100)][int]$MaxDocuments = 25,
    [switch]$AcceptPrivateLocalProcessing,
    [string]$StoreRoot
)

$ErrorActionPreference = "Stop"
if (-not $AcceptPrivateLocalProcessing) {
    throw "Private document processing requires -AcceptPrivateLocalProcessing. The probe outputs aggregate extraction metadata only."
}

$pythonCommand = Get-Command -Name "python" -CommandType Application -ErrorAction Stop | Select-Object -First 1
$probeScript = Join-Path $PSScriptRoot "PrivatePdfProbe.py"
if (-not (Test-Path -LiteralPath $probeScript -PathType Leaf)) {
    throw "The local private PDF probe implementation is missing."
}
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))

Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force
$documentIds = @(Get-PrivateDisclosureDocumentIds -SourceId $SourceId -StoreRoot $StoreRoot | Select-Object -First $MaxDocuments)
$stateCounts = @{}
$totals = [ordered]@{
    SourceId = $SourceId
    Store = "current-user DPAPI; local process only"
    DocumentsConsidered = $documentIds.Count
    DocumentsProbed = 0
    Pages = 0
    PagesWithText = 0
    PagesWithoutText = 0
    PagesOcrText = 0
    TextCharacters = 0
    DocumentsWithAmendmentCues = 0
    DocumentsNeedingOcrOrManualReview = 0
    OcrEngagedDocuments = 0
    MixedTextManualReviewDocuments = 0
    FailedDocuments = 0
    StateCounts = @{}
    PersonLevelContentPrinted = $false
    TextWasPersisted = $false
}

foreach ($documentId in $documentIds) {
    $document = $null
    $process = $null
    try {
        $document = Get-PrivateDisclosureDocument -DocumentId $documentId -StoreRoot $StoreRoot
        $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
        $startInfo.FileName = $pythonCommand.Source
        $startInfo.ArgumentList.Add($probeScript)
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardInput = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        # Let the probe import observatory.ocr for the optional OCR fallback.
        $startInfo.Environment["PYTHONPATH"] = $repoRoot

        $process = [System.Diagnostics.Process]::new()
        $process.StartInfo = $startInfo
        if (-not $process.Start()) {
            throw "Local PDF probe process could not be started."
        }

        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        # This immutable base64 string cannot be securely zeroed; dropping the reference is best effort only.
        $encoded = [Convert]::ToBase64String($document.Bytes)
        $process.StandardInput.Write($encoded)
        $process.StandardInput.Close()
        $encoded = $null

        if (-not $process.WaitForExit(60000)) {
            $process.Kill($true)
            throw "Local PDF probe exceeded its time limit."
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult().Trim()
        [void]$stderrTask.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) {
            throw "Local PDF probe failed with exit code $($process.ExitCode)."
        }

        $probe = ConvertFrom-Json -InputObject $stdout -AsHashtable
        $expectedKeys = @("amendment_cue_pages", "analysis_complete", "blank_password_attempted", "ocr_engaged", "pages", "pages_ocr_text", "pages_with_text", "pages_without_text", "state", "text_characters") | Sort-Object
        $actualKeys = @($probe.Keys | Sort-Object)
        if (($expectedKeys -join ",") -ne ($actualKeys -join ",") -or
            $probe.state -notin @("text_layer_available", "ocr_or_manual_review_required", "mixed_text_manual_review", "invalid_or_oversized_pdf", "password_required", "page_limit_exceeded", "text_limit_exceeded", "pypdf_dependency_missing", "pdf_parse_failed", "input_limit_exceeded", "invalid_input") -or
            $probe.pages_without_text -lt 0 -or $probe.pages_with_text -lt 0 -or $probe.pages -lt 0 -or
            $probe.pages_without_text + $probe.pages_with_text -gt $probe.pages -or
            $probe.pages_ocr_text -lt 0 -or $probe.pages_ocr_text -gt $probe.pages_without_text -or
            $probe.ocr_engaged -isnot [bool]) {
            throw "Local PDF probe returned an unexpected metadata shape."
        }

        $totals.DocumentsProbed++
        $totals.Pages += [int]$probe.pages
        $totals.PagesWithText += [int]$probe.pages_with_text
        $totals.PagesWithoutText += [int]$probe.pages_without_text
        $totals.PagesOcrText += [int]$probe.pages_ocr_text
        if ($probe.ocr_engaged) { $totals.OcrEngagedDocuments++ }
        $totals.TextCharacters += [int]$probe.text_characters
        if ([int]$probe.amendment_cue_pages -gt 0) {
            $totals.DocumentsWithAmendmentCues++
        }
        if ($probe.state -in @("ocr_or_manual_review_required", "mixed_text_manual_review")) {
            $totals.DocumentsNeedingOcrOrManualReview++
        }
        if ($probe.state -eq "mixed_text_manual_review") {
            $totals.MixedTextManualReviewDocuments++
        }
        if ($probe.state -notin @("text_layer_available", "ocr_or_manual_review_required", "mixed_text_manual_review")) {
            $totals.FailedDocuments++
        }
        if (-not $stateCounts.ContainsKey([string]$probe.state)) {
            $stateCounts[[string]$probe.state] = 0
        }
        $stateCounts[[string]$probe.state]++
        [Array]::Clear($document.Bytes, 0, $document.Bytes.Length)
    }
    catch {
        $totals.FailedDocuments++
        if (-not $stateCounts.ContainsKey("local_probe_error")) {
            $stateCounts["local_probe_error"] = 0
        }
        $stateCounts["local_probe_error"]++
    }
    finally {
        if ($null -ne $document -and $null -ne $document.Bytes -and $document.Bytes.Length -gt 0) {
            [Array]::Clear($document.Bytes, 0, $document.Bytes.Length)
        }
        $encoded = $null
        if ($null -ne $process) {
            $process.Dispose()
        }
    }
}

$totals.StateCounts = $stateCounts
[pscustomobject]$totals | ConvertTo-Json -Depth 5
