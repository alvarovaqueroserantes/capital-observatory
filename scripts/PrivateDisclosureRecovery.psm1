Set-StrictMode -Version Latest

$script:PrivateDisclosureRecoveryFormat = "CO-PRIVATE-DISCLOSURE-RECOVERY"
$script:PrivateDisclosureRecoveryVersion = 1
$script:PrivateDisclosureRecoveryKdf = "PBKDF2-HMAC-SHA256"
$script:PrivateDisclosureRecoveryIterations = 600000
$script:PrivateDisclosureRecoverySaltBytes = 16
$script:PrivateDisclosureRecoveryNonceBytes = 12
$script:PrivateDisclosureRecoveryTagBytes = 16
$script:PrivateDisclosureRecoveryKeyBytes = 32
$script:PrivateDisclosureRecoveryMaxDocuments = 10000
$script:PrivateDisclosureRecoveryMaxManifestBytes = 64MB
$script:PrivateDisclosureRecoveryMaxPdfBytes = 100MB
$script:PrivateDisclosureRecoveryMaxTotalPdfBytes = 20GB
$script:PrivateDisclosureStoreEntropy = [System.Text.Encoding]::UTF8.GetBytes("CapitalObservatory.PrivateDisclosureStore.v1")

if ($null -eq ("CapitalObservatory.PrivateDisclosureRecoveryPathNative" -as [type])) {
    Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace CapitalObservatory {
    public static class PrivateDisclosureRecoveryPathNative {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, EntryPoint = "CreateFileW", SetLastError = true)]
        public static extern SafeFileHandle CreateFile(
            string path,
            uint desiredAccess,
            uint shareMode,
            System.IntPtr securityAttributes,
            uint creationDisposition,
            uint flagsAndAttributes,
            System.IntPtr templateFile);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, EntryPoint = "GetFinalPathNameByHandleW", SetLastError = true)]
        public static extern uint GetFinalPathNameByHandle(
            SafeFileHandle file,
            StringBuilder path,
            uint pathLength,
            uint flags);

    }
}
'@ -ErrorAction Stop | Out-Null
}

if ($null -eq ("CapitalObservatory.PrivateDisclosureRecoveryAliasNative" -as [type])) {
    Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
using System.Text;

namespace CapitalObservatory {
    public static class PrivateDisclosureRecoveryAliasNative {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, EntryPoint = "GetShortPathNameW", SetLastError = true)]
        public static extern uint GetShortPathName(
            string longPath,
            StringBuilder shortPath,
            uint bufferLength);
    }
}
'@ -ErrorAction Stop | Out-Null
}

function Assert-PrivateDisclosureRecoveryWindows {
    if (-not $IsWindows) {
        throw "Private disclosure recovery requires Windows DPAPI and Windows file permissions."
    }
    if ($PSVersionTable.PSVersion.Major -lt 7 -or
        ($PSVersionTable.PSVersion.Major -eq 7 -and $PSVersionTable.PSVersion.Minor -lt 5)) {
        throw "Private disclosure recovery requires PowerShell 7.5 or newer."
    }
    if ($null -eq [type]::GetType("System.Security.Cryptography.ProtectedData, System.Security.Cryptography.ProtectedData", $false)) {
        throw "Windows DPAPI is unavailable in this PowerShell runtime."
    }
}

function Get-PrivateDisclosureRecoveryStoreModule {
    $modulePath = Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1"
    if (-not (Test-Path -LiteralPath $modulePath -PathType Leaf)) {
        throw "The private disclosure store module is unavailable."
    }
    Import-Module $modulePath -ErrorAction Stop -PassThru
}

function Convert-SecureStringToPrivateDisclosureRecoveryBytes {
    [CmdletBinding()]
    param([Parameter(Mandatory)][System.Security.SecureString]$SecureString)

    if ($SecureString.Length -lt 16) {
        throw "Use a recovery passphrase with at least 16 characters."
    }

    $pointer = [IntPtr]::Zero
    $characters = [char[]]::new($SecureString.Length)
    try {
        $pointer = [System.Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($SecureString)
        [System.Runtime.InteropServices.Marshal]::Copy($pointer, $characters, 0, $characters.Length)
        $bytes = [System.Text.UTF8Encoding]::new($false, $true).GetBytes($characters)
        return ,$bytes
    }
    finally {
        [Array]::Clear($characters, 0, $characters.Length)
        if ($pointer -ne [IntPtr]::Zero) {
            [System.Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($pointer)
        }
    }
}

function Test-PrivateDisclosureRecoveryByteEquality {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][byte[]]$Left,
        [Parameter(Mandatory)][byte[]]$Right
    )

    if ($Left.Length -ne $Right.Length) {
        return $false
    }
    return [System.Security.Cryptography.CryptographicOperations]::FixedTimeEquals($Left, $Right)
}

function Clear-PrivateDisclosureRecoveryBytes {
    param([AllowNull()][byte[]]$Bytes)
    if ($null -ne $Bytes -and $Bytes.Length -gt 0) {
        [Array]::Clear($Bytes, 0, $Bytes.Length)
    }
}

function Get-PrivateDisclosureRecoverySha256 {
    param([Parameter(Mandatory)][byte[]]$Bytes)
    $algorithm = [System.Security.Cryptography.SHA256]::Create()
    try {
        return [Convert]::ToHexString($algorithm.ComputeHash($Bytes)).ToLowerInvariant()
    }
    finally {
        $algorithm.Dispose()
    }
}

function ConvertFrom-PrivateDisclosureRecoveryHex {
    param([Parameter(Mandatory)][ValidatePattern("^[0-9a-f]{64}$")][string]$Hex)
    $bytes = [byte[]]::new(32)
    for ($index = 0; $index -lt $bytes.Length; $index++) {
        $bytes[$index] = [Convert]::ToByte($Hex.Substring($index * 2, 2), 16)
    }
    return ,$bytes
}

