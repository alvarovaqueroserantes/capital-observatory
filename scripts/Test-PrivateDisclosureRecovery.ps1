[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureRecovery.psm1") -Force

if (-not $IsWindows) {
    throw "The synthetic recovery test requires Windows DPAPI."
}

$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$testRoot = Join-Path $tempRoot ("CapitalObservatory-private-recovery-test-" + [guid]::NewGuid().ToString("N"))
$sourceStore = Join-Path $testRoot "source-store"
$bundleParent = Join-Path $testRoot "bundles"
$bundlePath = Join-Path $bundleParent "recovery-fixture"
$restoredStore = Join-Path $testRoot "restored-store"
$wrongPassStore = Join-Path $testRoot "wrong-pass-store"
$tamperedStore = Join-Path $testRoot "tampered-store"
$tamperedManifestBundle = Join-Path $testRoot "tampered-manifest-bundle"
$tamperedManifestStore = Join-Path $testRoot "tampered-manifest-store"
$occupiedStore = Join-Path $testRoot "occupied-store"
$fixtureOne = [System.Text.Encoding]::ASCII.GetBytes("%PDF-1.7`n% synthetic fixture one`nSYNTHETIC-PRIVATE-METADATA-MUST-STAY-ENCRYPTED`n")
$fixtureTwo = [System.Text.Encoding]::ASCII.GetBytes("%PDF-1.7`n% synthetic fixture two`nNo real filing data`n")
$passphraseText = "synthetic-only-recovery-passphrase-" + [guid]::NewGuid().ToString("N")
$wrongPassphraseText = "synthetic-only-wrong-passphrase-" + [guid]::NewGuid().ToString("N")
$ids = [System.Collections.Generic.List[string]]::new()
$privateMarker = $null
$urlMarker = $null
$referenceMarker = $null
$secureString = $null
$secureExpectedBytes = $null
$secureConvertedBytes = $null
$syntheticCryptoInput = $null
$syntheticDpapiCiphertext = $null
$syntheticDpapiPlaintext = $null
$syntheticRecoveryKey = $null
$syntheticAssociatedData = $null
$syntheticKeyPassphrase = $null
$syntheticKeySalt = $null
$shortPathAliasTested = $false
$secureTestText = $null

function New-FixturePassphraseBytes {
    param([Parameter(Mandatory)][string]$Value)
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Value)
    return ,$bytes
}

function Test-FixtureByteSequence {
    param(
        [Parameter(Mandatory)][byte[]]$Haystack,
        [Parameter(Mandatory)][byte[]]$Needle
    )
    if ($Needle.Length -eq 0 -or $Needle.Length -gt $Haystack.Length) { return $false }
    for ($start = 0; $start -le $Haystack.Length - $Needle.Length; $start++) {
        $matches = $true
        for ($offset = 0; $offset -lt $Needle.Length; $offset++) {
            if ($Haystack[$start + $offset] -ne $Needle[$offset]) {
                $matches = $false
                break
            }
        }
        if ($matches) { return $true }
    }
    return $false
}

function Assert-FixtureThrows {
    param(
        [Parameter(Mandatory)][scriptblock]$Action,
        [Parameter(Mandatory)][string]$FailureMessage
    )
    $didThrow = $false
    try { & $Action | Out-Null } catch { $didThrow = $true }
    if (-not $didThrow) { throw $FailureMessage }
}

