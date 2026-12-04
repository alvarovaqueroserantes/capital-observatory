param([switch]$VerifyRestore)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
$compose = Join-Path $root 'infra/compose.yaml'
. (Join-Path $PSScriptRoot 'Compose.ps1')
$ageExe = Join-Path $env:LOCALAPPDATA 'Programs\age\age\age.exe'
$ageKeygen = Join-Path $env:LOCALAPPDATA 'Programs\age\age\age-keygen.exe'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Local services are not initialized.' }
if (-not (Test-Path -LiteralPath $ageExe)) { throw 'Install age from its official release first.' }
$keyDir = Join-Path $env:USERPROFILE '.capital-observatory'
$keyPath = Join-Path $keyDir 'age-key.txt'
if (-not (Test-Path -LiteralPath $keyPath)) {
    New-Item -ItemType Directory -Force -Path $keyDir | Out-Null
    & $ageKeygen -o $keyPath 2>$null
    $acl = Get-Acl -LiteralPath $keyPath
    $acl.SetAccessRuleProtection($true, $false)
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule($user, 'FullControl', 'Allow')))
    Set-Acl -LiteralPath $keyPath -AclObject $acl
    Write-Output 'Created the private backup key. Save an offline copy outside this computer.'
}
$recipient = (& $ageKeygen -y $keyPath).Trim()
$backupDir = Join-Path $root 'backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dbContainer = Get-ComposeContainerId -Service db -ComposeArguments @('--env-file', $envPath, '-f', $compose)
$created = @()
foreach ($database in @('observatory', 'windmill')) {
    $dump = Join-Path $backupDir "$stamp-$database.dump"
    $encrypted = "$dump.age"
    try {
        Invoke-Compose --env-file $envPath -f $compose exec -T db pg_dump -U postgres -d $database -Fc -f "/tmp/$database.dump"
        if ($LASTEXITCODE -ne 0) { throw "pg_dump failed for $database." }
        Invoke-Engine cp "${dbContainer}:/tmp/$database.dump" $dump
        if ($LASTEXITCODE -ne 0) { throw "Container copy failed for $database." }
        & $ageExe -r $recipient -o $encrypted $dump
        if ($LASTEXITCODE -ne 0) { throw "Encryption failed for $database." }
        $created += $encrypted
    } finally {
        if (Test-Path -LiteralPath $dump) { Remove-Item -LiteralPath $dump -Force }
    }
    if ($VerifyRestore) {
        $check = Join-Path $backupDir "$stamp-$database-check.dump"
        $restoreDb = "restore_$($database)_$((Get-Date -Format 'yyyyMMddHHmmss'))"
        try {
            & $ageExe -d -i $keyPath -o $check $encrypted
            if ($LASTEXITCODE -ne 0) { throw "Decryption failed for $database." }
            Invoke-Engine cp $check "${dbContainer}:/tmp/$database-check.dump"
            if ($LASTEXITCODE -ne 0) { throw "Restore-test upload failed for $database." }
            Invoke-Compose --env-file $envPath -f $compose exec -T db createdb -U postgres $restoreDb
            if ($LASTEXITCODE -ne 0) { throw 'Could not create isolated restore-test database.' }
            try {
                Invoke-Compose --env-file $envPath -f $compose exec -T db pg_restore -U postgres -d $restoreDb "/tmp/$database-check.dump"
                if ($LASTEXITCODE -ne 0) { throw "Restore failed for $database." }
                $table = if ($database -eq 'observatory') { 'source_registry' } else { 'workspace' }
                Invoke-Compose --env-file $envPath -f $compose exec -T db psql -U postgres -d $restoreDb -Atqc "SELECT count(*) FROM $table" | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Restored $database query failed." }
                Write-Output "Encrypted $database backup restored into an isolated database."
            } finally {
                Invoke-Compose --env-file $envPath -f $compose exec -T db dropdb -U postgres $restoreDb
            }
        } finally {
            if (Test-Path -LiteralPath $check) { Remove-Item -LiteralPath $check -Force }
        }
    }
}
$archive = Join-Path $backupDir "$stamp-originals.tar"
$originalsRoot = Join-Path $root 'data/originals'
try {
    tar -cf $archive -C (Join-Path $root 'data') originals
    if ($LASTEXITCODE -ne 0) { throw 'Original document archive failed.' }
    $encryptedArchive = "$archive.age"
    & $ageExe -r $recipient -o $encryptedArchive $archive
    if ($LASTEXITCODE -ne 0) { throw 'Original archive encryption failed.' }
    $created += $encryptedArchive
} finally {
    if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive -Force }
}