function Get-PrivateDisclosureRecoveryRepositoryRoot {
    [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
}

function Assert-PrivateDisclosureRecoveryLocalPath {
    param([Parameter(Mandatory)][string]$Path)

    $fullPath = [System.IO.Path]::GetFullPath($Path)
    if ($fullPath.StartsWith("\\", [System.StringComparison]::Ordinal) -or
        $fullPath.StartsWith("//", [System.StringComparison]::Ordinal)) {
        throw "Private disclosure recovery paths must use a local volume, not a network share."
    }

    if ($IsWindows) {
        $root = [System.IO.Path]::GetPathRoot($fullPath)
        if ($root -match "^([A-Za-z]):\\$") {
            $drive = Get-PSDrive -Name $Matches[1] -PSProvider FileSystem -ErrorAction SilentlyContinue
            if ($null -ne $drive -and ([string]$drive.Root).StartsWith("\\", [System.StringComparison]::Ordinal)) {
                throw "Private disclosure recovery paths must not use a mapped network drive."
            }
        }
    }
}

function ConvertTo-PrivateDisclosureRecoveryCanonicalPath {
    param([Parameter(Mandatory)][string]$Path)

    Assert-PrivateDisclosureRecoveryLocalPath -Path $Path
    $fullPath = [System.IO.Path]::GetFullPath($Path)
    $missingParts = [System.Collections.Generic.List[string]]::new()
    $existingPath = $fullPath
    while (-not (Test-Path -LiteralPath $existingPath)) {
        $trimmedPath = $existingPath.TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
        $part = [System.IO.Path]::GetFileName($trimmedPath)
        $parent = [System.IO.Path]::GetDirectoryName($trimmedPath)
        if ([string]::IsNullOrWhiteSpace($part) -or [string]::IsNullOrWhiteSpace($parent) -or $parent -ceq $existingPath) {
            throw "The recovery path could not be resolved to an existing local volume path."
        }
        $missingParts.Add($part)
        $existingPath = $parent
    }

    $handle = [CapitalObservatory.PrivateDisclosureRecoveryPathNative]::CreateFile(
        $existingPath,
        [uint32]0x80,
        [uint32]7,
        [IntPtr]::Zero,
        [uint32]3,
        [uint32]0x02000000,
        [IntPtr]::Zero
    )
    if ($null -eq $handle -or $handle.IsInvalid) {
        if ($null -ne $handle) { $handle.Dispose() }
        throw "The recovery path could not be resolved to a final volume path."
    }
    try {
        $buffer = [System.Text.StringBuilder]::new(32768)
        $length = [CapitalObservatory.PrivateDisclosureRecoveryPathNative]::GetFinalPathNameByHandle(
            $handle,
            $buffer,
            [uint32]$buffer.Capacity,
            [uint32]1
        )
        if ($length -eq 0 -or $length -ge $buffer.Capacity) {
            throw "The recovery path could not be resolved to a final volume path."
        }
        $canonicalPath = $buffer.ToString()
        for ($index = $missingParts.Count - 1; $index -ge 0; $index--) {
            $canonicalPath = $canonicalPath.TrimEnd([System.IO.Path]::DirectorySeparatorChar) +
                [System.IO.Path]::DirectorySeparatorChar + $missingParts[$index]
        }
        return $canonicalPath
    }
    finally {
        $handle.Dispose()
    }
}

function Test-PrivateDisclosureRecoveryPathWithin {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Parent
    )

    $fullPath = (ConvertTo-PrivateDisclosureRecoveryCanonicalPath -Path $Path).TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    $fullParent = (ConvertTo-PrivateDisclosureRecoveryCanonicalPath -Path $Parent).TrimEnd([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar)
    $prefix = $fullParent + [System.IO.Path]::DirectorySeparatorChar
    return $fullPath.Equals($fullParent, [System.StringComparison]::OrdinalIgnoreCase) -or
        $fullPath.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)
}

function Assert-PrivateDisclosureRecoveryNoReparsePath {
    param([Parameter(Mandatory)][string]$Path)

    $fullPath = [System.IO.Path]::GetFullPath($Path)
    $cursor = [System.IO.DirectoryInfo]::new($fullPath)
    while ($null -ne $cursor) {
        if (Test-Path -LiteralPath $cursor.FullName) {
            $item = Get-Item -LiteralPath $cursor.FullName -Force -ErrorAction Stop
            if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Recovery paths may not contain symbolic links or reparse points."
            }
        }
        $cursor = $cursor.Parent
    }
}

function Assert-PrivateDisclosureRecoveryOutsideRepository {
    param([Parameter(Mandatory)][string]$Path)

    $repoRoot = Get-PrivateDisclosureRecoveryRepositoryRoot
    if (Test-PrivateDisclosureRecoveryPathWithin -Path $Path -Parent $repoRoot) {
        throw "Private recovery data must be outside the Git repository."
    }
}

function Get-PrivateDisclosureRecoveryAggregateBytes {
    param([Parameter(Mandatory)][AllowEmptyCollection()][object[]]$Records)

    $totalBytes = [int64]0
    foreach ($record in $Records) {
        $recordBytes = [int64]$record.byte_count
        if ($recordBytes -lt 0 -or $totalBytes -gt ($script:PrivateDisclosureRecoveryMaxTotalPdfBytes - $recordBytes)) {
            throw "The recovery data exceeds the supported aggregate size."
        }
        $totalBytes += $recordBytes
    }
    return $totalBytes
}

function Get-PrivateDisclosureRecoveryRequiredFreeSpace {
    param(
        [Parameter(Mandatory)][long]$PdfBytes,
        [Parameter(Mandatory)][int]$DocumentCount,
        [Parameter(Mandatory)][ValidateSet("bundle", "store")][string]$OutputKind
    )

    if ($OutputKind -eq "bundle") {
        $perDocumentOverhead = [long]($script:PrivateDisclosureRecoveryNonceBytes + $script:PrivateDisclosureRecoveryTagBytes)
    }
    else {
        $perDocumentOverhead = [long]4096
    }
    $manifestReserve = [long]$script:PrivateDisclosureRecoveryMaxManifestBytes + 4096
    $safetyReserve = [long]1MB
    return [long]($PdfBytes + ([long]$DocumentCount * $perDocumentOverhead) + $manifestReserve + $safetyReserve)
}

function Assert-PrivateDisclosureRecoveryFreeSpace {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][long]$RequiredBytes
    )

    Assert-PrivateDisclosureRecoveryLocalPath -Path $Path
    $root = [System.IO.Path]::GetPathRoot([System.IO.Path]::GetFullPath($Path))
    $drive = [System.IO.DriveInfo]::new($root)
    if (-not $drive.IsReady -or $drive.AvailableFreeSpace -lt $RequiredBytes) {
        throw "The destination volume does not have enough available space for a safe recovery operation."
    }
}

function Assert-PrivateDisclosureRecoveryAggregateLimit {
    param([Parameter(Mandatory)][long]$TotalBytes)
    if ($TotalBytes -lt 0 -or $TotalBytes -gt $script:PrivateDisclosureRecoveryMaxTotalPdfBytes) {
        throw "The recovery data exceeds the supported aggregate size."
    }
}

function Set-PrivateDisclosureRecoveryAcl {
    param([Parameter(Mandatory)][string]$Path)

    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $sid = $identity.User
    if ($null -eq $sid) {
        throw "The current Windows user could not be identified."
    }
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    $grant = if ($item.PSIsContainer) { "*$($sid.Value):(OI)(CI)F" } else { "*$($sid.Value):F" }
    & "$env:SystemRoot\System32\icacls.exe" $Path /inheritance:r /grant:r $grant /Q *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Recovery file permissions could not be restricted to the current Windows user."
    }
}