try {
    [System.IO.Directory]::CreateDirectory($testRoot) | Out-Null
    [System.IO.Directory]::CreateDirectory($bundleParent) | Out-Null

    $recoveryModule = Get-Module PrivateDisclosureRecovery
    $secureTestText = "synthetic-secure-buffer-" + [guid]::NewGuid().ToString("N")
    $secureString = [System.Security.SecureString]::new()
    foreach ($character in $secureTestText.ToCharArray()) { $secureString.AppendChar($character) }
    $secureString.MakeReadOnly()
    $secureExpectedBytes = [System.Text.Encoding]::UTF8.GetBytes($secureTestText)
    $secureConvertedBytes = Convert-SecureStringToPrivateDisclosureRecoveryBytes -SecureString $secureString
    if ($secureConvertedBytes -isnot [byte[]] -or
        -not (Test-PrivateDisclosureRecoveryByteEquality -Left $secureExpectedBytes -Right $secureConvertedBytes)) {
        throw "Secure passphrase conversion did not preserve one byte array."
    }
    Clear-PrivateDisclosureRecoveryBytes -Bytes $secureConvertedBytes
    if (@($secureConvertedBytes | Where-Object { $_ -ne 0 }).Count -ne 0) {
        throw "Secure passphrase bytes were not cleared."
    }

    $syntheticCryptoInput = [System.Text.Encoding]::ASCII.GetBytes("synthetic DPAPI and key return test")
    $syntheticDpapiCiphertext = & $recoveryModule {
        param($bytes)
        Protect-PrivateDisclosureStoreBytes -Bytes $bytes
    } $syntheticCryptoInput
    $syntheticDpapiPlaintext = & $recoveryModule {
        param($bytes)
        Unprotect-PrivateDisclosureStoreBytes -Bytes $bytes
    } $syntheticDpapiCiphertext
    $syntheticKeyPassphrase = [System.Text.Encoding]::ASCII.GetBytes("synthetic recovery key material")
    $syntheticKeySalt = [byte[]]::new(16)
    $syntheticRecoveryKey = & $recoveryModule {
        param($passphrase, $salt)
        Get-PrivateDisclosureRecoveryKey -PassphraseBytes $passphrase -Salt $salt
    } $syntheticKeyPassphrase $syntheticKeySalt
    $syntheticAssociatedData = & $recoveryModule {
        Get-PrivateDisclosureRecoveryAssociatedData -BundleId "00000000000000000000000000000000" -Component "synthetic-test"
    }
    if ($syntheticDpapiCiphertext -isnot [byte[]] -or
        $syntheticDpapiPlaintext -isnot [byte[]] -or
        $syntheticRecoveryKey -isnot [byte[]] -or $syntheticRecoveryKey.Length -ne 32 -or
        $syntheticAssociatedData -isnot [byte[]] -or
        -not (Test-PrivateDisclosureRecoveryByteEquality -Left $syntheticCryptoInput -Right $syntheticDpapiPlaintext)) {
        throw "A recovery byte helper returned an enumerated or unexpected value."
    }

    $aggregateFixture = & $recoveryModule {
        $rows = @(
            [pscustomobject]@{ byte_count = [long]17 },
            [pscustomobject]@{ byte_count = [long]25 }
        )
        Get-PrivateDisclosureRecoveryAggregateBytes -Records $rows
    }
    if ([long]$aggregateFixture -ne 42) {
        throw "Aggregate recovery byte counting returned an unexpected total."
    }
    Assert-FixtureThrows -Action {
        & $recoveryModule { Assert-PrivateDisclosureRecoveryAggregateLimit -TotalBytes ([long]21474836481) }
    } -FailureMessage "The recovery aggregate limit accepted data above 20 GiB."
    Assert-FixtureThrows -Action {
        & $recoveryModule {
            $rows = @(
                [pscustomobject]@{ byte_count = [long]21474836480 },
                [pscustomobject]@{ byte_count = [long]1 }
            )
            Get-PrivateDisclosureRecoveryAggregateBytes -Records $rows
        }
    } -FailureMessage "Aggregate recovery byte counting accepted data above 20 GiB."
    Assert-FixtureThrows -Action {
        & $recoveryModule {
            param($path)
            Assert-PrivateDisclosureRecoveryFreeSpace -Path $path -RequiredBytes ([long]::MaxValue)
        } $testRoot
    } -FailureMessage "The recovery free-space preflight accepted an impossible synthetic requirement."

    $withinFixture = & $recoveryModule {
        param($path, $parent)
        Test-PrivateDisclosureRecoveryPathWithin -Path $path -Parent $parent
    } (Join-Path $testRoot "not-created-yet") $testRoot
    if (-not $withinFixture) {
        throw "Canonical containment did not recognize a child of the synthetic test root."
    }
    $repoRoot = & $recoveryModule { Get-PrivateDisclosureRecoveryRepositoryRoot }
    $shortPathBuffer = [System.Text.StringBuilder]::new(32768)
    $shortPathLength = [CapitalObservatory.PrivateDisclosureRecoveryAliasNative]::GetShortPathName(
        $repoRoot,
        $shortPathBuffer,
        [uint32]$shortPathBuffer.Capacity
    )
    if ($shortPathLength -gt 0 -and $shortPathLength -lt $shortPathBuffer.Capacity) {
        $repoAlias = $shortPathBuffer.ToString()
        if (-not $repoAlias.Equals($repoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            $shortPathAliasTested = $true
            Assert-FixtureThrows -Action {
                & $recoveryModule {
                    param($path)
                    Assert-PrivateDisclosureRecoveryOutsideRepository -Path $path
                } $repoAlias
            } -FailureMessage "A local short-path alias bypassed the repository boundary."
        }
    }

    $one = Import-PrivateDisclosurePdfBytes `
        -SourceId F05 `
        -SourceUrl "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/synthetic-one.pdf" `
        -Bytes $fixtureOne `
        -FilingDate "2026-10-04" `
        -ReportReference "SYNTHETIC-PRIVATE-METADATA-MUST-STAY-ENCRYPTED" `
        -StoreRoot $sourceStore
    $two = Import-PrivateDisclosurePdfBytes `
        -SourceId F06 `
        -SourceUrl "https://efdsearch.senate.gov/search/home/synthetic-two.pdf" `
        -Bytes $fixtureTwo `
        -FilingDate "2026-10-03" `
        -ReportReference "fixture-only-second-record" `
        -StoreRoot $sourceStore
    $ids.Add([string]$one.DocumentId)
    $ids.Add([string]$two.DocumentId)

    $exportResult = Export-PrivateDisclosureRecoveryBundle `
        -StoreRoot $sourceStore `
        -BundlePath $bundlePath `
        -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    if ($exportResult.Result -cne "created") {
        throw "The synthetic recovery export did not complete."
    }

    $bundleFiles = @(Get-ChildItem -LiteralPath $bundlePath -File -Recurse -Force)
    if ($bundleFiles.Count -ne 4) {
        throw "The synthetic bundle did not contain its header, encrypted manifest, and two encrypted objects."
    }
    $privateMarker = [System.Text.Encoding]::UTF8.GetBytes("SYNTHETIC-PRIVATE-METADATA-MUST-STAY-ENCRYPTED")
    $urlMarker = [System.Text.Encoding]::UTF8.GetBytes("https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/synthetic-one.pdf")
    $referenceMarker = [System.Text.Encoding]::UTF8.GetBytes("fixture-only-second-record")
    foreach ($bundleFile in $bundleFiles) {
        $raw = [System.IO.File]::ReadAllBytes($bundleFile.FullName)
        try {
            if ((Test-FixtureByteSequence -Haystack $raw -Needle $privateMarker) -or
                (Test-FixtureByteSequence -Haystack $raw -Needle $fixtureOne) -or
                (Test-FixtureByteSequence -Haystack $raw -Needle $fixtureTwo) -or
                (Test-FixtureByteSequence -Haystack $raw -Needle $urlMarker) -or
                (Test-FixtureByteSequence -Haystack $raw -Needle $referenceMarker)) {
                throw "Synthetic report metadata or PDF bytes appeared outside encrypted bundle payloads."
            }
        }
        finally {
            Clear-PrivateDisclosureRecoveryBytes -Bytes $raw
        }
    }

    $restoreResult = Restore-PrivateDisclosureRecoveryBundle `
        -BundlePath $bundlePath `
        -StoreRoot $restoredStore `
        -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    if ($restoreResult.Result -cne "restored") {
        throw "The synthetic recovery restore did not complete."
    }

    for ($index = 0; $index -lt $ids.Count; $index++) {
        $documentId = $ids[$index]
        $sourceDocument = Get-PrivateDisclosureDocument -DocumentId $documentId -StoreRoot $sourceStore
        $restoredDocument = Get-PrivateDisclosureDocument -DocumentId $documentId -StoreRoot $restoredStore
        try {
            if (-not (Test-PrivateDisclosureRecoveryByteEquality -Left $sourceDocument.Bytes -Right $restoredDocument.Bytes) -or
                [string]$sourceDocument.Record.sha256 -cne [string]$restoredDocument.Record.sha256 -or
                [string]$sourceDocument.Record.source_id -cne [string]$restoredDocument.Record.source_id -or
                [string]$sourceDocument.Record.source_url -cne [string]$restoredDocument.Record.source_url -or
                [string]$sourceDocument.Record.filing_date -cne [string]$restoredDocument.Record.filing_date -or
                [string]$sourceDocument.Record.report_reference -cne [string]$restoredDocument.Record.report_reference -or
                [string]$sourceDocument.Record.captured_at_utc -cne [string]$restoredDocument.Record.captured_at_utc -or
                [string]$sourceDocument.Record.mime_type -cne [string]$restoredDocument.Record.mime_type -or
                [int64]$sourceDocument.Record.byte_count -ne [int64]$restoredDocument.Record.byte_count -or
                [string]$sourceDocument.Record.object_name -cne [string]$restoredDocument.Record.object_name -or
                [string]$sourceDocument.Record.review_state -cne [string]$restoredDocument.Record.review_state) {
                throw "The synthetic restore changed document bytes, hashes, or provenance metadata."
            }
        }
        finally {
            Clear-PrivateDisclosureRecoveryBytes -Bytes ([byte[]]$sourceDocument.Bytes)
            Clear-PrivateDisclosureRecoveryBytes -Bytes ([byte[]]$restoredDocument.Bytes)
        }
    }

    Assert-FixtureThrows -Action {
        Restore-PrivateDisclosureRecoveryBundle `
            -BundlePath $bundlePath `
            -StoreRoot $wrongPassStore `
            -PassphraseBytes (New-FixturePassphraseBytes -Value $wrongPassphraseText)
    } -FailureMessage "A wrong recovery passphrase was accepted."
    if (Test-Path -LiteralPath $wrongPassStore) {
        throw "A wrong passphrase created a destination store."
    }

    Copy-Item -LiteralPath $bundlePath -Destination $tamperedStore -Recurse
    $tamperFile = Get-ChildItem -LiteralPath (Join-Path $tamperedStore "objects") -File | Select-Object -First 1
    $tamperBytes = [System.IO.File]::ReadAllBytes($tamperFile.FullName)
    try {
        $tamperBytes[$tamperBytes.Length - 1] = $tamperBytes[$tamperBytes.Length - 1] -bxor 1
        [System.IO.File]::WriteAllBytes($tamperFile.FullName, $tamperBytes)
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $tamperBytes
    }
    Assert-FixtureThrows -Action {
        Restore-PrivateDisclosureRecoveryBundle `
            -BundlePath $tamperedStore `
            -StoreRoot ($tamperedStore + "-restored") `
            -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    } -FailureMessage "A modified encrypted object passed authenticated restore."
    if (Test-Path -LiteralPath ($tamperedStore + "-restored")) {
        throw "A tampered bundle created a destination store."
    }

    Copy-Item -LiteralPath $bundlePath -Destination $tamperedManifestBundle -Recurse
    $tamperedManifestPath = Join-Path $tamperedManifestBundle "manifest.cobenc"
    $tamperedManifestBytes = [System.IO.File]::ReadAllBytes($tamperedManifestPath)
    try {
        $tamperedManifestBytes[$tamperedManifestBytes.Length - 1] = $tamperedManifestBytes[$tamperedManifestBytes.Length - 1] -bxor 1
        [System.IO.File]::WriteAllBytes($tamperedManifestPath, $tamperedManifestBytes)
    }
    finally {
        Clear-PrivateDisclosureRecoveryBytes -Bytes $tamperedManifestBytes
    }
    Assert-FixtureThrows -Action {
        Restore-PrivateDisclosureRecoveryBundle `
            -BundlePath $tamperedManifestBundle `
            -StoreRoot $tamperedManifestStore `
            -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    } -FailureMessage "A modified encrypted manifest passed authentication."
    if (Test-Path -LiteralPath $tamperedManifestStore) {
        throw "A tampered manifest created a destination store."
    }

    [System.IO.Directory]::CreateDirectory($occupiedStore) | Out-Null
    $sentinelPath = Join-Path $occupiedStore "synthetic-sentinel.txt"
    [System.IO.File]::WriteAllText($sentinelPath, "synthetic destination sentinel")
    Assert-FixtureThrows -Action {
        Restore-PrivateDisclosureRecoveryBundle `
            -BundlePath $bundlePath `
            -StoreRoot $occupiedStore `
            -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    } -FailureMessage "Restore overwrote a pre-existing destination."
    if ([System.IO.File]::ReadAllText($sentinelPath) -cne "synthetic destination sentinel") {
        throw "Restore modified a pre-existing destination file."
    }

    $collisionSnapshot = (Get-ChildItem -LiteralPath $bundlePath -File -Recurse -Force | Measure-Object -Property Length -Sum).Sum
    Assert-FixtureThrows -Action {
        Export-PrivateDisclosureRecoveryBundle `
            -StoreRoot $sourceStore `
            -BundlePath $bundlePath `
            -PassphraseBytes (New-FixturePassphraseBytes -Value $passphraseText)
    } -FailureMessage "Export overwrote an existing recovery bundle."
    $collisionAfter = (Get-ChildItem -LiteralPath $bundlePath -File -Recurse -Force | Measure-Object -Property Length -Sum).Sum
    if ($collisionSnapshot -ne $collisionAfter) {
        throw "A refused export changed the existing recovery bundle."
    }

    $aliasTestResult = if ($shortPathAliasTested) { "short-path alias boundary" } else { "canonical path boundary" }
    Write-Output "Synthetic private recovery test passed: authenticated AES-GCM bundle, current-user DPAPI restore, secret-byte type and cleanup checks, aggregate and free-space preflight, $aliasTestResult, byte/hash/provenance preservation, wrong-passphrase and tamper rejection, and no-overwrite safeguards."
}
finally {
    Clear-PrivateDisclosureRecoveryBytes -Bytes $fixtureOne
    Clear-PrivateDisclosureRecoveryBytes -Bytes $fixtureTwo
    Clear-PrivateDisclosureRecoveryBytes -Bytes $privateMarker
    Clear-PrivateDisclosureRecoveryBytes -Bytes $urlMarker
    Clear-PrivateDisclosureRecoveryBytes -Bytes $referenceMarker
    Clear-PrivateDisclosureRecoveryBytes -Bytes $secureExpectedBytes
    Clear-PrivateDisclosureRecoveryBytes -Bytes $secureConvertedBytes
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticCryptoInput
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticDpapiCiphertext
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticDpapiPlaintext
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticRecoveryKey
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticAssociatedData
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticKeyPassphrase
    Clear-PrivateDisclosureRecoveryBytes -Bytes $syntheticKeySalt
    if ($null -ne $secureString) { $secureString.Dispose() }
    if ($null -ne $passphraseText) { $passphraseText = $null }
    if ($null -ne $wrongPassphraseText) { $wrongPassphraseText = $null }
    if ($null -ne $secureTestText) { $secureTestText = $null }

    $resolvedTestRoot = [System.IO.Path]::GetFullPath($testRoot)
    $allowedTempPrefix = $tempRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($resolvedTestRoot.StartsWith($allowedTempPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $resolvedTestRoot) -like "CapitalObservatory-private-recovery-test-*") {
        if (Test-Path -LiteralPath $resolvedTestRoot -PathType Container) {
            Remove-Item -LiteralPath $resolvedTestRoot -Recurse -Force
        }
    }
}
