param(
    [string]$Remote = 'gdrive:',
    [string]$RemoteDirectory = 'Capital-Observatory-Private/EncryptedBackups',
    [string]$ManifestPath
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$backupDir = Join-Path $root 'backups'
$backupRootFull = [System.IO.Path]::GetFullPath($backupDir)
$rcloneCommand = Get-Command rclone -ErrorAction Stop

if (-not $ManifestPath) {
    $latest = Get-ChildItem -LiteralPath $backupDir -Filter '*-manifest.json' -File |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $latest) { throw 'No local backup manifest was found.' }
    $ManifestPath = $latest.FullName
}
$manifestFile = Get-Item -LiteralPath $ManifestPath
$manifest = Get-Content -LiteralPath $manifestFile.FullName -Raw | ConvertFrom-Json
if ($manifest.version -ne 1 -or $manifest.encryption -ne 'age' -or -not $manifest.files) {
    throw 'Backup manifest is invalid or does not describe an encrypted backup set.'
}

$remoteBase = $Remote.TrimEnd('/')
$remotePath = "$remoteBase/$($RemoteDirectory.Trim('/'))"
& $rcloneCommand.Source mkdir $remotePath
if ($LASTEXITCODE -ne 0) { throw 'Could not create the off-site backup directory.' }

$temporary = Join-Path $backupDir "offsite-verify-$($manifest.backupStamp)"
$temporaryFull = [System.IO.Path]::GetFullPath($temporary)
$prefix = $backupRootFull.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if (-not $temporaryFull.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'Off-site verification path escaped the backups directory.'
}
New-Item -ItemType Directory -Force -Path $temporaryFull | Out-Null

try {
    $files = @($manifest.files) + @([pscustomobject]@{
        name = $manifestFile.Name
        bytes = $manifestFile.Length
        sha256 = (Get-FileHash -LiteralPath $manifestFile.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    })
    foreach ($entry in $files) {
        if ([System.IO.Path]::GetFileName($entry.name) -ne $entry.name) {
            throw 'Manifest contains an unsafe filename.'
        }
        $localPath = if ($entry.name -eq $manifestFile.Name) {
            $manifestFile.FullName
        } else {
            Join-Path $backupDir $entry.name
        }
        if (-not (Test-Path -LiteralPath $localPath -PathType Leaf)) {
            throw "Manifest backup file is missing: $($entry.name)"
        }
        $localHash = (Get-FileHash -LiteralPath $localPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($localHash -ne $entry.sha256.ToLowerInvariant()) {
            throw "Local backup hash does not match the manifest: $($entry.name)"
        }

        $target = "$remotePath/$($entry.name)"
        $download = Join-Path $temporaryFull $entry.name
        & $rcloneCommand.Source copyto --immutable $localPath $target
        $uploadExit = $LASTEXITCODE
        if ($uploadExit -ne 0) {
            if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download -Force }
            & $rcloneCommand.Source copyto $target $download
            if ($LASTEXITCODE -ne 0) { throw "Could not upload or read back $($entry.name)." }
        } else {
            & $rcloneCommand.Source copyto $target $download
            if ($LASTEXITCODE -ne 0) { throw "Uploaded file could not be read back: $($entry.name)" }
        }
        $remoteHash = (Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($remoteHash -ne $localHash) { throw "Off-site SHA-256 verification failed: $($entry.name)" }
        Write-Output "Verified off-site copy: $($entry.name)"
    }
    Write-Output "Encrypted backup set verified in $remotePath"
    Write-Output 'The private age key is intentionally not uploaded by this script.'
} finally {
    if (Test-Path -LiteralPath $temporaryFull) {
        Remove-Item -LiteralPath $temporaryFull -Recurse -Force
    }
}
