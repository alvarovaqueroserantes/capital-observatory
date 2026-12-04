[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$comparatorPath = Join-Path $PSScriptRoot 'Test-CommunityDisclosureSnapshot.ps1'
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$testRoot = Join-Path $tempRoot ('CapitalObservatory-community-contract-test-' + [guid]::NewGuid().ToString('N'))
$officialPath = Join-Path $testRoot 'official.json'
$communityPath = Join-Path $testRoot 'community.json'
$pendingOutputPath = Join-Path $testRoot 'pending.json'
$blockedOutputPath = Join-Path $testRoot 'blocked.json'
$reviewedOutputPath = Join-Path $testRoot 'reviewed.json'
$semanticOutputPath = Join-Path $testRoot 'semantic-mismatch.json'
$missingProvenancePath = Join-Path $testRoot 'missing-provenance.json'
$missingBuildOutput = Join-Path $testRoot 'missing-build-output.json'
$alteredProvenanceOutput = Join-Path $testRoot 'altered-provenance-output.json'
$badSemanticsOutput = Join-Path $testRoot 'bad-semantics-output.json'
$badDerivationOutput = Join-Path $testRoot 'bad-derivation-output.json'
$officialArtifactPath = Join-Path $testRoot 'official-metadata.json'
$communityArtifactPath = Join-Path $testRoot 'community-metadata.json'

function Assert-Fixture {
    param(
        [Parameter(Mandatory)][bool] $Condition,
        [Parameter(Mandatory)][string] $Message
    )
    if (-not $Condition) { throw $Message }
}

function Write-FixtureJson {
    param(
        [Parameter(Mandatory)][string] $Path,
        [Parameter(Mandatory)] $Value
    )
    $json = ConvertTo-Json -InputObject $Value -Depth 10 -Compress
    [System.IO.File]::WriteAllText($Path, $json, [System.Text.UTF8Encoding]::new($false))
}

function Get-FixtureArtifact {
    param(
        [Parameter(Mandatory)][string] $Path,
        [Parameter(Mandatory)][string] $DatasetId
    )
    $artifactKind = switch ($DatasetId) {
        'house_clerk_annual_index' { 'official_house_aggregate_metadata' }
        'r04_snapshot' { 'r04_snapshot_manifest_metadata' }
    }
    $reference = switch ($DatasetId) {
        'house_clerk_annual_index' { 'https://disclosures-clerk.house.gov/FinancialDisclosure' }
        'r04_snapshot' { 'https://huggingface.co/datasets/austin-starks/congressional-stock-trades' }
    }
    $buildId = switch ($DatasetId) {
        'house_clerk_annual_index' { 'synthetic-house-build-2026' }
        'r04_snapshot' { 'synthetic-r04-build-2026' }
    }
    [ordered]@{
        artifactKind = $artifactKind
        buildId = $buildId
        metadataReference = $reference
        metadataPath = $Path
        metadataSha256 = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    }
}

function New-TermsEvidence {
    param(
        [Parameter(Mandatory)][string] $DatasetId,
        [Parameter(Mandatory)][string] $Status
    )
    $reference = switch ($DatasetId) {
        'house_clerk_annual_index' { 'https://uscode.house.gov/view.xhtml?req=title:5%20section:13107' }
        'r04_snapshot' { 'https://huggingface.co/datasets/austin-starks/congressional-stock-trades/blob/main/LICENSE_DATA.md' }
    }
    $isReviewed = $Status -eq 'reviewed_private_local'
    [ordered]@{
        status = $Status
        reference = $reference
        versionId = if ($isReviewed) { 'synthetic-terms-2026-10-04' } else { 'unknown' }
        evidenceSha256 = if ($isReviewed) { ('a' * 64) } else { $null }
        reviewRecordId = if ($isReviewed) { 'synthetic-review-2026-10-04' } else { $null }
        reviewedAt = if ($isReviewed) { '2026-10-04T12:00:00Z' } else { $null }
    }
}

function New-OfficialFixture {
    param(
        [Parameter(Mandatory)][string] $TermsStatus,
        [string] $ArtifactPath = $officialArtifactPath
    )
    [ordered]@{
        schemaVersion = 'community-disclosure-aggregate/v1'
        datasetId = 'house_clerk_annual_index'
        snapshotAt = '2026-10-04T12:00:00Z'
        codeLicenseStatus = 'not_applicable'
        derivationMethod = 'publisher_metadata_only'
        publisherArtifact = Get-FixtureArtifact -Path $ArtifactPath -DatasetId 'house_clerk_annual_index'
        termsEvidence = New-TermsEvidence -DatasetId 'house_clerk_annual_index' -Status $TermsStatus
        aggregates = @(
            [ordered]@{ year = 2026; sourceScope = 'house'; reportClass = 'house_ptr'; yearBasis = 'filing_year'; periodStart = '2026-01-01'; periodEnd = '2026-10-04'; countKind = 'official_ptr_index_entries'; count = 0; observationStatus = 'observed'; gapKind = 'unknown'; gapCount = $null },
            [ordered]@{ year = 2025; sourceScope = 'house'; reportClass = 'house_ptr'; yearBasis = 'filing_year'; periodStart = '2025-01-01'; periodEnd = '2025-12-31'; countKind = 'official_ptr_index_entries'; count = $null; observationStatus = 'blocked'; gapKind = 'unknown'; gapCount = $null }
        )
    }
}

function New-CommunityFixture {
    param(
        [Parameter(Mandatory)][string] $TermsStatus,
        [string] $ArtifactPath = $communityArtifactPath,
        [string] $YearBasis = 'filing_year',
        [string] $ReportClass = 'house_ptr',
        [string] $PeriodEnd = '2026-10-04',
        [switch] $IncludeOutOfContractField,
        [switch] $OmitArtifactHash,
        [switch] $OmitBuildId,
        [string] $DerivationMethod = 'publisher_metadata_only'
    )
    $artifact = Get-FixtureArtifact -Path $ArtifactPath -DatasetId 'r04_snapshot'
    if ($OmitArtifactHash) { $artifact.Remove('metadataSha256') }
    if ($OmitBuildId) { $artifact.Remove('buildId') }
    $manifest = [ordered]@{
        schemaVersion = 'community-disclosure-aggregate/v1'
        datasetId = 'r04_snapshot'
        snapshotAt = '2026-10-04T12:00:00Z'
        codeLicenseStatus = 'mit'
        derivationMethod = $DerivationMethod
        publisherArtifact = $artifact
        termsEvidence = New-TermsEvidence -DatasetId 'r04_snapshot' -Status $TermsStatus
        aggregates = @(
            [ordered]@{ year = 2026; sourceScope = 'house'; reportClass = $ReportClass; yearBasis = $YearBasis; periodStart = '2026-01-01'; periodEnd = $PeriodEnd; countKind = 'community_distinct_filing_documents'; count = 0; observationStatus = 'observed'; gapKind = 'unknown'; gapCount = $null },
            [ordered]@{ year = 2025; sourceScope = 'house'; reportClass = 'house_ptr'; yearBasis = 'filing_year'; periodStart = '2025-01-01'; periodEnd = '2025-12-31'; countKind = 'community_distinct_filing_documents'; count = 7; observationStatus = 'observed'; gapKind = 'unparsed_or_paper_filings'; gapCount = 1 }
        )
    }
    if ($IncludeOutOfContractField) { $manifest['rows'] = @('synthetic-row-must-be-rejected') }
    return $manifest
}

function Invoke-ExpectedRejection {
    param(
        [Parameter(Mandatory)][string] $Official,
        [Parameter(Mandatory)][string] $Community,
        [Parameter(Mandatory)][string] $Output
    )
    $rejected = $false
    try {
        & $comparatorPath -OfficialManifest $Official -CommunityManifest $Community -OutputPath $Output | Out-Null
    }
    catch {
        $rejected = $true
    }
    return ($rejected -and -not (Test-Path -LiteralPath $Output))
}

try {
    [System.IO.Directory]::CreateDirectory($testRoot) | Out-Null
    Write-FixtureJson -Path $officialArtifactPath -Value ([ordered]@{ type = 'synthetic-aggregate-metadata'; buildId = 'synthetic-house-build-2026' })
    Write-FixtureJson -Path $communityArtifactPath -Value ([ordered]@{ type = 'synthetic-aggregate-metadata'; buildId = 'synthetic-r04-build-2026' })

    Write-FixtureJson -Path $officialPath -Value (New-OfficialFixture -TermsStatus 'pending')
    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'pending')
    & $comparatorPath -OfficialManifest $officialPath -CommunityManifest $communityPath -OutputPath $pendingOutputPath | Out-Null
    $pending = Get-Content -LiteralPath $pendingOutputPath -Raw | ConvertFrom-Json -DateKind String
    Assert-Fixture -Condition ($pending.termsGate -ceq 'pending') -Message 'Pending terms were not distinguished from blocked terms.'
    Assert-Fixture -Condition ($pending.comparisons[0].status -ceq 'held_for_terms_review' -and
        $null -eq $pending.comparisons[0].communityMinusOfficial) -Message 'Pending terms allowed arithmetic.'

    Write-FixtureJson -Path $officialPath -Value (New-OfficialFixture -TermsStatus 'blocked')
    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'pending')
    & $comparatorPath -OfficialManifest $officialPath -CommunityManifest $communityPath -OutputPath $blockedOutputPath | Out-Null
    $blockedTerms = Get-Content -LiteralPath $blockedOutputPath -Raw | ConvertFrom-Json -DateKind String
    Assert-Fixture -Condition ($blockedTerms.termsGate -ceq 'blocked' -and
        $blockedTerms.comparisons[0].status -ceq 'held_for_terms_blocked') -Message 'Blocked terms were not distinguished.'
    Assert-Fixture -Condition ($null -eq $blockedTerms.comparisons[0].officialCount -and
        $null -eq $blockedTerms.comparisons[0].communityCount) -Message 'Blocked terms exposed counts.'

    Write-FixtureJson -Path $officialPath -Value (New-OfficialFixture -TermsStatus 'reviewed_private_local')
    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local')
    & $comparatorPath -OfficialManifest $officialPath -CommunityManifest $communityPath -OutputPath $reviewedOutputPath | Out-Null
    $reviewed = Get-Content -LiteralPath $reviewedOutputPath -Raw | ConvertFrom-Json -DateKind String
    Assert-Fixture -Condition ($reviewed.privacyClass -ceq 'local-path/no-network' -and
        $reviewed.privacyGuarantee -eq $false -and $reviewed.cloudSyncChecked -eq $false -and
        $reviewed.officialEvidence -eq $false -and $reviewed.coverageClaim -eq $false) -Message 'Privacy/provenance claims were overstated.'
    Assert-Fixture -Condition ($reviewed.publisherMetadataHashesVerified -eq $true -and
        $reviewed.publisherAuthenticityVerified -eq $false) -Message 'Publisher hash/authenticity distinction was lost.'
    $zero = @($reviewed.comparisons | Where-Object { $_.year -eq 2026 })[0]
    Assert-Fixture -Condition ($zero.status -ceq 'count_comparison_with_gaps_or_unknowns' -and
        $zero.communityMinusOfficial -eq 0 -and $null -eq $zero.communityToOfficialCountRatio) -Message 'Observed zero-count handling was incorrect.'
    $unobserved = @($reviewed.comparisons | Where-Object { $_.year -eq 2025 })[0]
    Assert-Fixture -Condition ($unobserved.status -ceq 'source_not_observed' -and
        $null -eq $unobserved.communityMinusOfficial) -Message 'A blocked official request was treated as zero.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local' -YearBasis 'transaction_year')
    $semanticOutputPath = Join-Path $testRoot 'semantic-mismatch.json'
    & $comparatorPath -OfficialManifest $officialPath -CommunityManifest $communityPath -OutputPath $semanticOutputPath | Out-Null
    $semantic = Get-Content -LiteralPath $semanticOutputPath -Raw | ConvertFrom-Json -DateKind String
    $semantic2026 = @($semantic.comparisons | Where-Object { $_.year -eq 2026 })[0]
    Assert-Fixture -Condition ($semantic2026.status -ceq 'semantic_mismatch' -and
        $null -eq $semantic2026.officialCount -and $null -eq $semantic2026.communityCount -and
        $null -eq $semantic2026.communityMinusOfficial) -Message 'Incompatible year semantics were compared.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local' -ReportClass 'senate_ptr')
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath -Community $communityPath -Output $badSemanticsOutput) `
        -Message 'A report class incompatible with sourceScope was accepted.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local' -OmitArtifactHash)
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath -Community $communityPath -Output $missingProvenancePath) `
        -Message 'Missing publisher metadata hash was accepted.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local' -OmitBuildId)
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath -Community $communityPath -Output $missingBuildOutput) `
        -Message 'Missing immutable publisher build ID was accepted.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local' -DerivationMethod 'row_scan')
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath -Community $communityPath -Output $badDerivationOutput) `
        -Message 'A derivation method other than publisher metadata was accepted.'

    Write-FixtureJson -Path $communityPath -Value (New-CommunityFixture -TermsStatus 'reviewed_private_local')
    [System.IO.File]::AppendAllText($communityArtifactPath, ' altered')
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath -Community $communityPath -Output $alteredProvenanceOutput) `
        -Message 'Altered publisher metadata did not fail its pinned hash check.'

    $pathOutput = Join-Path $testRoot 'path-rejection.json'
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official (Join-Path $PSScriptRoot 'not-a-manifest.json') `
        -Community $communityPath -Output $pathOutput) -Message 'A repository input path was accepted.'
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official $officialPath `
        -Community $communityPath -Output (Join-Path $PSScriptRoot 'must-not-be-written.json')) `
        -Message 'A repository output path was accepted.'
    Assert-Fixture -Condition (Invoke-ExpectedRejection -Official '\\example.invalid\share\manifest.json' `
        -Community $communityPath -Output $pathOutput) -Message 'A network input path was accepted.'

    Write-Output 'Synthetic community comparison checks passed: terms states, semantic mismatch, derivation/provenance/hash validation, local path rejection, and zero/unobserved handling.'
}
finally {
    $resolvedTestRoot = [System.IO.Path]::GetFullPath($testRoot)
    $resolvedTempRoot = [System.IO.Path]::GetFullPath($tempRoot).TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($resolvedTestRoot.StartsWith($resolvedTempRoot, [System.StringComparison]::OrdinalIgnoreCase) -and
        (Test-Path -LiteralPath $resolvedTestRoot -PathType Container)) {
        Remove-Item -LiteralPath $resolvedTestRoot -Recurse -Force
    }
}