if ($VerifyRestore) {
    $archiveCheck = Join-Path $backupDir "$stamp-originals-check.tar"
    $restoreRoot = Join-Path $backupDir "$stamp-originals-restore"
    $backupRootFull = [System.IO.Path]::GetFullPath($backupDir)
    $restoreRootFull = [System.IO.Path]::GetFullPath($restoreRoot)
    $prefix = $backupRootFull.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if (-not $restoreRootFull.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Original restore-test path escaped the backups directory.'
    }
    New-Item -ItemType Directory -Force -Path $restoreRootFull | Out-Null
    try {
        & $ageExe -d -i $keyPath -o $archiveCheck $encryptedArchive
        if ($LASTEXITCODE -ne 0) { throw 'Original archive decryption failed.' }
        tar -xf $archiveCheck -C $restoreRootFull
        if ($LASTEXITCODE -ne 0) { throw 'Original archive extraction failed.' }
        $restoredOriginals = Join-Path $restoreRootFull 'originals'
        $sourceFiles = @(Get-ChildItem -LiteralPath $originalsRoot -Recurse -File -Force)
        $restoredFiles = @(Get-ChildItem -LiteralPath $restoredOriginals -Recurse -File -Force)
        if ($sourceFiles.Count -ne $restoredFiles.Count) { throw 'Original archive file count does not match.' }
        foreach ($sourceFile in $sourceFiles) {
            $relative = $sourceFile.FullName.Substring($originalsRoot.Length).TrimStart('\','/')
            $restoredPath = Join-Path $restoredOriginals $relative
            if (-not (Test-Path -LiteralPath $restoredPath -PathType Leaf)) {
                throw "Original file is absent from restore test: $relative"
            }
            $sourceHash = (Get-FileHash -LiteralPath $sourceFile.FullName -Algorithm SHA256).Hash
            $restoredHash = (Get-FileHash -LiteralPath $restoredPath -Algorithm SHA256).Hash
            if ($sourceHash -ne $restoredHash) { throw "Original file hash mismatch: $relative" }
        }
        Write-Output "Encrypted original archive restored and SHA-256 checked for $($sourceFiles.Count) files."
    } finally {
        if (Test-Path -LiteralPath $archiveCheck) { Remove-Item -LiteralPath $archiveCheck -Force }
        if (Test-Path -LiteralPath $restoreRootFull) { Remove-Item -LiteralPath $restoreRootFull -Recurse -Force }
    }
}

$manifestPath = Join-Path $backupDir "$stamp-manifest.json"
$fileManifest = foreach ($encryptedFile in $created) {
    [pscustomobject]@{
        name = [System.IO.Path]::GetFileName($encryptedFile)
        bytes = (Get-Item -LiteralPath $encryptedFile).Length
        sha256 = (Get-FileHash -LiteralPath $encryptedFile -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
$originalInventory = foreach ($original in Get-ChildItem -LiteralPath $originalsRoot -Recurse -File -Force) {
    [pscustomobject]@{
        path = $original.FullName.Substring($originalsRoot.Length).TrimStart('\','/')
        bytes = $original.Length
        sha256 = (Get-FileHash -LiteralPath $original.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}
$manifest = [pscustomobject]@{
    version = 1
    createdAt = (Get-Date).ToUniversalTime().ToString('o')
    backupStamp = $stamp
    encryption = 'age'
    files = @($fileManifest)
    originals = @($originalInventory)
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $manifestPath -Encoding utf8
Write-Output "Encrypted backups created: $($created -join ', ')"
Write-Output "Backup manifest created: $manifestPath"