function Protect-PrivateDisclosureStoreBytes {
    param([Parameter(Mandatory)][byte[]]$Bytes)
    $protected = [System.Security.Cryptography.ProtectedData]::Protect(
        $Bytes,
        $script:PrivateDisclosureStoreEntropy,
        [System.Security.Cryptography.DataProtectionScope]::CurrentUser
    )
    return ,$protected
}

function Unprotect-PrivateDisclosureStoreBytes {
    param([Parameter(Mandatory)][byte[]]$Bytes)
    try {
        $plaintext = [System.Security.Cryptography.ProtectedData]::Unprotect(
            $Bytes,
            $script:PrivateDisclosureStoreEntropy,
            [System.Security.Cryptography.DataProtectionScope]::CurrentUser
        )
        return ,$plaintext
    }
    catch {
        throw "The existing private store could not be opened by this Windows user."
    }
}

function Get-PrivateDisclosureRecoveryManifest {
    param([Parameter(Mandatory)]$Paths)

    if (-not (Test-Path -LiteralPath $Paths.Manifest -PathType Leaf)) {
        throw "The private store has no manifest; no recovery bundle was created."
    }
    if ((Get-Item -LiteralPath $Paths.Manifest -Force).Length -gt ($script:PrivateDisclosureRecoveryMaxManifestBytes + 4096)) {
        throw "The private store manifest exceeds the supported recovery size."
    }
    $ciphertext = [System.IO.File]::ReadAllBytes($Paths.Manifest)
    $plaintext = $null
    try {
        $plaintext = Unprotect-PrivateDisclosureStoreBytes -Bytes $ciphertext
        $json = [System.Text.UTF8Encoding]::new($false, $true).GetString($plaintext)
        $manifest = ConvertFrom-Json -InputObject $json -AsHashtable -DateKind String -ErrorAction Stop
        if ($manifest.schema_version -ne 1 -or $null -eq $manifest.records) {
            throw "Unsupported manifest schema."
        }
        $records = @($manifest.records)
        if ($records.Count -eq 0 -or $records.Count -gt $script:PrivateDisclosureRecoveryMaxDocuments) {
            throw "The private store manifest has an unsupported record count."
        }
        return [pscustomobject]@{
            SchemaVersion = 1
            Records = $records
        }
    }
    catch {
        throw "The private store manifest is unreadable or unsupported; no recovery bundle was created."
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $ciphertext
        Clear-PrivateDisclosureRecoveryBytes -Bytes $plaintext
    }
}

function Assert-PrivateDisclosureRecoveryRecord {
    param(
        [Parameter(Mandatory)]$Record,
        [Parameter(Mandatory)][AllowEmptyCollection()][System.Collections.Generic.HashSet[string]]$SeenDocumentIds,
        [switch]$AllowBundleObject
    )

    $expectedKeys = @(
        "document_id", "source_id", "source_url", "filing_date", "report_reference",
        "captured_at_utc", "mime_type", "byte_count", "sha256", "object_name", "review_state"
    )
    if ($AllowBundleObject) { $expectedKeys += "bundle_object" }
    $expectedKeys = $expectedKeys | Sort-Object -CaseSensitive
    if ($Record -isnot [System.Collections.IDictionary]) {
        throw "The private store manifest contains an unsupported record."
    }
    $actualKeys = @($Record.Keys | ForEach-Object { [string]$_ } | Sort-Object -CaseSensitive)
    if (($actualKeys -join "`n") -cne ($expectedKeys -join "`n")) {
        throw "The private store manifest is missing or contains unsupported provenance fields."
    }

    $documentId = [string]$Record.document_id
    if ($documentId -notmatch "^[0-9a-f]{32}$" -or -not $SeenDocumentIds.Add($documentId)) {
        throw "The private store manifest contains an invalid or duplicate document key."
    }
    $sourceHosts = switch ([string]$Record.source_id) {
        "F05" { @("disclosures-clerk.house.gov") }
        "F06" { @("efdsearch.senate.gov") }
        "F07" { @("oge.gov", "www.oge.gov", "www2.oge.gov", "extapps2.oge.gov") }
        default { @() }
    }
    $sourceUri = $null
    if (-not [System.Uri]::TryCreate([string]$Record.source_url, [System.UriKind]::Absolute, [ref]$sourceUri) -or
        $sourceUri.Scheme -cne "https" -or -not [string]::IsNullOrEmpty($sourceUri.UserInfo) -or
        $sourceHosts -cnotcontains $sourceUri.IdnHost.ToLowerInvariant()) {
        throw "The private store manifest contains an unsupported original source URL."
    }
    $capturedAt = [DateTimeOffset]::MinValue
    $filingDateValid = $true
    if ($null -ne $Record.filing_date) {
        $filingDateParsed = [datetime]::MinValue
        $filingDateValid = [datetime]::TryParseExact(
            [string]$Record.filing_date,
            "yyyy-MM-dd",
            [System.Globalization.CultureInfo]::InvariantCulture,
            [System.Globalization.DateTimeStyles]::None,
            [ref]$filingDateParsed
        )
    }
    $invalidFields = [System.Collections.Generic.List[string]]::new()
    if ([string]$Record.captured_at_utc -notmatch "Z$" -or
        -not [DateTimeOffset]::TryParse([string]$Record.captured_at_utc, [ref]$capturedAt)) { [void]$invalidFields.Add("captured_at_utc") }
    if ([string]$Record.review_state -cne "unreviewed_sample") { [void]$invalidFields.Add("review_state") }
    if ($null -ne $Record.report_reference -and $Record.report_reference -isnot [string]) { [void]$invalidFields.Add("report_reference_type") }
    if (-not $filingDateValid) { [void]$invalidFields.Add("filing_date") }
    if ($null -ne $Record.report_reference -and ([string]$Record.report_reference).Length -gt 2048) { [void]$invalidFields.Add("report_reference_length") }
    if ([string]$Record.source_url -notmatch "^https://.{1,2040}$") { [void]$invalidFields.Add("source_url_length_or_scheme") }
    if (-not ($Record.byte_count -is [byte] -or $Record.byte_count -is [short] -or
        $Record.byte_count -is [int] -or $Record.byte_count -is [long] -or
        $Record.byte_count -is [uint16] -or $Record.byte_count -is [uint32] -or
        $Record.byte_count -is [uint64])) { [void]$invalidFields.Add("byte_count_type") }
    if ($invalidFields.Count -gt 0) {
        Write-Verbose ("Invalid recovery provenance fields: " + ($invalidFields -join ","))
        throw "The private store manifest contains invalid or unsupported provenance values."
    }
    if ([string]$Record.object_name -cne "$documentId.dpapi" -or
        [string]$Record.mime_type -cne "application/pdf" -or
        [string]$Record.source_id -notin @("F05", "F06", "F07") -or
        [string]$Record.sha256 -notmatch "^[0-9a-f]{64}$" -or
        [int64]$Record.byte_count -lt 5 -or [int64]$Record.byte_count -gt $script:PrivateDisclosureRecoveryMaxPdfBytes) {
        throw "The private store manifest contains an unsupported record."
    }
}

