[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [switch]$AcceptPrivateLocalResearch,

    [ValidateRange(2008, 2100)]
    [int]$StartYear = 2008,

    [ValidateRange(2008, 2100)]
    [int]$EndYear = [datetime]::UtcNow.Year,

    [ValidateRange(0, 10000)]
    [int]$DelayMilliseconds = 1000
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $AcceptPrivateLocalResearch) {
    throw "Pass -AcceptPrivateLocalResearch to confirm that reports are used only for private local research."
}
if ($StartYear -gt $EndYear -or $EndYear -gt [datetime]::UtcNow.Year) {
    throw "The House index year range is invalid."
}
if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    throw "LOCALAPPDATA is unavailable; no comparison was started."
}

$localRoot = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "CapitalObservatory\community-comparisons"))
$repositoryRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$repositoryPrefix = $repositoryRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if ($localRoot.StartsWith($repositoryPrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
    $localRoot.StartsWith("\\", [System.StringComparison]::Ordinal) -or
    $localRoot.StartsWith("//", [System.StringComparison]::Ordinal)) {
    throw "The comparison output path must be local and outside the repository."
}

Import-Module (Join-Path $PSScriptRoot "HouseDisclosureSource.psm1") -Force
$years = [System.Collections.Generic.List[object]]::new()
for ($year = $StartYear; $year -le $EndYear; $year++) {
    try {
        $index = Get-HouseAnnualDisclosureRows -Year $year
        $documentIds = @(
            $index.Rows |
                Where-Object { $_.FilingType -ceq "P" } |
                ForEach-Object { [string]$_.DocumentId }
        )
        $years.Add([ordered]@{
            year = $year
            status = "index_read"
            documentIds = $documentIds
        })
    }
    catch {
        $years.Add([ordered]@{
            year = $year
            status = "error"
            documentIds = @()
        })
    }
    if ($year -lt $EndYear -and $DelayMilliseconds -gt 0) {
        Start-Sleep -Milliseconds $DelayMilliseconds
    }
}

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
if ($null -eq $identity.User) {
    throw "The current Windows user could not be identified."
}
[System.IO.Directory]::CreateDirectory($localRoot) | Out-Null
$cursor = [System.IO.DirectoryInfo]::new($localRoot)
while ($null -ne $cursor) {
    if (Test-Path -LiteralPath $cursor.FullName) {
        $item = Get-Item -LiteralPath $cursor.FullName -Force
        if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "The local comparison path may not pass through a symbolic link or reparse point."
        }
    }
    if ($cursor.FullName.Equals($env:LOCALAPPDATA, [System.StringComparison]::OrdinalIgnoreCase)) { break }
    $cursor = $cursor.Parent
}
$aclGrant = "*$($identity.User.Value):(OI)(CI)F"
& "$env:SystemRoot\System32\icacls.exe" $localRoot /inheritance:r /grant:r $aclGrant /Q *> $null
if ($LASTEXITCODE -ne 0) {
    throw "The local comparison directory could not be restricted to the current Windows user."
}

$observedAt = [DateTimeOffset]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", [System.Globalization.CultureInfo]::InvariantCulture)
$handoff = [ordered]@{
    schemaVersion = "house-ptr-index-identifiers/v1"
    observedAt = $observedAt
    years = @($years.ToArray())
}
$handoffJson = ConvertTo-Json -InputObject $handoff -Depth 6 -Compress

$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($null -eq $uv) {
    throw "The local uv executable is required to run the in-memory Parquet reader. No source rows were downloaded."
}
$outputStamp = [DateTimeOffset]::UtcNow.ToString("yyyyMMdd-HHmmss-fffffff", [System.Globalization.CultureInfo]::InvariantCulture)
$outputPath = Join-Path $localRoot "house-r04-comparison-$outputStamp.json"
$pythonScript = Join-Path $PSScriptRoot "Compare-CommunityHouseFilings.py"
$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $uv.Source
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardInput = $true
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
foreach ($argument in @(
    "run", "--no-project", "--with", "pyarrow>=19,<25", "--", "python", $pythonScript,
    "--output-path", $outputPath
)) {
    [void]$startInfo.ArgumentList.Add($argument)
}

$process = [System.Diagnostics.Process]::new()
$process.StartInfo = $startInfo
try {
    if (-not $process.Start()) { throw "The local comparison process did not start." }
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.StandardInput.Write($handoffJson)
    $process.StandardInput.Close()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $stderr = $stderrTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
        throw "The local comparison failed (exit $($process.ExitCode)). No filing identifiers or source rows were printed."
    }
    if ($stdout -notmatch '"result"\s*:\s*"written"') {
        throw "The local comparison did not confirm its aggregate-only output."
    }
    Write-Output "Aggregate House-index comparison saved locally: $outputPath"
    Write-Output "No political source rows or filing identifiers were written to the repository, PostgreSQL, or MCP."
}
finally {
    $process.Dispose()
    $handoffJson = $null
    $years.Clear()
}
