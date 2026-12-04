Set-StrictMode -Version Latest

$script:PrivateDisclosureEntropy = [System.Text.Encoding]::UTF8.GetBytes("CapitalObservatory.PrivateDisclosureStore.v1")
$script:PrivateDisclosureSources = @{
    F05 = @("disclosures-clerk.house.gov")
    F06 = @("efdsearch.senate.gov")
    F07 = @("oge.gov", "www.oge.gov", "www2.oge.gov", "extapps2.oge.gov")
}

function Get-PrivateDisclosureStorePaths {
    [CmdletBinding()]
    param([string]$Root)

    if ([string]::IsNullOrWhiteSpace($Root)) {
        if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
            throw "LOCALAPPDATA is unavailable; the private store cannot be initialized."
        }
        $Root = Join-Path $env:LOCALAPPDATA "CapitalObservatory\private-disclosures"
    }

    $fullRoot = [System.IO.Path]::GetFullPath($Root)
    [pscustomobject]@{
        Root = $fullRoot
        Objects = Join-Path $fullRoot "objects"
        Manifest = Join-Path $fullRoot "manifest.dpapi"
    }
}

function Set-PrivateDisclosureAcl {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$Path)

    if (-not $IsWindows) {
        throw "The private report store requires Windows DPAPI and Windows file permissions."
    }

    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $sid = $identity.User
    if ($null -eq $sid) {
        throw "The current Windows user could not be identified."
    }
    $item = Get-Item -LiteralPath $Path -Force
    $grant = if ($item.PSIsContainer) { "*$($sid.Value):(OI)(CI)F" } else { "*$($sid.Value):F" }
    & "$env:SystemRoot\System32\icacls.exe" $Path /inheritance:r /grant:r $grant /Q *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "The private store permissions could not be restricted to the current Windows user."
    }
}

function Initialize-PrivateDisclosureStore {
    [CmdletBinding()]
    param([string]$Root)

    if (-not $IsWindows) {
        throw "The private report store is available only on Windows."
    }
    if ($null -eq [type]::GetType("System.Security.Cryptography.ProtectedData, System.Security.Cryptography.ProtectedData", $false)) {
        throw "Windows DPAPI is unavailable in this PowerShell runtime."
    }

    $paths = Get-PrivateDisclosureStorePaths -Root $Root
    New-Item -ItemType Directory -Path $paths.Root -Force | Out-Null
    New-Item -ItemType Directory -Path $paths.Objects -Force | Out-Null

    Set-PrivateDisclosureAcl -Path $paths.Root
    Set-PrivateDisclosureAcl -Path $paths.Objects
    foreach ($file in @(Get-ChildItem -LiteralPath $paths.Objects -File -Force)) {
        Set-PrivateDisclosureAcl -Path $file.FullName
    }
    if (Test-Path -LiteralPath $paths.Manifest -PathType Leaf) {
        Set-PrivateDisclosureAcl -Path $paths.Manifest
    }
    return $paths
}

function Protect-PrivateDisclosureBytes {
    param([Parameter(Mandatory)][byte[]]$Bytes)
    [System.Security.Cryptography.ProtectedData]::Protect(
        $Bytes,
        $script:PrivateDisclosureEntropy,
        [System.Security.Cryptography.DataProtectionScope]::CurrentUser
    )
}

function Unprotect-PrivateDisclosureBytes {
    param([Parameter(Mandatory)][byte[]]$Bytes)
    try {
        [System.Security.Cryptography.ProtectedData]::Unprotect(
            $Bytes,
            $script:PrivateDisclosureEntropy,
            [System.Security.Cryptography.DataProtectionScope]::CurrentUser
        )
    }
    catch {
        throw "The private store could not be decrypted for this Windows user. No report content was displayed."
    }
}

function Write-ProtectedPrivateDisclosureFile {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][byte[]]$PlainBytes
    )

    $protected = Protect-PrivateDisclosureBytes -Bytes $PlainBytes
    $temporaryPath = "$Path.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        [System.IO.File]::WriteAllBytes($temporaryPath, $protected)
        if (Test-Path -LiteralPath $Path -PathType Leaf) {
            [System.IO.File]::Move($temporaryPath, $Path, $true)
        }
        else {
            [System.IO.File]::Move($temporaryPath, $Path)
        }
    }
    finally {
        if (Test-Path -LiteralPath $temporaryPath -PathType Leaf) {
            Remove-Item -LiteralPath $temporaryPath -Force
        }
        [Array]::Clear($protected, 0, $protected.Length)
    }
}

