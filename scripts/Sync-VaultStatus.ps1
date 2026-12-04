param(
    [string]$RepositoryPath = (Split-Path $PSScriptRoot -Parent),
    [string]$VaultProjectPath
)

$ErrorActionPreference = 'Stop'
if (-not $VaultProjectPath) {
    throw "Provide -VaultProjectPath (the folder that holds 'Repository Status Template.md')."
}
if (-not (Test-Path -LiteralPath (Join-Path $RepositoryPath '.git'))) {
    throw "Repository not found: $RepositoryPath"
}
if (-not (Test-Path -LiteralPath $VaultProjectPath)) {
    throw "Vault project folder not found: $VaultProjectPath"
}

$gitHead = (& git -C $RepositoryPath rev-parse --short HEAD 2>$null)
if ($LASTEXITCODE -ne 0) { throw 'Could not read Git revision.' }
$gitBranch = (& git -C $RepositoryPath branch --show-current 2>$null)
$gitStatus = (& git -C $RepositoryPath status --porcelain 2>$null)
$gitRemote = (& git -C $RepositoryPath remote get-url origin 2>$null)
$remoteExitCode = $LASTEXITCODE
$gitMessage = (& git -C $RepositoryPath log -1 --pretty=%s 2>$null)

$templatePath = Join-Path $VaultProjectPath 'Repository Status Template.md'
if (-not (Test-Path -LiteralPath $templatePath)) {
    throw "Vault status template not found: $templatePath"
}
$body = [System.IO.File]::ReadAllText($templatePath)
$pendingChanges = @($gitStatus | Where-Object { $_ }).Count
$remoteText = if ($remoteExitCode -eq 0 -and $gitRemote) { $gitRemote } else { '-' }
$values = @{
    '{{updated}}' = (Get-Date -Format yyyy-MM-dd)
    '{{generated_at}}' = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz')
    '{{remote}}' = $remoteText
    '{{branch}}' = $gitBranch
    '{{revision}}' = $gitHead
    '{{last_commit}}' = $gitMessage
    '{{pending_changes}}' = [string]$pendingChanges
}
foreach ($key in $values.Keys) {
    $body = $body.Replace($key, $values[$key])
}

$target = Join-Path $VaultProjectPath 'Repository Status.md'
$temp = "$target.tmp"
[System.IO.File]::WriteAllText($temp, $body, [System.Text.UTF8Encoding]::new($false))
Move-Item -LiteralPath $temp -Destination $target -Force
Write-Output $target
