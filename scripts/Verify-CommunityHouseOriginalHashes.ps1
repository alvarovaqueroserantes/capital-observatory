[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [switch]$AcceptPrivateLocalResearch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $AcceptPrivateLocalResearch) {
    throw "Pass -AcceptPrivateLocalResearch to confirm private, local-only use of the disclosure records."
}
if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    throw "LOCALAPPDATA is unavailable; no verification was started."
}
$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($null -eq $uv) {
    throw "The local uv executable is required to read the in-memory Parquet sample."
}

$localRoot = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "CapitalObservatory\community-comparisons"))
$repositoryRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$repositoryPrefix = $repositoryRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if ($localRoot.StartsWith($repositoryPrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
    $localRoot.StartsWith("\\", [System.StringComparison]::Ordinal) -or
    $localRoot.StartsWith("//", [System.StringComparison]::Ordinal)) {
    throw "The aggregate output directory must be local and outside the repository."
}

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
if ($null -eq $identity.User) { throw "The current Windows user could not be identified." }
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
if ($LASTEXITCODE -ne 0) { throw "The local comparison directory could not be restricted to this Windows user." }

$outputStamp = [DateTimeOffset]::UtcNow.ToString("yyyyMMdd-HHmmss-fffffff", [System.Globalization.CultureInfo]::InvariantCulture)
$outputPath = Join-Path $localRoot "r04-house-original-hash-sample-$outputStamp.json"
$pythonScript = Join-Path $PSScriptRoot "Verify-CommunityHouseOriginalHashes.py"
$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $uv.Source
$startInfo.UseShellExecute = $false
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
    if (-not $process.Start()) { throw "The local sample-verification process did not start." }
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $null = $stderrTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
        throw "The local sample verification failed (exit $($process.ExitCode)); no filing IDs or report contents were printed."
    }
    if ($stdout -notmatch '"result"\s*:\s*"written"') {
        throw "The local sample verification did not confirm its aggregate-only output."
    }
    Write-Output "Aggregate House original-hash sample saved locally: $outputPath"
    Write-Output "Report bytes, filing identifiers, and person-level fields were not persisted or sent to PostgreSQL/MCP."
}
finally {
    $process.Dispose()
}