function Get-PrivateDisclosureRecoveryKey {
    param(
        [Parameter(Mandatory)][byte[]]$PassphraseBytes,
        [Parameter(Mandatory)][byte[]]$Salt
    )
    $key = [System.Security.Cryptography.Rfc2898DeriveBytes]::Pbkdf2(
        $PassphraseBytes,
        $Salt,
        $script:PrivateDisclosureRecoveryIterations,
        [System.Security.Cryptography.HashAlgorithmName]::SHA256,
        $script:PrivateDisclosureRecoveryKeyBytes
    )
    return ,$key
}

function Get-PrivateDisclosureRecoveryAssociatedData {
    param(
        [Parameter(Mandatory)][string]$BundleId,
        [Parameter(Mandatory)][string]$Component
    )
    $associatedData = [System.Text.UTF8Encoding]::new($false).GetBytes("$($script:PrivateDisclosureRecoveryFormat)|$($script:PrivateDisclosureRecoveryVersion)|$BundleId|$Component")
    return ,$associatedData
}

function New-PrivateDisclosureRecoveryNonce {
    param([Parameter(Mandatory)][AllowEmptyCollection()][System.Collections.Generic.HashSet[string]]$SeenNonces)

    for ($attempt = 0; $attempt -lt 100; $attempt++) {
        $nonce = [byte[]]::new($script:PrivateDisclosureRecoveryNonceBytes)
        [System.Security.Cryptography.RandomNumberGenerator]::Fill($nonce)
        $nonceKey = [Convert]::ToHexString($nonce)
        if ($SeenNonces.Add($nonceKey)) {
            return ,$nonce
        }
        Clear-PrivateDisclosureRecoveryBytes -Bytes $nonce
    }
    throw "A unique recovery encryption nonce could not be generated."
}

function Protect-PrivateDisclosureRecoveryEnvelope {
    param(
        [Parameter(Mandatory)][byte[]]$Plaintext,
        [Parameter(Mandatory)][byte[]]$Key,
        [Parameter(Mandatory)][string]$BundleId,
        [Parameter(Mandatory)][string]$Component,
        [Parameter(Mandatory)][AllowEmptyCollection()][System.Collections.Generic.HashSet[string]]$SeenNonces
    )

    $nonce = New-PrivateDisclosureRecoveryNonce -SeenNonces $SeenNonces
    $tag = [byte[]]::new($script:PrivateDisclosureRecoveryTagBytes)
    $ciphertext = [byte[]]::new($Plaintext.Length)
    $associatedData = Get-PrivateDisclosureRecoveryAssociatedData -BundleId $BundleId -Component $Component
    $envelope = [byte[]]::new($nonce.Length + $tag.Length + $ciphertext.Length)
    try {
        $aes = [System.Security.Cryptography.AesGcm]::new($Key, $script:PrivateDisclosureRecoveryTagBytes)
        try {
            $aes.Encrypt($nonce, $Plaintext, $ciphertext, $tag, $associatedData)
        }
        finally {
            $aes.Dispose()
        }
        [Buffer]::BlockCopy($nonce, 0, $envelope, 0, $nonce.Length)
        [Buffer]::BlockCopy($tag, 0, $envelope, $nonce.Length, $tag.Length)
        [Buffer]::BlockCopy($ciphertext, 0, $envelope, $nonce.Length + $tag.Length, $ciphertext.Length)
        return ,$envelope
    }
    catch {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $envelope
        throw "Recovery encryption failed; no report content was written in plaintext."
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $nonce
        Clear-PrivateDisclosureRecoveryBytes -Bytes $tag
        Clear-PrivateDisclosureRecoveryBytes -Bytes $ciphertext
        Clear-PrivateDisclosureRecoveryBytes -Bytes $associatedData
    }
}

function Unprotect-PrivateDisclosureRecoveryEnvelope {
    param(
        [Parameter(Mandatory)][byte[]]$Envelope,
        [Parameter(Mandatory)][byte[]]$Key,
        [Parameter(Mandatory)][string]$BundleId,
        [Parameter(Mandatory)][string]$Component
    )

    $prefixLength = $script:PrivateDisclosureRecoveryNonceBytes + $script:PrivateDisclosureRecoveryTagBytes
    if ($Envelope.Length -lt $prefixLength) {
        throw "The recovery bundle is corrupt or has an unsupported format; no store was changed."
    }
    $nonce = [byte[]]::new($script:PrivateDisclosureRecoveryNonceBytes)
    $tag = [byte[]]::new($script:PrivateDisclosureRecoveryTagBytes)
    $ciphertext = [byte[]]::new($Envelope.Length - $prefixLength)
    $plaintext = [byte[]]::new($ciphertext.Length)
    $associatedData = Get-PrivateDisclosureRecoveryAssociatedData -BundleId $BundleId -Component $Component
    try {
        [Buffer]::BlockCopy($Envelope, 0, $nonce, 0, $nonce.Length)
        [Buffer]::BlockCopy($Envelope, $nonce.Length, $tag, 0, $tag.Length)
        [Buffer]::BlockCopy($Envelope, $prefixLength, $ciphertext, 0, $ciphertext.Length)
        $aes = [System.Security.Cryptography.AesGcm]::new($Key, $script:PrivateDisclosureRecoveryTagBytes)
        try {
            $aes.Decrypt($nonce, $ciphertext, $tag, $plaintext, $associatedData)
        }
        finally {
            $aes.Dispose()
        }
        return ,$plaintext
    }
    catch {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $plaintext
        throw "Recovery authentication failed; no destination store was created."
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $nonce
        Clear-PrivateDisclosureRecoveryBytes -Bytes $tag
        Clear-PrivateDisclosureRecoveryBytes -Bytes $ciphertext
        Clear-PrivateDisclosureRecoveryBytes -Bytes $associatedData
    }
}

function Write-PrivateDisclosureRecoveryFile {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][byte[]]$Bytes
    )
    if (Test-Path -LiteralPath $Path) {
        throw "A recovery output file already exists."
    }
    [System.IO.File]::WriteAllBytes($Path, $Bytes)
    Set-PrivateDisclosureRecoveryAcl -Path $Path
}

function Write-PrivateDisclosureStoreProtectedFile {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][byte[]]$Plaintext
    )
    $protected = Protect-PrivateDisclosureStoreBytes -Bytes $Plaintext
    $temporaryPath = "$Path.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        [System.IO.File]::WriteAllBytes($temporaryPath, $protected)
        Set-PrivateDisclosureRecoveryAcl -Path $temporaryPath
        [System.IO.File]::Move($temporaryPath, $Path)
        Set-PrivateDisclosureRecoveryAcl -Path $Path
    }
    finally {
        if (Test-Path -LiteralPath $temporaryPath -PathType Leaf) {
            Remove-Item -LiteralPath $temporaryPath -Force
        }
        Clear-PrivateDisclosureRecoveryBytes -Bytes $protected
    }
}