function Read-PrivateDisclosureManifest {
    param([Parameter(Mandatory)]$Paths)

    if (-not (Test-Path -LiteralPath $Paths.Manifest -PathType Leaf)) {
        return [ordered]@{ schema_version = 1; records = @() }
    }
    $ciphertext = [System.IO.File]::ReadAllBytes($Paths.Manifest)
    $plaintext = $null
    try {
        $plaintext = Unprotect-PrivateDisclosureBytes -Bytes $ciphertext
        $json = [System.Text.UTF8Encoding]::new($false, $true).GetString($plaintext)
        $manifest = ConvertFrom-Json -InputObject $json -AsHashtable -DateKind String
        if ($manifest.schema_version -ne 1 -or $null -eq $manifest.records) {
            throw "Unsupported private store manifest."
        }
        return $manifest
    }
    catch {
        if ($_.Exception.Message -like "The private store could not be decrypted*") {
            throw
        }
        throw "The private store manifest is unreadable or has an unsupported version. No report content was displayed."
    }
    finally {
        [Array]::Clear($ciphertext, 0, $ciphertext.Length)
        if ($null -ne $plaintext) {
            [Array]::Clear($plaintext, 0, $plaintext.Length)
        }
    }
}

function Assert-PrivateDisclosureSourceUrl {
    param(
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [Parameter(Mandatory)][string]$SourceUrl
    )

    $uri = $null
    if (-not [System.Uri]::TryCreate($SourceUrl, [System.UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -ne "https" -or
        -not [string]::IsNullOrEmpty($uri.UserInfo)) {
        throw "The source URL must be an absolute HTTPS URL without embedded credentials."
    }
    $hostName = $uri.IdnHost.ToLowerInvariant()
    if ($script:PrivateDisclosureSources[$SourceId] -notcontains $hostName) {
        throw "The source URL host is not approved for $SourceId."
    }
}

function Import-PrivateDisclosurePdfBytes {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [Parameter(Mandatory)][string]$SourceUrl,
        [Parameter(Mandatory)][byte[]]$Bytes,
        [string]$FilingDate,
        [string]$ReportReference,
        [string]$StoreRoot
    )

    Assert-PrivateDisclosureSourceUrl -SourceId $SourceId -SourceUrl $SourceUrl
    if ($Bytes.Length -lt 5 -or $Bytes.Length -gt 100MB) {
        throw "The PDF must be between 5 bytes and 100 MiB."
    }

    $normalizedFilingDate = $null
    if (-not [string]::IsNullOrWhiteSpace($FilingDate)) {
        $parsedDate = [datetime]::MinValue
        if (-not [datetime]::TryParseExact(
            $FilingDate,
            "yyyy-MM-dd",
            [System.Globalization.CultureInfo]::InvariantCulture,
            [System.Globalization.DateTimeStyles]::None,
            [ref]$parsedDate
        )) {
            throw "FilingDate must use YYYY-MM-DD."
        }
        $normalizedFilingDate = $parsedDate.ToString("yyyy-MM-dd", [System.Globalization.CultureInfo]::InvariantCulture)
    }

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $pdfHeader = [System.Text.Encoding]::ASCII.GetString($Bytes, 0, 5)
    if ($pdfHeader -cne "%PDF-") {
        throw "The selected file does not have a PDF signature."
    }

    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = [Convert]::ToHexString($sha.ComputeHash($Bytes)).ToLowerInvariant()
    }
    finally {
        $sha.Dispose()
    }

    $mutex = [System.Threading.Mutex]::new($false, "Local\CapitalObservatory.PrivateDisclosureStore")
    $ownsMutex = $false
    try {
        $ownsMutex = $mutex.WaitOne([timespan]::FromSeconds(30))
        if (-not $ownsMutex) {
            throw "Another private-store operation is active; retry after it finishes."
        }

        $manifest = Read-PrivateDisclosureManifest -Paths $paths
        $existing = @($manifest.records | Where-Object { $_.source_id -eq $SourceId -and $_.sha256 -eq $hash } | Select-Object -First 1)
        if ($existing.Count -gt 0) {
            return [pscustomobject]@{
                Result = "duplicate"
                SourceId = $SourceId
                DocumentId = [string]$existing[0].document_id
            }
        }

        $documentId = [guid]::NewGuid().ToString("N")
        $objectName = "$documentId.dpapi"
        $record = [ordered]@{
            document_id = $documentId
            source_id = $SourceId
            source_url = $SourceUrl
            filing_date = $normalizedFilingDate
            report_reference = $ReportReference
            captured_at_utc = [datetime]::UtcNow.ToString("o", [System.Globalization.CultureInfo]::InvariantCulture)
            mime_type = "application/pdf"
            byte_count = $Bytes.Length
            sha256 = $hash
            object_name = $objectName
            review_state = "unreviewed_sample"
        }

        $objectPath = Join-Path $paths.Objects $objectName
        Write-ProtectedPrivateDisclosureFile -Path $objectPath -PlainBytes $Bytes
        $updatedManifest = [ordered]@{
            schema_version = 1
            records = @($manifest.records) + @($record)
        }
        $manifestBytes = [System.Text.UTF8Encoding]::new($false).GetBytes(($updatedManifest | ConvertTo-Json -Depth 8 -Compress))
        try {
            Write-ProtectedPrivateDisclosureFile -Path $paths.Manifest -PlainBytes $manifestBytes
        }
        catch {
            if (Test-Path -LiteralPath $objectPath -PathType Leaf) {
                Remove-Item -LiteralPath $objectPath -Force
            }
            throw
        }
        finally {
            [Array]::Clear($manifestBytes, 0, $manifestBytes.Length)
        }

        return [pscustomobject]@{
            Result = "imported"
            SourceId = $SourceId
            DocumentId = $documentId
        }
    }
    finally {
        if ($ownsMutex) {
            $mutex.ReleaseMutex()
        }
        $mutex.Dispose()
    }
}

