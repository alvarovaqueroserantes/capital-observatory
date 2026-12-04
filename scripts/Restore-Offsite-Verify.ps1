param(
    [string]$Remote = 'gdrive:',
    [string]$RemoteDirectory = 'Capital-Observatory-Private/EncryptedBackups',
    [string]$ManifestName
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
$compose = Join-Path $root 'infra/compose.yaml'
. (Join-Path $PSScriptRoot 'Compose.ps1')
$backupDir = Join-Path $root 'backups'
$ageExe = Join-Path $env:LOCALAPPDATA 'Programs\age\age\age.exe'
$keyPath = Join-Path $env:USERPROFILE '.capital-observatory\age-key.txt'
$rcloneCommand = Get-Command rclone -ErrorAction Stop
if (-not (Test-Path -LiteralPath $envPath) -or -not (Test-Path -LiteralPath $ageExe) -or -not (Test-Path -LiteralPath $keyPath)) {
    throw 'Local Compose configuration or age recovery key is missing.'
}
$remoteBase = $Remote.TrimEnd('/')
$remotePath = "$remoteBase/$($RemoteDirectory.Trim('/'))"

if (-not $ManifestName) {
    $manifests = @(& $rcloneCommand.Source lsf $remotePath --files-only)
    if ($LASTEXITCODE -ne 0) { throw 'Could not list the off-site backup directory.' }
    $ManifestName = $manifests | Where-Object { $_ -match '^\d{8}-\d{6}-manifest\.json$' } |
        Sort-Object -Descending | Select-Object -First 1
}
if (-not $ManifestName -or [System.IO.Path]::GetFileName($ManifestName) -ne $ManifestName) {
    throw 'No safe backup manifest was found on the off-site remote.'
}

$backupRootFull = [System.IO.Path]::GetFullPath($backupDir)
$temporary = Join-Path $backupDir "offsite-restore-$([System.IO.Path]::GetFileNameWithoutExtension($ManifestName))"
$temporaryFull = [System.IO.Path]::GetFullPath($temporary)
$prefix = $backupRootFull.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
if (-not $temporaryFull.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'Off-site restore path escaped the backups directory.'
}
New-Item -ItemType Directory -Force -Path $temporaryFull | Out-Null
$dbContainer = Get-ComposeContainerId -Service db -ComposeArguments @('--env-file', $envPath, '-f', $compose)
$createdDatabases = @()
$containerTemps = @()

try {
    $manifestLocal = Join-Path $temporaryFull $ManifestName
    & $rcloneCommand.Source copyto "$remotePath/$ManifestName" $manifestLocal
    if ($LASTEXITCODE -ne 0) { throw 'Could not download the off-site backup manifest.' }
    $manifest = Get-Content -LiteralPath $manifestLocal -Raw | ConvertFrom-Json
    if ($manifest.version -ne 1 -or $manifest.encryption -ne 'age' -or
        $manifest.backupStamp -notmatch '^\d{8}-\d{6}$' -or -not $manifest.files -or -not $manifest.originals) {
        throw 'Off-site manifest is incomplete or invalid.'
    }

    foreach ($entry in $manifest.files) {
        if ([System.IO.Path]::GetFileName($entry.name) -ne $entry.name) { throw 'Unsafe backup filename in manifest.' }
        $encryptedPath = Join-Path $temporaryFull $entry.name
        & $rcloneCommand.Source copyto "$remotePath/$($entry.name)" $encryptedPath
        if ($LASTEXITCODE -ne 0) { throw "Could not download $($entry.name)." }
        $encryptedHash = (Get-FileHash -LiteralPath $encryptedPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($encryptedHash -ne $entry.sha256.ToLowerInvariant()) { throw "Remote backup hash mismatch: $($entry.name)" }

        if ($entry.name -match '-(observatory|windmill)\.dump\.age$') {
            $database = $Matches[1]
            $dumpPath = Join-Path $temporaryFull "$($manifest.backupStamp)-$database.dump"
            & $ageExe -d -i $keyPath -o $dumpPath $encryptedPath
            if ($LASTEXITCODE -ne 0) { throw "Could not decrypt the $database database backup." }
            $containerFile = "/tmp/offsite-$($manifest.backupStamp)-$database.dump"
            Invoke-Engine cp $dumpPath "${dbContainer}:$containerFile"
            if ($LASTEXITCODE -ne 0) { throw "Could not stage the $database restore test." }
            $containerTemps += $containerFile
            $restoreDb = "restore_${database}_$($manifest.backupStamp.Replace('-', ''))"
            Invoke-Compose --env-file $envPath -f $compose exec -T db createdb -U postgres $restoreDb
            if ($LASTEXITCODE -ne 0) { throw "Could not create the isolated $database restore database." }
            $createdDatabases += $restoreDb
            Invoke-Compose --env-file $envPath -f $compose exec -T db pg_restore -U postgres -d $restoreDb $containerFile
            if ($LASTEXITCODE -ne 0) { throw "Could not restore the off-site $database backup." }
            $table = if ($database -eq 'observatory') { 'source_registry' } else { 'workspace' }
            Invoke-Compose --env-file $envPath -f $compose exec -T db psql -U postgres -d $restoreDb -Atqc "SELECT count(*) FROM $table" | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "Restored $database database could not be queried." }
            Write-Output "Off-site $database backup restored and queried in an isolated database."
        } elseif ($entry.name -match '-originals\.tar\.age$') {
            $archivePath = Join-Path $temporaryFull "$($manifest.backupStamp)-originals.tar"
            & $ageExe -d -i $keyPath -o $archivePath $encryptedPath
            if ($LASTEXITCODE -ne 0) { throw 'Could not decrypt the off-site originals archive.' }
            $restoreRoot = Join-Path $temporaryFull 'originals-restore'
            New-Item -ItemType Directory -Force -Path $restoreRoot | Out-Null
            $archiveEntries = @(& tar -tf $archivePath)
            if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the off-site originals archive.' }
            foreach ($archiveEntry in $archiveEntries) {
                $normalizedEntry = $archiveEntry.Replace('\','/')
                if ([System.IO.Path]::IsPathRooted($archiveEntry) -or
                    -not $normalizedEntry.StartsWith('originals/', [System.StringComparison]::Ordinal) -or
                    $normalizedEntry -match '(^|/)\.\.(/|$)') {
                    throw 'The off-site archive contains an unsafe path.'
                }
            }
            tar -xf $archivePath -C $restoreRoot
            if ($LASTEXITCODE -ne 0) { throw 'Could not extract the off-site originals archive.' }
            $restoredOriginals = Join-Path $restoreRoot 'originals'
            $expectedFiles = @($manifest.originals)
            $restoredFiles = @(Get-ChildItem -LiteralPath $restoredOriginals -Recurse -File -Force)
            if ($expectedFiles.Count -ne $restoredFiles.Count) { throw 'Off-site originals file count does not match the manifest.' }
            foreach ($original in $expectedFiles) {
                if ([System.IO.Path]::IsPathRooted($original.path) -or $original.path -match '(^|[\\/])\.\.([\\/]|$)') {
                    throw 'Unsafe original path in manifest.'
                }
                $restoredPath = Join-Path $restoredOriginals $original.path
                if (-not (Test-Path -LiteralPath $restoredPath -PathType Leaf)) {
                    throw "Original is missing from the off-site restore: $($original.path)"
                }
                $restoredHash = (Get-FileHash -LiteralPath $restoredPath -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($restoredHash -ne $original.sha256.ToLowerInvariant()) {
                    throw "Off-site original SHA-256 mismatch: $($original.path)"
                }
            }
            Write-Output "Off-site originals archive restored and SHA-256 checked for $($expectedFiles.Count) files."
        } else {
            throw "Unexpected file type in off-site manifest: $($entry.name)"
        }
    }
    Write-Output "Off-site restore verification passed for backup set $($manifest.backupStamp)."
    Write-Output 'This test uses the local age key; keep its recovery copy outside this computer.'
} finally {
    foreach ($database in $createdDatabases) {
        Invoke-Compose --env-file $envPath -f $compose exec -T db dropdb -U postgres $database
    }
    foreach ($containerFile in $containerTemps) {
        Invoke-Engine exec $dbContainer rm -f $containerFile
    }
    if (Test-Path -LiteralPath $temporaryFull) {
        Remove-Item -LiteralPath $temporaryFull -Recurse -Force
    }
}