function Remove-PrivateDisclosureRecoveryStage {
    param(
        [AllowNull()][string]$StagePath,
        [Parameter(Mandatory)][string]$ParentPath,
        [Parameter(Mandatory)][string]$ExpectedPrefix
    )
    if ([string]::IsNullOrWhiteSpace($StagePath)) { return }
    $resolvedStage = [System.IO.Path]::GetFullPath($StagePath)
    $resolvedParent = [System.IO.Path]::GetFullPath($ParentPath)
    if ((Split-Path -Leaf $resolvedStage) -like "$ExpectedPrefix*" -and
        (Split-Path -Parent $resolvedStage).Equals($resolvedParent, [System.StringComparison]::OrdinalIgnoreCase) -and
        (Test-Path -LiteralPath $resolvedStage -PathType Container)) {
        Remove-Item -LiteralPath $resolvedStage -Recurse -Force
    }
}

function Export-PrivateDisclosureRecoveryBundle {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$StoreRoot,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$BundlePath,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][byte[]]$PassphraseBytes
    )

    Assert-PrivateDisclosureRecoveryWindows
    if ($PassphraseBytes.Length -lt 16) {
        throw "Use a recovery passphrase with at least 16 UTF-8 bytes."
    }

    $stagePath = $null
    $key = $null
    $manifestPlaintext = $null
    $ownsMutex = $false
    $mutex = $null
    $storeModule = $null
    try {
        $storeModule = Get-PrivateDisclosureRecoveryStoreModule
        $storePaths = Get-PrivateDisclosureStorePaths -Root $StoreRoot
        $resolvedStoreRoot = [System.IO.Path]::GetFullPath($storePaths.Root)
        $resolvedBundlePath = [System.IO.Path]::GetFullPath($BundlePath)
        Assert-PrivateDisclosureRecoveryLocalPath -Path $resolvedStoreRoot
        Assert-PrivateDisclosureRecoveryLocalPath -Path $resolvedBundlePath
        Assert-PrivateDisclosureRecoveryOutsideRepository -Path $resolvedStoreRoot
        Assert-PrivateDisclosureRecoveryOutsideRepository -Path $resolvedBundlePath
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $resolvedStoreRoot
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $resolvedBundlePath
        if ((Test-PrivateDisclosureRecoveryPathWithin -Path $resolvedBundlePath -Parent $resolvedStoreRoot) -or
            (Test-PrivateDisclosureRecoveryPathWithin -Path $resolvedStoreRoot -Parent $resolvedBundlePath)) {
            throw "The recovery bundle and source store must be separate directories."
        }
        if (-not (Test-Path -LiteralPath $storePaths.Root -PathType Container) -or
            -not (Test-Path -LiteralPath $storePaths.Objects -PathType Container) -or
            -not (Test-Path -LiteralPath $storePaths.Manifest -PathType Leaf)) {
            throw "The explicit source store is incomplete; no recovery bundle was created."
        }
        if (Test-Path -LiteralPath $resolvedBundlePath) {
            throw "The recovery destination already exists; no files were changed."
        }
        $parentPath = Split-Path -Parent $resolvedBundlePath
        if ([string]::IsNullOrWhiteSpace($parentPath) -or -not (Test-Path -LiteralPath $parentPath -PathType Container)) {
            throw "The recovery destination parent must already exist."
        }
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $parentPath

        $mutex = [System.Threading.Mutex]::new($false, "Local\CapitalObservatory.PrivateDisclosureStore")
        $ownsMutex = $mutex.WaitOne([timespan]::FromSeconds(30))
        if (-not $ownsMutex) {
            throw "Another private-store operation is active; retry after it finishes."
        }

        $manifest = Get-PrivateDisclosureRecoveryManifest -Paths $storePaths
        $seenDocumentIds = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        foreach ($record in $manifest.Records) {
            Assert-PrivateDisclosureRecoveryRecord -Record $record -SeenDocumentIds $seenDocumentIds
            $objectPath = Join-Path $storePaths.Objects ([string]$record.object_name)
            if (-not (Test-Path -LiteralPath $objectPath -PathType Leaf)) {
                throw "An encrypted object is missing; no recovery bundle was created."
            }
            Assert-PrivateDisclosureRecoveryNoReparsePath -Path $objectPath
            if ((Get-Item -LiteralPath $objectPath -Force).Length -gt ($script:PrivateDisclosureRecoveryMaxPdfBytes + 4096)) {
                throw "An encrypted source object exceeds the supported recovery size."
            }
        }

        $totalPdfBytes = Get-PrivateDisclosureRecoveryAggregateBytes -Records $manifest.Records
        Assert-PrivateDisclosureRecoveryAggregateLimit -TotalBytes $totalPdfBytes
        $requiredFreeBytes = Get-PrivateDisclosureRecoveryRequiredFreeSpace `
            -PdfBytes $totalPdfBytes `
            -DocumentCount $manifest.Records.Count `
            -OutputKind bundle
        Assert-PrivateDisclosureRecoveryFreeSpace -Path $parentPath -RequiredBytes $requiredFreeBytes

        $stageLeaf = "." + (Split-Path -Leaf $resolvedBundlePath) + ".tmp-" + [guid]::NewGuid().ToString("N")
        $stagePath = Join-Path $parentPath $stageLeaf
        if (Test-Path -LiteralPath $stagePath) {
            throw "A temporary recovery path collision occurred."
        }
        [System.IO.Directory]::CreateDirectory($stagePath) | Out-Null
        Set-PrivateDisclosureRecoveryAcl -Path $stagePath
        $objectsPath = Join-Path $stagePath "objects"
        [System.IO.Directory]::CreateDirectory($objectsPath) | Out-Null
        Set-PrivateDisclosureRecoveryAcl -Path $objectsPath

        $salt = [byte[]]::new($script:PrivateDisclosureRecoverySaltBytes)
        [System.Security.Cryptography.RandomNumberGenerator]::Fill($salt)
        $bundleId = [guid]::NewGuid().ToString("N")
        $key = Get-PrivateDisclosureRecoveryKey -PassphraseBytes $PassphraseBytes -Salt $salt
        $header = [ordered]@{
            format = $script:PrivateDisclosureRecoveryFormat
            version = $script:PrivateDisclosureRecoveryVersion
            cipher = "AES-256-GCM"
            kdf = $script:PrivateDisclosureRecoveryKdf
            iterations = $script:PrivateDisclosureRecoveryIterations
            salt_base64 = [Convert]::ToBase64String($salt)
            bundle_id = $bundleId
        }
        $headerBytes = [System.Text.UTF8Encoding]::new($false).GetBytes(($header | ConvertTo-Json -Compress))
        try {
            Write-PrivateDisclosureRecoveryFile -Path (Join-Path $stagePath "header.json") -Bytes $headerBytes
        }
        finally {
            Clear-PrivateDisclosureRecoveryBytes -Bytes $headerBytes
            Clear-PrivateDisclosureRecoveryBytes -Bytes $salt
        }

        $seenNonces = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        $bundleRecords = [System.Collections.Generic.List[object]]::new()
        foreach ($record in $manifest.Records) {
            $document = Get-PrivateDisclosureDocument -DocumentId ([string]$record.document_id) -StoreRoot $resolvedStoreRoot
            $pdfBytes = [byte[]]$document.Bytes
            $hashBytes = $null
            $expectedHashBytes = $null
            try {
                $actualHash = Get-PrivateDisclosureRecoverySha256 -Bytes $pdfBytes
                if ($pdfBytes.Length -ne [int64]$record.byte_count -or $actualHash -cne [string]$record.sha256) {
                    throw "An encrypted source object failed its recorded integrity check."
                }
                $bundleObject = [guid]::NewGuid().ToString("N") + ".cobenc"
                $encrypted = Protect-PrivateDisclosureRecoveryEnvelope `
                    -Plaintext $pdfBytes `
                    -Key $key `
                    -BundleId $bundleId `
                    -Component ("object/" + $bundleObject) `
                    -SeenNonces $seenNonces
                try {
                    Write-PrivateDisclosureRecoveryFile -Path (Join-Path $objectsPath $bundleObject) -Bytes $encrypted
                }
                finally {
                    Clear-PrivateDisclosureRecoveryBytes -Bytes $encrypted
                }
                $copy = [ordered]@{}
                foreach ($property in $record.Keys) {
                    $copy[[string]$property] = $record[$property]
                }
                $copy["bundle_object"] = $bundleObject
                $bundleRecords.Add($copy)
            }
            finally {
                Clear-PrivateDisclosureRecoveryBytes -Bytes $pdfBytes
                if ($null -ne $document.Bytes -and -not [object]::ReferenceEquals($document.Bytes, $pdfBytes)) {
                    Clear-PrivateDisclosureRecoveryBytes -Bytes ([byte[]]$document.Bytes)
                }
                Clear-PrivateDisclosureRecoveryBytes -Bytes $hashBytes
                Clear-PrivateDisclosureRecoveryBytes -Bytes $expectedHashBytes
            }
        }

        $bundleManifest = [ordered]@{
            schema_version = 1
            bundle_id = $bundleId
            records = $bundleRecords.ToArray()
        }
        $manifestPlaintext = [System.Text.UTF8Encoding]::new($false).GetBytes(($bundleManifest | ConvertTo-Json -Depth 12 -Compress))
        $encryptedManifest = Protect-PrivateDisclosureRecoveryEnvelope `
            -Plaintext $manifestPlaintext `
            -Key $key `
            -BundleId $bundleId `
            -Component "manifest" `
            -SeenNonces $seenNonces
        try {
            Write-PrivateDisclosureRecoveryFile -Path (Join-Path $stagePath "manifest.cobenc") -Bytes $encryptedManifest
        }
        finally {
            Clear-PrivateDisclosureRecoveryBytes -Bytes $encryptedManifest
        }

        if (Test-Path -LiteralPath $resolvedBundlePath) {
            throw "The recovery destination was created concurrently; no existing files were changed."
        }
        [System.IO.Directory]::Move($stagePath, $resolvedBundlePath)
        $stagePath = $null
        return [pscustomobject]@{ Result = "created" }
    }
    catch {
        Write-Verbose "Private recovery export failed at internal line $($_.InvocationInfo.ScriptLineNumber) ($($_.Exception.GetType().Name))."
        throw "Private recovery export failed; the source store was left unchanged and no report content was displayed."
    }
    finally {
        if ($ownsMutex -and $null -ne $mutex) { $mutex.ReleaseMutex() }
        if ($null -ne $mutex) { $mutex.Dispose() }
        if ($null -ne $key) { Clear-PrivateDisclosureRecoveryBytes -Bytes $key }
        Clear-PrivateDisclosureRecoveryBytes -Bytes $manifestPlaintext
        Clear-PrivateDisclosureRecoveryBytes -Bytes $PassphraseBytes
        if ($null -ne $stagePath) {
            Remove-PrivateDisclosureRecoveryStage `
                -StagePath $stagePath `
                -ParentPath (Split-Path -Parent ([System.IO.Path]::GetFullPath($BundlePath))) `
                -ExpectedPrefix ("." + (Split-Path -Leaf $BundlePath) + ".tmp-")
        }
    }
}

