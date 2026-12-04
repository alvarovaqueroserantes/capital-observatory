[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force

$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$testRoot = Join-Path $tempRoot ("CapitalObservatory-private-store-test-" + [guid]::NewGuid().ToString("N"))
$fixturePath = Join-Path $tempRoot ("CapitalObservatory-synthetic-pdf-" + [guid]::NewGuid().ToString("N") + ".pdf")
$badFixturePath = Join-Path $tempRoot ("CapitalObservatory-synthetic-invalid-" + [guid]::NewGuid().ToString("N") + ".pdf")
$fixtureText = "%PDF-1.7" + [char]10 + "% synthetic-only fixture; no report data" + [char]10
$fixtureBytes = [System.Text.Encoding]::ASCII.GetBytes($fixtureText)
$secondFixtureBytes = $null

try {
    [System.IO.File]::WriteAllBytes($fixturePath, $fixtureBytes)
    [System.IO.File]::WriteAllText($badFixturePath, "synthetic invalid fixture")

    $first = Import-PrivateDisclosurePdf -SourceId F06 -SourceUrl "https://efdsearch.senate.gov/search/home/" -Path $fixturePath -StoreRoot $testRoot
    if ($first.Result -ne "imported") {
        throw "Synthetic import did not create a new encrypted record."
    }
    $second = Import-PrivateDisclosurePdf -SourceId F06 -SourceUrl "https://efdsearch.senate.gov/search/home/" -Path $fixturePath -StoreRoot $testRoot
    if ($second.Result -ne "duplicate" -or $second.DocumentId -ne $first.DocumentId) {
        throw "Content-hash duplicate detection failed."
    }

    $secondFixtureBytes = [System.Text.Encoding]::ASCII.GetBytes("%PDF-1.7" + [char]10 + "% second synthetic-only fixture" + [char]10)
    [System.IO.File]::WriteAllBytes($fixturePath, $secondFixtureBytes)
    $third = Import-PrivateDisclosurePdf -SourceId F06 -SourceUrl "https://efdsearch.senate.gov/search/home/" -Path $fixturePath -StoreRoot $testRoot
    if ($third.Result -ne "imported" -or $third.DocumentId -eq $first.DocumentId) {
        throw "A second unique record did not atomically update the encrypted manifest."
    }
    $house = Import-PrivateDisclosurePdf -SourceId F05 -SourceUrl "https://disclosures-clerk.house.gov/FinancialDisclosure" -Path $fixturePath -StoreRoot $testRoot
    $oge = Import-PrivateDisclosurePdf -SourceId F07 -SourceUrl "https://www.oge.gov/" -Path $fixturePath -StoreRoot $testRoot
    if ($house.Result -ne "imported" -or $oge.Result -ne "imported") {
        throw "An official source host was rejected for F05 or F07."
    }

    $memoryPdfBytes = [System.Text.Encoding]::ASCII.GetBytes("%PDF-1.7`n% third synthetic-only fixture`n")
    $inMemoryHouse = Import-PrivateDisclosurePdfBytes `
        -SourceId F05 `
        -SourceUrl "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/fixture-doc-id.pdf" `
        -Bytes $memoryPdfBytes `
        -FilingDate "2026-10-04" `
        -ReportReference "House:F05:2026:fixture-doc-id" `
        -StoreRoot $testRoot
    if ($inMemoryHouse.Result -ne "imported" -or
        -not (Test-PrivateDisclosureReferenceExists -SourceId F05 -ReportReference "House:F05:2026:fixture-doc-id" -StoreRoot $testRoot) -or
        @(Get-PrivateDisclosureReportReferences -SourceId F05 -StoreRoot $testRoot).Count -ne 1) {
        throw "In-memory House capture or encrypted report-reference lookup failed."
    }
    [Array]::Clear($memoryPdfBytes, 0, $memoryPdfBytes.Length)

    $paths = Get-PrivateDisclosureStorePaths -Root $testRoot
    $storedObject = Join-Path $paths.Objects ($first.DocumentId + ".dpapi")
    $ciphertext = [System.IO.File]::ReadAllBytes($storedObject)
    if ([Convert]::ToBase64String($ciphertext) -ceq [Convert]::ToBase64String($fixtureBytes)) {
        throw "The stored object is not encrypted."
    }
    $manifestCiphertext = [System.IO.File]::ReadAllBytes($paths.Manifest)
    $plainSourceText = [System.Text.Encoding]::UTF8.GetBytes("efdsearch.senate.gov")
    $manifestHasPlainSource = $false
    for ($i = 0; $i -le ($manifestCiphertext.Length - $plainSourceText.Length); $i++) {
        $matches = $true
        for ($j = 0; $j -lt $plainSourceText.Length; $j++) {
            if ($manifestCiphertext[$i + $j] -ne $plainSourceText[$j]) {
                $matches = $false
                break
            }
        }
        if ($matches) {
            $manifestHasPlainSource = $true
            break
        }
    }
    if ($manifestHasPlainSource) {
        throw "The private manifest appears to expose source metadata."
    }

    $restored = Get-PrivateDisclosureDocument -DocumentId $first.DocumentId -StoreRoot $testRoot
    if ([Convert]::ToBase64String($restored.Bytes) -cne [Convert]::ToBase64String($fixtureBytes)) {
        throw "The local DPAPI round trip failed."
    }
    [Array]::Clear($restored.Bytes, 0, $restored.Bytes.Length)

    $status = Get-PrivateDisclosureStatus -StoreRoot $testRoot
    if ($status.TotalEncryptedDocuments -ne 5 -or
        $status.Sources[0].EncryptedDocuments -ne 2 -or
        $status.Sources[1].EncryptedDocuments -ne 2 -or
        $status.Sources[2].EncryptedDocuments -ne 1) {
        throw "The private store status boundary is incorrect."
    }
    $statusProperties = @($status.PSObject.Properties.Name | Sort-Object)
    if (($statusProperties -join ",") -ne "Sources,Store,TotalEncryptedDocuments") {
        throw "The private store status output includes fields outside its aggregate contract."
    }

    $rejectedHost = $false
    try {
        Import-PrivateDisclosurePdf -SourceId F06 -SourceUrl "https://example.com/report.pdf" -Path $fixturePath -StoreRoot $testRoot | Out-Null
    }
    catch {
        $rejectedHost = $true
    }
    if (-not $rejectedHost) {
        throw "An unapproved host was accepted."
    }

    $rejectedPdf = $false
    try {
        Import-PrivateDisclosurePdf -SourceId F06 -SourceUrl "https://efdsearch.senate.gov/search/home/" -Path $badFixturePath -StoreRoot $testRoot | Out-Null
    }
    catch {
        $rejectedPdf = $true
    }
    if (-not $rejectedPdf) {
        throw "A non-PDF input was accepted."
    }

    $currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $rootAcl = Get-Acl -LiteralPath $paths.Root
    $otherRules = @($rootAcl.Access | Where-Object { $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -ne $currentSid })
    if (-not $rootAcl.AreAccessRulesProtected -or $otherRules.Count -gt 0) {
        throw "The private store ACL is not restricted to the current Windows user."
    }
    foreach ($privateFile in @($paths.Manifest, $storedObject)) {
        $fileAcl = Get-Acl -LiteralPath $privateFile
        $fileOtherRules = @($fileAcl.Access | Where-Object { $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -ne $currentSid })
        if ($fileOtherRules.Count -gt 0) {
            throw "A protected file grants access to another Windows principal."
        }
    }

    $repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
    $defaultPaths = Get-PrivateDisclosureStorePaths
    $repoPrefix = $repoRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($defaultPaths.Root.StartsWith($repoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "The default private store path is inside the Git repository."
    }
    $composeText = [System.IO.File]::ReadAllText((Join-Path $repoRoot "infra/compose.yaml"))
    $backupLocalText = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot "Backup-Local.ps1"))
    $backupUploadText = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot "Upload-Backup-Offsite.ps1"))
    if ($composeText -match "private-disclosures" -or $backupLocalText -match "private-disclosures" -or $backupUploadText -match "private-disclosures") {
        throw "The local private store is referenced by a container mount or shared backup script."
    }

    Write-Output "Private local store smoke test passed: DPAPI round trip, encrypted manifest/object, deduplication, official-host allowlist, file and in-memory PDF capture, encrypted report-reference lookup, PDF signature, user-only ACL, aggregate-only status output, and Git/container/shared-backup separation."
}
finally {
    [Array]::Clear($fixtureBytes, 0, $fixtureBytes.Length)
    if ($null -ne $secondFixtureBytes) {
        [Array]::Clear($secondFixtureBytes, 0, $secondFixtureBytes.Length)
    }
    foreach ($path in @($fixturePath, $badFixturePath)) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            Remove-Item -LiteralPath $path -Force
        }
    }
    $resolvedTestRoot = [System.IO.Path]::GetFullPath($testRoot)
    $allowedTempPrefix = $tempRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($resolvedTestRoot.StartsWith($allowedTempPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $resolvedTestRoot) -like "CapitalObservatory-private-store-test-*") {
        if (Test-Path -LiteralPath $resolvedTestRoot -PathType Container) {
            Remove-Item -LiteralPath $resolvedTestRoot -Recurse -Force
        }
    }
}
