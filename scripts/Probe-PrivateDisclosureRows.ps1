[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet("F05")][string]$SourceId,
    [ValidateRange(1, 100)][int]$MaxDocuments = 25,
    [switch]$AcceptPrivateLocalProcessing,
    [string]$StoreRoot
)

$ErrorActionPreference = "Stop"
if (-not $AcceptPrivateLocalProcessing) {
    throw "Private document processing requires -AcceptPrivateLocalProcessing. The probe outputs aggregate extraction metadata only."
}

$pythonCommand = Get-Command -Name "python" -CommandType Application -ErrorAction Stop | Select-Object -First 1
$probeScript = Join-Path $PSScriptRoot "PrivatePtrRowProbe.py"
if (-not (Test-Path -LiteralPath $probeScript -PathType Leaf)) {
    throw "The local PTR row probe implementation is missing."
}
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))

Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force
$documentIds = @(Get-PrivateDisclosureDocumentIds -SourceId $SourceId -StoreRoot $StoreRoot | Select-Object -First $MaxDocuments)

$totals = [ordered]@{
    SourceId = $SourceId
    Store = "current-user DPAPI; local process only"
    DocumentsConsidered = $documentIds.Count
    DocumentsProbed = 0
    Rows = 0
    WithAmountRange = 0
    ByType = @{}
    FailedDocuments = 0
    PersonLevelContentPrinted = $false
    TextWasPersisted = $false
}
$byType = @{}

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
        $startInfo.Environment["PYTHONPATH"] = $repoRoot

        $process = [System.Diagnostics.Process]::new()
        $process.StartInfo = $startInfo
        if (-not $process.Start()) { throw "Local PTR row probe process could not be started." }

        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $encoded = [Convert]::ToBase64String($document.Bytes)
        $process.StandardInput.Write($encoded)
        $process.StandardInput.Close()
        $encoded = $null

        if (-not $process.WaitForExit(60000)) {
            $process.Kill($true)
            throw "Local PTR row probe exceeded its time limit."
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult().Trim()
        [void]$stderrTask.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw "Local PTR row probe failed with exit code $($process.ExitCode)." }

        $probe = ConvertFrom-Json -InputObject $stdout -AsHashtable
        $totals.DocumentsProbed++
        $totals.Rows += [int]$probe.rows
        $totals.WithAmountRange += [int]$probe.with_amount_range
        foreach ($key in @($probe.by_type.Keys)) {
            $name = [string]$key
            if (-not $byType.ContainsKey($name)) { $byType[$name] = 0 }
            $byType[$name] += [int]$probe.by_type[$key]
        }
        [Array]::Clear($document.Bytes, 0, $document.Bytes.Length)
    }
    catch {
        $totals.FailedDocuments++
    }
    finally {
        if ($null -ne $document -and $null -ne $document.Bytes -and $document.Bytes.Length -gt 0) {
            [Array]::Clear($document.Bytes, 0, $document.Bytes.Length)
        }
        $encoded = $null
        if ($null -ne $process) { $process.Dispose() }
    }
}

$totals.ByType = $byType
[pscustomobject]$totals | ConvertTo-Json -Depth 5