function Get-PrivateDisclosureRecoveryBundleHeader {
    param([Parameter(Mandatory)][string]$BundlePath)

    $headerPath = Join-Path $BundlePath "header.json"
    if (-not (Test-Path -LiteralPath $headerPath -PathType Leaf)) {
        throw "The recovery bundle is incomplete or unsupported."
    }
    if ((Get-Item -LiteralPath $headerPath -Force).Length -gt 4096) {
        throw "The recovery bundle header exceeds the supported size."
    }
    Assert-PrivateDisclosureRecoveryNoReparsePath -Path $headerPath
    try {
        $json = [System.IO.File]::ReadAllText($headerPath, [System.Text.UTF8Encoding]::new($false, $true))
        $header = ConvertFrom-Json -InputObject $json -AsHashtable -ErrorAction Stop
        $expectedKeys = @("format", "version", "cipher", "kdf", "iterations", "salt_base64", "bundle_id") | Sort-Object -CaseSensitive
        $actualKeys = @($header.Keys | ForEach-Object { [string]$_ } | Sort-Object -CaseSensitive)
        $salt = [Convert]::FromBase64String([string]$header.salt_base64)
        if ($header -isnot [System.Collections.IDictionary] -or
            ($actualKeys -join "`n") -cne ($expectedKeys -join "`n") -or
            [string]$header.format -cne $script:PrivateDisclosureRecoveryFormat -or
            [int]$header.version -ne $script:PrivateDisclosureRecoveryVersion -or
            [string]$header.cipher -cne "AES-256-GCM" -or
            [string]$header.kdf -cne $script:PrivateDisclosureRecoveryKdf -or
            [int]$header.iterations -ne $script:PrivateDisclosureRecoveryIterations -or
            [string]$header.bundle_id -notmatch "^[0-9a-f]{32}$" -or
            $salt.Length -ne $script:PrivateDisclosureRecoverySaltBytes) {
            throw "Unsupported header."
        }
        return [pscustomobject]@{
            BundleId = [string]$header.bundle_id
            Salt = $salt
        }
    }
    catch {
        throw "The recovery bundle header is unreadable or unsupported."
    }
}

