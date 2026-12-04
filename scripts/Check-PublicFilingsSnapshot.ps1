[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [switch]$AcceptPrivateLocalResearch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $AcceptPrivateLocalResearch) {
    throw "Pass -AcceptPrivateLocalResearch to confirm that only public aggregate metadata is checked locally."
}
if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    throw "LOCALAPPDATA is unavailable; no metadata report was written."
}
$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($null -eq $uv) { throw "The local uv executable is required to run the metadata-only checker." }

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
if ($LASTEXITCODE -ne 0) { throw "The local metadata directory could not be restricted to this Windows user." }

$outputStamp = [DateTimeOffset]::UtcNow.ToString("yyyyMMdd-HHmmss-fffffff", [System.Globalization.CultureInfo]::InvariantCulture)
$outputPath = Join-Path $localRoot "public-filings-metadata-$outputStamp.json"
$pythonScript = Join-Path $PSScriptRoot "Check-PublicFilingsSnapshot.py"
$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = $uv.Source
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
foreach ($argument in @("run", "--no-project", "--", "python", $pythonScript, "--output-path", $outputPath)) {
    [void]$startInfo.ArgumentList.Add($argument)
}

$process = [System.Diagnostics.Process]::new()
$process.StartInfo = $startInfo
try {
    if (-not $process.Start()) { throw "The metadata-check process did not start." }
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $null = $stderrTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $outputPath -PathType Leaf)) {
        throw "The local metadata check failed (exit $($process.ExitCode)); no part keys or feed rows were printed."
    }
    if ($stdout -notmatch '"result"\s*:\s*"written"') { throw "The checker did not confirm aggregate-only output." }
    Write-Output "Public Filings aggregate metadata saved locally: $outputPath"
    Write-Output "No feed parts or transaction rows were downloaded."
}
finally {
    $process.Dispose()
}