function Import-PrivateDisclosurePdf {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [Parameter(Mandatory)][string]$SourceUrl,
        [Parameter(Mandatory)][string]$Path,
        [string]$FilingDate,
        [string]$ReportReference,
        [string]$StoreRoot
    )

    $sourceFile = Get-Item -LiteralPath $Path -ErrorAction Stop
    if ($sourceFile.PSIsContainer -or ($sourceFile.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        throw "The input must be a regular local PDF file."
    }
    if ([System.IO.Path]::GetExtension($sourceFile.Name) -ine ".pdf") {
        throw "Only a selected PDF report may be imported."
    }

    $plainBytes = [System.IO.File]::ReadAllBytes($sourceFile.FullName)
    try {
        Import-PrivateDisclosurePdfBytes -SourceId $SourceId -SourceUrl $SourceUrl -Bytes $plainBytes -FilingDate $FilingDate -ReportReference $ReportReference -StoreRoot $StoreRoot
    }
    finally {
        [Array]::Clear($plainBytes, 0, $plainBytes.Length)
    }
}

function Test-PrivateDisclosureReferenceExists {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ReportReference,
        [string]$StoreRoot
    )

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $manifest = Read-PrivateDisclosureManifest -Paths $paths
    return @($manifest.records | Where-Object { $_.source_id -eq $SourceId -and $_.report_reference -eq $ReportReference }).Count -gt 0
}

function Get-PrivateDisclosureReportReferences {
    [CmdletBinding()]
    param([Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId, [string]$StoreRoot)

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $manifest = Read-PrivateDisclosureManifest -Paths $paths
    return @($manifest.records | Where-Object { $_.source_id -eq $SourceId -and -not [string]::IsNullOrWhiteSpace([string]$_.report_reference) } | ForEach-Object { [string]$_.report_reference })
}

function Get-PrivateDisclosureDocumentIds {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [string]$StoreRoot
    )

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $manifest = Read-PrivateDisclosureManifest -Paths $paths
    return @(
        $manifest.records |
            Where-Object { $_.source_id -eq $SourceId } |
            Sort-Object -Property captured_at_utc |
            ForEach-Object { [string]$_.document_id }
    )
}

function Get-PrivateDisclosureStatus {
    [CmdletBinding()]
    param([string]$StoreRoot)

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $manifest = Read-PrivateDisclosureManifest -Paths $paths
    $counts = foreach ($sourceId in @("F05", "F06", "F07")) {
        [pscustomobject]@{
            SourceId = $sourceId
            EncryptedDocuments = @($manifest.records | Where-Object { $_.source_id -eq $sourceId }).Count
        }
    }
    [pscustomobject]@{
        Store = "Windows DPAPI; current-user only"
        Sources = @($counts)
        TotalEncryptedDocuments = @($manifest.records).Count
    }
}

function Get-PrivateDisclosureDocument {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidatePattern("^[0-9a-f]{32}$")][string]$DocumentId,
        [string]$StoreRoot
    )

    $paths = Initialize-PrivateDisclosureStore -Root $StoreRoot
    $manifest = Read-PrivateDisclosureManifest -Paths $paths
    $record = @($manifest.records | Where-Object { $_.document_id -eq $DocumentId } | Select-Object -First 1)
    if ($record.Count -eq 0) {
        throw "The requested private document ID was not found."
    }
    $objectPath = Join-Path $paths.Objects ([string]$record[0].object_name)
    if (-not (Test-Path -LiteralPath $objectPath -PathType Leaf)) {
        throw "The encrypted private document object is missing."
    }
    $ciphertext = [System.IO.File]::ReadAllBytes($objectPath)
    try {
        $plainBytes = Unprotect-PrivateDisclosureBytes -Bytes $ciphertext
        [pscustomobject]@{
            Record = $record[0]
            Bytes = $plainBytes
        }
    }
    finally {
        [Array]::Clear($ciphertext, 0, $ciphertext.Length)
    }
}

Export-ModuleMember -Function Get-PrivateDisclosureStorePaths, Initialize-PrivateDisclosureStore, Import-PrivateDisclosurePdf, Import-PrivateDisclosurePdfBytes, Test-PrivateDisclosureReferenceExists, Get-PrivateDisclosureReportReferences, Get-PrivateDisclosureDocumentIds, Get-PrivateDisclosureStatus, Get-PrivateDisclosureDocument