function Get-PrivateDisclosureRecoveryBundleManifest {
    param(
        [Parameter(Mandatory)][string]$BundlePath,
        [Parameter(Mandatory)][byte[]]$Key,
        [Parameter(Mandatory)][string]$BundleId
    )

    $manifestPath = Join-Path $BundlePath "manifest.cobenc"
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "The recovery bundle is incomplete or unsupported."
    }
    if ((Get-Item -LiteralPath $manifestPath -Force).Length -gt ($script:PrivateDisclosureRecoveryMaxManifestBytes + $script:PrivateDisclosureRecoveryNonceBytes + $script:PrivateDisclosureRecoveryTagBytes)) {
        throw "The encrypted recovery manifest exceeds the supported size."
    }
    Assert-PrivateDisclosureRecoveryNoReparsePath -Path $manifestPath
    $envelope = [System.IO.File]::ReadAllBytes($manifestPath)
    $plaintext = $null
    try {
        $plaintext = Unprotect-PrivateDisclosureRecoveryEnvelope -Envelope $envelope -Key $Key -BundleId $BundleId -Component "manifest"
        $json = [System.Text.UTF8Encoding]::new($false, $true).GetString($plaintext)
        $manifest = ConvertFrom-Json -InputObject $json -AsHashtable -DateKind String -ErrorAction Stop
        $expectedKeys = @("schema_version", "bundle_id", "records") | Sort-Object -CaseSensitive
        $actualKeys = @($manifest.Keys | ForEach-Object { [string]$_ } | Sort-Object -CaseSensitive)
        if ($manifest -isnot [System.Collections.IDictionary] -or
            ($actualKeys -join "`n") -cne ($expectedKeys -join "`n") -or
            $manifest.schema_version -ne 1 -or
            [string]$manifest.bundle_id -cne $BundleId -or
            $null -eq $manifest.records) {
            throw "Unsupported manifest."
        }
        $records = @($manifest.records)
        if ($records.Count -gt $script:PrivateDisclosureRecoveryMaxDocuments) {
            throw "Unsupported record count."
        }
        return [pscustomobject]@{
            SchemaVersion = 1
            BundleId = $BundleId
            Records = $records
        }
    }
    catch {
        throw "Recovery authentication failed or the encrypted manifest is unsupported; no destination store was created."
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $envelope
        Clear-PrivateDisclosureRecoveryBytes -Bytes $plaintext
    }
}

function Assert-PrivateDisclosureRecoveryBundleShape {
    param([Parameter(Mandatory)][string]$BundlePath)

    $entries = @(Get-ChildItem -LiteralPath $BundlePath -Force -ErrorAction Stop)
    $names = @($entries | ForEach-Object { $_.Name } | Sort-Object)
    if (($names -join ",") -cne "header.json,manifest.cobenc,objects") {
        throw "The recovery bundle contains unexpected or missing entries."
    }
    foreach ($entry in $entries) {
        if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "The recovery bundle may not contain reparse points."
        }
    }
    $objectsPath = Join-Path $BundlePath "objects"
    if (-not (Test-Path -LiteralPath $objectsPath -PathType Container)) {
        throw "The recovery bundle object directory is missing."
    }
    $objectEntries = @(Get-ChildItem -LiteralPath $objectsPath -Force -ErrorAction Stop)
    if ($objectEntries.Count -gt $script:PrivateDisclosureRecoveryMaxDocuments) {
        throw "The recovery bundle contains too many objects."
    }
    foreach ($entry in $objectEntries) {
        if ($entry.PSIsContainer -or
            ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -or
            $entry.Name -notmatch "^[0-9a-f]{32}\.cobenc$" -or
            $entry.Length -gt ($script:PrivateDisclosureRecoveryMaxPdfBytes + $script:PrivateDisclosureRecoveryNonceBytes + $script:PrivateDisclosureRecoveryTagBytes)) {
            throw "The recovery bundle object directory is invalid."
        }
    }
    return $objectEntries
}

function Restore-PrivateDisclosureRecoveryBundle {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$BundlePath,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$StoreRoot,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][byte[]]$PassphraseBytes
    )

    Assert-PrivateDisclosureRecoveryWindows
    $stagePath = $null
    $key = $null
    $manifestPlaintext = $null
    $storeModule = $null
    try {
        $storeModule = Get-PrivateDisclosureRecoveryStoreModule
        $resolvedBundlePath = [System.IO.Path]::GetFullPath($BundlePath)
        $resolvedStoreRoot = [System.IO.Path]::GetFullPath($StoreRoot)
        Assert-PrivateDisclosureRecoveryLocalPath -Path $resolvedBundlePath
        Assert-PrivateDisclosureRecoveryLocalPath -Path $resolvedStoreRoot
        Assert-PrivateDisclosureRecoveryOutsideRepository -Path $resolvedBundlePath
        Assert-PrivateDisclosureRecoveryOutsideRepository -Path $resolvedStoreRoot
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $resolvedBundlePath
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $resolvedStoreRoot
        if (-not (Test-Path -LiteralPath $resolvedBundlePath -PathType Container)) {
            throw "The explicit recovery bundle directory does not exist."
        }
        if (Test-Path -LiteralPath $resolvedStoreRoot) {
            throw "The restore destination must not already exist; existing files were not changed."
        }
        $parentPath = Split-Path -Parent $resolvedStoreRoot
        if ([string]::IsNullOrWhiteSpace($parentPath) -or -not (Test-Path -LiteralPath $parentPath -PathType Container)) {
            throw "The restore destination parent must already exist."
        }
        Assert-PrivateDisclosureRecoveryNoReparsePath -Path $parentPath
        if ((Test-PrivateDisclosureRecoveryPathWithin -Path $resolvedBundlePath -Parent $resolvedStoreRoot) -or
            (Test-PrivateDisclosureRecoveryPathWithin -Path $resolvedStoreRoot -Parent $resolvedBundlePath)) {
            throw "The recovery bundle and restore destination must be separate directories."
        }
        $objectEntries = Assert-PrivateDisclosureRecoveryBundleShape -BundlePath $resolvedBundlePath
        $header = Get-PrivateDisclosureRecoveryBundleHeader -BundlePath $resolvedBundlePath
        $key = Get-PrivateDisclosureRecoveryKey -PassphraseBytes $PassphraseBytes -Salt $header.Salt
        $manifest = Get-PrivateDisclosureRecoveryBundleManifest -BundlePath $resolvedBundlePath -Key $key -BundleId $header.BundleId
        if ($manifest.Records.Count -eq 0) {
            throw "The recovery bundle contains no documents."
        }

        $objectNames = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        $objectEntriesByName = [System.Collections.Generic.Dictionary[string, object]]::new([System.StringComparer]::Ordinal)
        foreach ($entry in $objectEntries) {
            [void]$objectNames.Add($entry.Name)
            $objectEntriesByName.Add($entry.Name, $entry)
        }
        $seenDocumentIds = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
        foreach ($record in $manifest.Records) {
            Assert-PrivateDisclosureRecoveryRecord -Record $record -SeenDocumentIds $seenDocumentIds -AllowBundleObject
            $bundleObject = [string]$record.bundle_object
            if ($bundleObject -notmatch "^[0-9a-f]{32}\.cobenc$" -or -not $objectNames.Remove($bundleObject)) {
                throw "The encrypted recovery bundle has a missing or duplicate document object."
            }
            $objectEntry = $objectEntriesByName[$bundleObject]
            if ($null -eq $objectEntry -or
                [int64]$objectEntry.Length -ne ([int64]$record.byte_count + $script:PrivateDisclosureRecoveryNonceBytes + $script:PrivateDisclosureRecoveryTagBytes)) {
                throw "An encrypted recovery object has an unsupported size."
            }
        }
        if ($objectNames.Count -ne 0) {
            throw "The recovery bundle contains an unreferenced encrypted object."
        }

        $totalPdfBytes = Get-PrivateDisclosureRecoveryAggregateBytes -Records $manifest.Records
        Assert-PrivateDisclosureRecoveryAggregateLimit -TotalBytes $totalPdfBytes
        $requiredFreeBytes = Get-PrivateDisclosureRecoveryRequiredFreeSpace `
            -PdfBytes $totalPdfBytes `
            -DocumentCount $manifest.Records.Count `
            -OutputKind store
        Assert-PrivateDisclosureRecoveryFreeSpace -Path $parentPath -RequiredBytes $requiredFreeBytes

        $stageLeaf = "." + (Split-Path -Leaf $resolvedStoreRoot) + ".restore-" + [guid]::NewGuid().ToString("N")
        $stagePath = Join-Path $parentPath $stageLeaf
        if (Test-Path -LiteralPath $stagePath) {
            throw "A temporary restore path collision occurred."
        }
        [void](Initialize-PrivateDisclosureStore -Root $stagePath)

        $restoredRecords = [System.Collections.Generic.List[object]]::new()
        foreach ($record in $manifest.Records) {
            $bundleObject = [string]$record.bundle_object
            $envelope = [System.IO.File]::ReadAllBytes((Join-Path (Join-Path $resolvedBundlePath "objects") $bundleObject))
            $pdfBytes = $null
            try {
                $pdfBytes = Unprotect-PrivateDisclosureRecoveryEnvelope `
                    -Envelope $envelope `
                    -Key $key `
                    -BundleId $header.BundleId `
                    -Component ("object/" + $bundleObject)
                if ($pdfBytes.Length -gt $script:PrivateDisclosureRecoveryMaxPdfBytes -or
                    $pdfBytes.Length -ne [int64]$record.byte_count -or
                    (Get-PrivateDisclosureRecoverySha256 -Bytes $pdfBytes) -cne [string]$record.sha256) {
                    throw "A recovery object failed its recorded hash or length check."
                }
                if ($pdfBytes.Length -lt 5 -or [System.Text.Encoding]::ASCII.GetString($pdfBytes, 0, 5) -cne "%PDF-") {
                    throw "A recovered object failed the PDF signature check."
                }
                $objectPath = Join-Path (Join-Path $stagePath "objects") ([string]$record.object_name)
                Write-PrivateDisclosureStoreProtectedFile -Path $objectPath -Plaintext $pdfBytes
                $copy = [ordered]@{}
                foreach ($property in $record.Keys) {
                    if ([string]$property -cne "bundle_object") {
                        $copy[[string]$property] = $record[$property]
                    }
                }
                $restoredRecords.Add($copy)
            }
            finally {
                Clear-PrivateDisclosureRecoveryBytes -Bytes $envelope
                Clear-PrivateDisclosureRecoveryBytes -Bytes $pdfBytes
            }
        }

        $storeManifest = [ordered]@{
            schema_version = 1
            records = $restoredRecords.ToArray()
        }
        $manifestPlaintext = [System.Text.UTF8Encoding]::new($false).GetBytes(($storeManifest | ConvertTo-Json -Depth 12 -Compress))
        Write-PrivateDisclosureStoreProtectedFile -Path (Join-Path $stagePath "manifest.dpapi") -Plaintext $manifestPlaintext

        foreach ($record in $restoredRecords) {
            $document = Get-PrivateDisclosureDocument -DocumentId ([string]$record.document_id) -StoreRoot $stagePath
            $restoredBytes = [byte[]]$document.Bytes
            try {
                if ($restoredBytes.Length -ne [int64]$record.byte_count -or
                    (Get-PrivateDisclosureRecoverySha256 -Bytes $restoredBytes) -cne [string]$record.sha256) {
                    throw "The staged DPAPI store failed post-write verification."
                }
            }
            finally {
                Clear-PrivateDisclosureRecoveryBytes -Bytes $restoredBytes
                if ($null -ne $document.Bytes -and -not [object]::ReferenceEquals($document.Bytes, $restoredBytes)) {
                    Clear-PrivateDisclosureRecoveryBytes -Bytes ([byte[]]$document.Bytes)
                }
            }
        }

        if (Test-Path -LiteralPath $resolvedStoreRoot) {
            throw "The restore destination was created concurrently; existing files were not changed."
        }
        [System.IO.Directory]::Move($stagePath, $resolvedStoreRoot)
        $stagePath = $null
        return [pscustomobject]@{ Result = "restored" }
    }
    catch {
        Write-Verbose "Private recovery restore failed at internal line $($_.InvocationInfo.ScriptLineNumber) ($($_.Exception.GetType().Name))."
        throw "Private recovery restore failed; no existing store was changed and no report content was displayed."
    }
    finally {
        if ($null -ne $key) { Clear-PrivateDisclosureRecoveryBytes -Bytes $key }
        Clear-PrivateDisclosureRecoveryBytes -Bytes $manifestPlaintext
        Clear-PrivateDisclosureRecoveryBytes -Bytes $PassphraseBytes
        if ($null -ne $stagePath) {
            Remove-PrivateDisclosureRecoveryStage `
                -StagePath $stagePath `
                -ParentPath (Split-Path -Parent ([System.IO.Path]::GetFullPath($StoreRoot))) `
                -ExpectedPrefix ("." + (Split-Path -Leaf $StoreRoot) + ".restore-")
        }
    }
}

Export-ModuleMember -Function Convert-SecureStringToPrivateDisclosureRecoveryBytes, Test-PrivateDisclosureRecoveryByteEquality, Clear-PrivateDisclosureRecoveryBytes, Export-PrivateDisclosureRecoveryBundle, Restore-PrivateDisclosureRecoveryBundle
