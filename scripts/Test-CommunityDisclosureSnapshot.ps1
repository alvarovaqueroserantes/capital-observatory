[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string] $OfficialManifest,

    [Parameter(Mandatory = $true)]
    [string] $CommunityManifest,

    [Parameter(Mandatory = $true)]
    [string] $OutputPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($PSVersionTable.PSVersion.Major -lt 7 -or
    ($PSVersionTable.PSVersion.Major -eq 7 -and $PSVersionTable.PSVersion.Minor -lt 5)) {
    throw 'PowerShell 7.5 or newer is required.'
}

$script:RepositoryRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd(
    [System.IO.Path]::DirectorySeparatorChar,
    [System.IO.Path]::AltDirectorySeparatorChar
)
$script:RepositoryPrefix = $script:RepositoryRoot + [System.IO.Path]::DirectorySeparatorChar

function Resolve-LocalPath {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Path,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    if ([string]::IsNullOrWhiteSpace($Path)) {
        throw "$Label must be a local filesystem path."
    }

    if ($Path.StartsWith('\\', [StringComparison]::Ordinal) -or
        $Path.StartsWith('//', [StringComparison]::Ordinal)) {
        throw "$Label must not use a UNC or network path."
    }

    try {
        $fullPath = [System.IO.Path]::GetFullPath($Path)
    }
    catch {
        throw "$Label is not a valid local filesystem path."
    }

    if ($fullPath.StartsWith('\\', [StringComparison]::Ordinal) -or
        $fullPath.StartsWith('//', [StringComparison]::Ordinal)) {
        throw "$Label must not use a UNC or network path."
    }

    if ([System.Runtime.InteropServices.RuntimeInformation]::IsOSPlatform(
        [System.Runtime.InteropServices.OSPlatform]::Windows)) {
        $root = [System.IO.Path]::GetPathRoot($fullPath)
        if ($root -match '^([A-Za-z]):\\$') {
            $drive = Get-PSDrive -Name $Matches[1] -PSProvider FileSystem -ErrorAction SilentlyContinue
            if ($null -ne $drive -and
                ([string] $drive.Root).StartsWith('\\', [StringComparison]::Ordinal)) {
                throw "$Label must not use a mapped network drive."
            }
        }
    }

    return $fullPath
}

function Assert-NoReparsePathComponents {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Path,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    $cursor = [System.IO.Path]::GetFullPath($Path)
    while (-not [string]::IsNullOrWhiteSpace($cursor)) {
        $item = Get-Item -LiteralPath $cursor -ErrorAction SilentlyContinue
        if ($null -ne $item -and
            ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "$Label must not pass through a symbolic link or reparse point."
        }

        $parent = [System.IO.Path]::GetDirectoryName($cursor)
        if ([string]::IsNullOrWhiteSpace($parent) -or $parent -ceq $cursor) {
            break
        }
        $cursor = $parent
    }
}

function Assert-OutsideRepository {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Path,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    $fullPath = [System.IO.Path]::GetFullPath($Path)
    if ($fullPath.Equals($script:RepositoryRoot, [StringComparison]::OrdinalIgnoreCase) -or
        $fullPath.StartsWith($script:RepositoryPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "$Label must stay outside the repository."
    }
}

function Assert-AllowedHttpsReference {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Reference,

        [Parameter(Mandatory = $true)]
        [string[]] $AllowedHosts,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    $uri = $null
    if (-not [Uri]::TryCreate($Reference, [UriKind]::Absolute, [ref] $uri) -or
        $uri.Scheme -cne 'https' -or
        -not [string]::IsNullOrEmpty($uri.UserInfo) -or
        $uri.Host -cnotin $AllowedHosts) {
        throw "$Label must be an HTTPS reference on the approved source host."
    }
}

function Test-Sha256 {
    param(
        [AllowNull()]
        [object] $Value
    )

    return ($Value -is [string] -and $Value -cmatch '^[A-Fa-f0-9]{64}$')
}

function Test-SafeIdentifier {
    param(
        [AllowNull()]
        [object] $Value
    )

    return ($Value -is [string] -and $Value -cmatch '^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$')
}

function Assert-ExactKeys {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary] $Value,

        [Parameter(Mandatory = $true)]
        [string[]] $Expected,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    $actual = @($Value.Keys | ForEach-Object { [string] $_ } | Sort-Object -CaseSensitive)
    $expectedSorted = @($Expected | Sort-Object -CaseSensitive)
    if (($actual -join "`n") -cne ($expectedSorted -join "`n")) {
        throw "$Label has fields outside the metadata-only contract or is missing required fields."
    }
}

function Assert-NoDuplicateJsonProperties {
    param(
        [Parameter(Mandatory = $true)]
        [System.Text.Json.JsonElement] $Element,

        [Parameter(Mandatory = $true)]
        [string] $Label
    )

    if ($Element.ValueKind -eq [System.Text.Json.JsonValueKind]::Object) {
        $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($property in $Element.EnumerateObject()) {
            if (-not $seen.Add($property.Name)) {
                throw "$Label contains a repeated JSON property."
            }
            Assert-NoDuplicateJsonProperties -Element $property.Value -Label $Label
        }
    }
    elseif ($Element.ValueKind -eq [System.Text.Json.JsonValueKind]::Array) {
        foreach ($item in $Element.EnumerateArray()) {
            Assert-NoDuplicateJsonProperties -Element $item -Label $Label
        }
    }
}

function Test-IntegerValue {
    param(
        [AllowNull()]
        [object] $Value
    )

    return ($Value -is [byte] -or $Value -is [sbyte] -or
        $Value -is [short] -or $Value -is [ushort] -or
        $Value -is [int] -or $Value -is [uint] -or
        $Value -is [long] -or $Value -is [ulong])
}

function Read-AggregateManifest {
    param(
        [Parameter(Mandatory = $true)]
        [string] $Path,

        [Parameter(Mandatory = $true)]
        [ValidateSet('official', 'community')]
        [string] $Role
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "$Role manifest does not exist as a local file."
    }

    $file = Get-Item -LiteralPath $Path
    if ($file.Length -gt 1048576) {
        throw "$Role manifest exceeds the one-megabyte metadata limit."
    }
    Assert-NoReparsePathComponents -Path $Path -Label "$Role manifest"

    $json = Get-Content -LiteralPath $Path -Raw
    try {
        $document = [System.Text.Json.JsonDocument]::Parse($json)
        try {
            Assert-NoDuplicateJsonProperties -Element $document.RootElement -Label "$Role manifest"
        }
        finally {
            $document.Dispose()
        }

        $manifest = ConvertFrom-Json -InputObject $json -AsHashtable -Depth 10 -DateKind String
    }
    catch {
        throw "$Role manifest is not valid strict JSON metadata."
    }

    if ($manifest -isnot [System.Collections.IDictionary]) {
        throw "$Role manifest must contain one JSON object."
    }

    Assert-ExactKeys -Value $manifest -Expected @(
        'schemaVersion', 'datasetId', 'snapshotAt', 'codeLicenseStatus', 'derivationMethod',
        'publisherArtifact', 'termsEvidence', 'aggregates'
    ) -Label "$Role manifest"

    if ($manifest.schemaVersion -cne 'community-disclosure-aggregate/v1') {
        throw "$Role manifest uses an unsupported schema version."
    }

    $allowedDatasets = if ($Role -eq 'official') {
        @('house_clerk_annual_index', 'senate_efd_accession_aggregate', 'oge_direct_public_subset')
    }
    else {
        @('r04_snapshot', 'public_filings_corpus')
    }
    if ($manifest.datasetId -isnot [string] -or $manifest.datasetId -cnotin $allowedDatasets) {
        throw "$Role manifest datasetId is not in the approved metadata-only contract."
    }

    if ($manifest.snapshotAt -isnot [string] -or
        $manifest.snapshotAt -notmatch '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$') {
        throw "$Role manifest snapshotAt must be a UTC ISO 8601 timestamp ending in Z."
    }
    $parsedSnapshot = [DateTimeOffset]::MinValue
    if (-not [DateTimeOffset]::TryParse($manifest.snapshotAt, [ref] $parsedSnapshot)) {
        throw "$Role manifest snapshotAt is not a valid timestamp."
    }

    if ($manifest.codeLicenseStatus -isnot [string] -or
        $manifest.codeLicenseStatus -cnotin @('mit', 'other_reviewed', 'not_applicable', 'unknown')) {
        throw "$Role manifest codeLicenseStatus is invalid."
    }
    if ($manifest.derivationMethod -cne 'publisher_metadata_only') {
        throw "$Role derivationMethod must be publisher_metadata_only."
    }

    $artifactContract = switch ($manifest.datasetId) {
        'house_clerk_annual_index' {
            @{ kind = 'official_house_aggregate_metadata'; hosts = @('disclosures-clerk.house.gov') }
        }
        'senate_efd_accession_aggregate' {
            @{ kind = 'official_senate_aggregate_metadata'; hosts = @('efdsearch.senate.gov') }
        }
        'oge_direct_public_subset' {
            @{ kind = 'official_oge_subset_aggregate_metadata'; hosts = @('oge.gov', 'www.oge.gov', 'extapps2.oge.gov') }
        }
        'r04_snapshot' {
            @{ kind = 'r04_snapshot_manifest_metadata'; hosts = @('huggingface.co') }
        }
        'public_filings_corpus' {
            @{ kind = 'public_filings_aggregate_index'; hosts = @('publicfilings.org', 'www.publicfilings.org') }
        }
    }

    if ($manifest.publisherArtifact -isnot [System.Collections.IDictionary]) {
        throw "$Role manifest publisherArtifact must be an object."
    }
    Assert-ExactKeys -Value $manifest.publisherArtifact -Expected @(
        'artifactKind', 'buildId', 'metadataReference', 'metadataPath', 'metadataSha256'
    ) -Label "$Role publisherArtifact"
    if ($manifest.publisherArtifact.artifactKind -cne $artifactContract.kind -or
        -not (Test-SafeIdentifier $manifest.publisherArtifact.buildId) -or
        $manifest.publisherArtifact.buildId -ceq 'unknown') {
        throw "$Role publisher artifact kind or immutable buildId is invalid."
    }
    Assert-AllowedHttpsReference -Reference $manifest.publisherArtifact.metadataReference `
        -AllowedHosts $artifactContract.hosts -Label "$Role publisher metadataReference"
    if (-not (Test-Sha256 $manifest.publisherArtifact.metadataSha256)) {
        throw "$Role publisher metadataSha256 must be a SHA-256 hex digest."
    }

    $metadataPath = Resolve-LocalPath -Path $manifest.publisherArtifact.metadataPath `
        -Label "$Role publisher metadataPath"
    Assert-OutsideRepository -Path $metadataPath -Label "$Role publisher metadataPath"
    Assert-NoReparsePathComponents -Path $metadataPath -Label "$Role publisher metadataPath"
    if ([System.IO.Path]::GetExtension($metadataPath) -ine '.json' -or
        -not (Test-Path -LiteralPath $metadataPath -PathType Leaf)) {
        throw "$Role publisher metadataPath must identify a local JSON metadata artifact."
    }
    $metadataFile = Get-Item -LiteralPath $metadataPath
    if ($metadataFile.Length -gt 1048576) {
        throw "$Role publisher metadata artifact exceeds the one-megabyte limit."
    }
    $actualMetadataHash = (Get-FileHash -LiteralPath $metadataPath -Algorithm SHA256).Hash
    if ($actualMetadataHash -cne $manifest.publisherArtifact.metadataSha256.ToUpperInvariant()) {
        throw "$Role publisher metadata artifact hash does not match the pinned digest."
    }

    $termsHosts = switch ($manifest.datasetId) {
        'house_clerk_annual_index' { @('uscode.house.gov', 'www.govinfo.gov', 'govinfo.gov', 'disclosures-clerk.house.gov') }
        'senate_efd_accession_aggregate' { @('efdsearch.senate.gov', 'ethics.senate.gov', 'www.ethics.senate.gov') }
        'oge_direct_public_subset' { @('oge.gov', 'www.oge.gov', 'extapps2.oge.gov') }
        'r04_snapshot' { @('huggingface.co') }
        'public_filings_corpus' { @('publicfilings.org', 'www.publicfilings.org') }
    }
    if ($manifest.termsEvidence -isnot [System.Collections.IDictionary]) {
        throw "$Role manifest termsEvidence must be an object."
    }
    Assert-ExactKeys -Value $manifest.termsEvidence -Expected @(
        'status', 'reference', 'versionId', 'evidenceSha256', 'reviewRecordId', 'reviewedAt'
    ) -Label "$Role termsEvidence"
    if ($manifest.termsEvidence.status -isnot [string] -or
        $manifest.termsEvidence.status -cnotin @('reviewed_private_local', 'pending', 'blocked')) {
        throw "$Role termsEvidence status is invalid."
    }
    Assert-AllowedHttpsReference -Reference $manifest.termsEvidence.reference `
        -AllowedHosts $termsHosts -Label "$Role termsEvidence reference"
    if ($manifest.termsEvidence.versionId -isnot [string] -or
        ($manifest.termsEvidence.versionId -cne 'unknown' -and
            -not (Test-SafeIdentifier $manifest.termsEvidence.versionId))) {
        throw "$Role termsEvidence versionId is invalid."
    }
    if ($null -ne $manifest.termsEvidence.evidenceSha256 -and
        -not (Test-Sha256 $manifest.termsEvidence.evidenceSha256)) {
        throw "$Role termsEvidence evidenceSha256 must be null or a SHA-256 hex digest."
    }
    if ($manifest.termsEvidence.status -eq 'reviewed_private_local') {
        if ($manifest.termsEvidence.versionId -ceq 'unknown' -or
            -not (Test-Sha256 $manifest.termsEvidence.evidenceSha256) -or
            -not (Test-SafeIdentifier $manifest.termsEvidence.reviewRecordId) -or
            $manifest.termsEvidence.reviewedAt -isnot [string] -or
            $manifest.termsEvidence.reviewedAt -notmatch '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$') {
            throw "$Role reviewed terms require a version, evidence hash, reviewRecordId, and reviewedAt."
        }
    }
    elseif ($null -ne $manifest.termsEvidence.reviewRecordId -or
        $null -ne $manifest.termsEvidence.reviewedAt) {
        throw "$Role pending or blocked terms must not claim a completed review."
    }

    if ($manifest.aggregates -isnot [System.Collections.IList]) {
        throw "$Role manifest aggregates must be a JSON array."
    }

    $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $normalized = [System.Collections.Generic.List[object]]::new()
    foreach ($aggregate in $manifest.aggregates) {
        if ($aggregate -isnot [System.Collections.IDictionary]) {
            throw "$Role manifest contains an aggregate that is not an object."
        }
        Assert-ExactKeys -Value $aggregate -Expected @(
            'year', 'sourceScope', 'reportClass', 'yearBasis', 'periodStart', 'periodEnd',
            'countKind', 'count', 'observationStatus', 'gapKind', 'gapCount'
        ) -Label "$Role aggregate"

        if (-not (Test-IntegerValue $aggregate.year) -or [long] $aggregate.year -lt 1900 -or [long] $aggregate.year -gt 2200) {
            throw "$Role aggregate year must be a four-digit integer."
        }
        if ($aggregate.sourceScope -isnot [string] -or
            $aggregate.sourceScope -cnotin @('house', 'senate', 'oge')) {
            throw "$Role aggregate sourceScope is invalid."
        }
        if ($aggregate.yearBasis -isnot [string] -or
            $aggregate.yearBasis -cnotin @('filing_year', 'transaction_year', 'publication_year', 'reporting_period_year', 'unknown')) {
            throw "$Role aggregate yearBasis is invalid."
        }
        if ($aggregate.periodStart -isnot [string] -or $aggregate.periodEnd -isnot [string] -or
            $aggregate.periodStart -notmatch '^\d{4}-\d{2}-\d{2}$' -or
            $aggregate.periodEnd -notmatch '^\d{4}-\d{2}-\d{2}$') {
            throw "$Role aggregate periodStart and periodEnd must be ISO calendar dates."
        }
        $periodStart = [DateTime]::MinValue
        $periodEnd = [DateTime]::MinValue
        $dateStyle = [Globalization.DateTimeStyles]::None
        if (-not [DateTime]::TryParseExact($aggregate.periodStart, 'yyyy-MM-dd',
                [Globalization.CultureInfo]::InvariantCulture, $dateStyle, [ref] $periodStart) -or
            -not [DateTime]::TryParseExact($aggregate.periodEnd, 'yyyy-MM-dd',
                [Globalization.CultureInfo]::InvariantCulture, $dateStyle, [ref] $periodEnd) -or
            $periodStart -gt $periodEnd -or $periodStart.Year -ne [int] $aggregate.year -or
            $periodEnd.Year -ne [int] $aggregate.year) {
            throw "$Role aggregate period must be ordered and fall within its declared year."
        }

        if ($Role -eq 'official') {
            $expected = switch ($aggregate.sourceScope) {
                'house' { @{ dataset = 'house_clerk_annual_index'; reportClass = 'house_ptr'; kind = 'official_ptr_index_entries' } }
                'senate' { @{ dataset = 'senate_efd_accession_aggregate'; reportClass = 'senate_ptr'; kind = 'official_senate_ptr_accessions' } }
                'oge' { @{ dataset = 'oge_direct_public_subset'; reportClass = 'oge_direct_public_subset'; kind = 'official_direct_public_documents' } }
            }
            if ($aggregate.yearBasis -cne 'filing_year') {
                throw "$Role official annual aggregates must use filing_year."
            }
        }
        else {
            $expectedClass = switch ($aggregate.sourceScope) {
                'house' { 'house_ptr' }
                'senate' { 'senate_ptr' }
                'oge' { $null }
            }
            $expected = @{ dataset = $manifest.datasetId; reportClass = $expectedClass; kind = 'community_distinct_filing_documents' }
        }

        if ($manifest.datasetId -cne $expected.dataset -or
            $null -eq $expected.reportClass -or
            $aggregate.reportClass -isnot [string] -or
            $aggregate.reportClass -cne $expected.reportClass -or
            $aggregate.countKind -isnot [string] -or $aggregate.countKind -cne $expected.kind) {
            throw "$Role aggregate countKind is not allowed for its source and scope."
        }

        if ($aggregate.observationStatus -isnot [string] -or
            $aggregate.observationStatus -cnotin @('observed', 'not_observed', 'blocked', 'not_applicable')) {
            throw "$Role aggregate observationStatus is invalid."
        }

        if ($aggregate.observationStatus -eq 'observed') {
            if (-not (Test-IntegerValue $aggregate.count) -or [long] $aggregate.count -lt 0) {
                throw "$Role aggregate count must be a non-negative integer when observed."
            }
        }
        elseif ($null -ne $aggregate.count) {
            throw "$Role aggregate count must be null unless observationStatus is observed."
        }

        if ($aggregate.gapKind -isnot [string] -or
            $aggregate.gapKind -cnotin @('none', 'unparsed_or_paper_filings', 'declared_source_gap', 'unknown')) {
            throw "$Role aggregate gapKind is invalid."
        }
        if ($null -ne $aggregate.gapCount -and
            (-not (Test-IntegerValue $aggregate.gapCount) -or [long] $aggregate.gapCount -lt 0)) {
            throw "$Role aggregate gapCount must be null or a non-negative integer."
        }
        if ($aggregate.gapKind -eq 'none' -and $null -ne $aggregate.gapCount -and [long] $aggregate.gapCount -ne 0) {
            throw "$Role aggregate cannot report a positive gapCount with gapKind none."
        }

        $key = '{0}|{1}' -f [long] $aggregate.year, $aggregate.sourceScope
        if (-not $seen.Add($key)) {
            throw "$Role manifest repeats a year and sourceScope aggregate."
        }

        $normalized.Add([pscustomobject]@{
            year = [int] $aggregate.year
            sourceScope = [string] $aggregate.sourceScope
            reportClass = [string] $aggregate.reportClass
            yearBasis = [string] $aggregate.yearBasis
            periodStart = [string] $aggregate.periodStart
            periodEnd = [string] $aggregate.periodEnd
            count = if ($null -eq $aggregate.count) { $null } else { [long] $aggregate.count }
            observationStatus = [string] $aggregate.observationStatus
            gapKind = [string] $aggregate.gapKind
            gapCount = if ($null -eq $aggregate.gapCount) { $null } else { [long] $aggregate.gapCount }
        })
    }

    return [pscustomobject]@{
        datasetId = [string] $manifest.datasetId
        snapshotAt = [string] $manifest.snapshotAt
        codeLicenseStatus = [string] $manifest.codeLicenseStatus
        derivationMethod = [string] $manifest.derivationMethod
        publisherArtifact = [pscustomobject]@{
            artifactKind = [string] $manifest.publisherArtifact.artifactKind
            buildId = [string] $manifest.publisherArtifact.buildId
            metadataReference = [string] $manifest.publisherArtifact.metadataReference
            metadataSha256 = [string] $actualMetadataHash
        }
        termsEvidence = [pscustomobject]@{
            status = [string] $manifest.termsEvidence.status
            reference = [string] $manifest.termsEvidence.reference
            versionId = [string] $manifest.termsEvidence.versionId
            evidenceSha256 = if ($null -eq $manifest.termsEvidence.evidenceSha256) { $null } else { [string] $manifest.termsEvidence.evidenceSha256 }
            reviewRecordId = $manifest.termsEvidence.reviewRecordId
            reviewedAt = $manifest.termsEvidence.reviewedAt
        }
        aggregates = @($normalized.ToArray())
    }
}

$officialPath = Resolve-LocalPath -Path $OfficialManifest -Label 'OfficialManifest'
$communityPath = Resolve-LocalPath -Path $CommunityManifest -Label 'CommunityManifest'
$outputFullPath = Resolve-LocalPath -Path $OutputPath -Label 'OutputPath'
Assert-OutsideRepository -Path $officialPath -Label 'OfficialManifest'
Assert-OutsideRepository -Path $communityPath -Label 'CommunityManifest'
Assert-OutsideRepository -Path $outputFullPath -Label 'OutputPath'

$pathComparer = [StringComparer]::OrdinalIgnoreCase
if ($pathComparer.Equals($officialPath, $communityPath) -or
    $pathComparer.Equals($officialPath, $outputFullPath) -or
    $pathComparer.Equals($communityPath, $outputFullPath)) {
    throw 'Input and output paths must be three distinct local files.'
}
if ([System.IO.Path]::GetExtension($outputFullPath) -ine '.json') {
    throw 'OutputPath must use the .json extension.'
}
if (Test-Path -LiteralPath $outputFullPath) {
    throw 'OutputPath already exists; choose a new local output file.'
}
$outputDirectory = [System.IO.Path]::GetDirectoryName($outputFullPath)
if (-not (Test-Path -LiteralPath $outputDirectory -PathType Container)) {
    throw 'OutputPath parent directory must already exist locally.'
}
Assert-NoReparsePathComponents -Path $outputDirectory -Label 'OutputPath parent directory'

$official = Read-AggregateManifest -Path $officialPath -Role 'official'
$community = Read-AggregateManifest -Path $communityPath -Role 'community'

$officialByKey = @{}
foreach ($aggregate in $official.aggregates) {
    $officialByKey[('{0}|{1}' -f $aggregate.year, $aggregate.sourceScope)] = $aggregate
}
$communityByKey = @{}
foreach ($aggregate in $community.aggregates) {
    $communityByKey[('{0}|{1}' -f $aggregate.year, $aggregate.sourceScope)] = $aggregate
}

$termsStatuses = @($official.termsEvidence.status, $community.termsEvidence.status)
if ($termsStatuses -contains 'blocked') {
    $termsGate = 'blocked'
}
elseif ($termsStatuses -contains 'pending') {
    $termsGate = 'pending'
}
else {
    $termsGate = 'reviewed_private_local'
}
$termsReviewed = ($termsGate -eq 'reviewed_private_local')
$allKeys = @($officialByKey.Keys + $communityByKey.Keys | Sort-Object -Unique)
$comparisons = [System.Collections.Generic.List[object]]::new()

foreach ($key in $allKeys) {
    $officialAggregate = $officialByKey[$key]
    $communityAggregate = $communityByKey[$key]
    $keyParts = $key.Split('|', 2)
    $year = [int] $keyParts[0]
    $sourceScope = $keyParts[1]

    $record = [ordered]@{
        year = $year
        sourceScope = $sourceScope
        comparisonType = 'filing_document_count_only'
        officialReportClass = if ($null -eq $officialAggregate) { $null } else { $officialAggregate.reportClass }
        communityReportClass = if ($null -eq $communityAggregate) { $null } else { $communityAggregate.reportClass }
        officialYearBasis = if ($null -eq $officialAggregate) { $null } else { $officialAggregate.yearBasis }
        communityYearBasis = if ($null -eq $communityAggregate) { $null } else { $communityAggregate.yearBasis }
        officialPeriodStart = if ($null -eq $officialAggregate) { $null } else { $officialAggregate.periodStart }
        officialPeriodEnd = if ($null -eq $officialAggregate) { $null } else { $officialAggregate.periodEnd }
        communityPeriodStart = if ($null -eq $communityAggregate) { $null } else { $communityAggregate.periodStart }
        communityPeriodEnd = if ($null -eq $communityAggregate) { $null } else { $communityAggregate.periodEnd }
        status = $null
        officialCount = $null
        communityCount = $null
        communityMinusOfficial = $null
        communityToOfficialCountRatio = $null
        officialGapKind = if ($null -eq $officialAggregate) { 'unknown' } else { $officialAggregate.gapKind }
        officialGapCount = if ($null -eq $officialAggregate) { $null } else { $officialAggregate.gapCount }
        communityGapKind = if ($null -eq $communityAggregate) { 'unknown' } else { $communityAggregate.gapKind }
        communityGapCount = if ($null -eq $communityAggregate) { $null } else { $communityAggregate.gapCount }
    }

    if ($termsGate -eq 'blocked') {
        $record.status = 'held_for_terms_blocked'
    }
    elseif ($termsGate -eq 'pending') {
        $record.status = 'held_for_terms_review'
    }
    elseif ($null -eq $officialAggregate) {
        $record.status = 'missing_official_aggregate'
        $record.communityCount = if ($communityAggregate.observationStatus -eq 'observed') { $communityAggregate.count } else { $null }
    }
    elseif ($null -eq $communityAggregate) {
        $record.status = 'missing_community_aggregate'
        $record.officialCount = if ($officialAggregate.observationStatus -eq 'observed') { $officialAggregate.count } else { $null }
    }
    elseif ($officialAggregate.reportClass -cne $communityAggregate.reportClass -or
        $officialAggregate.yearBasis -cne $communityAggregate.yearBasis -or
        $officialAggregate.yearBasis -cne 'filing_year' -or
        $officialAggregate.periodStart -cne $communityAggregate.periodStart -or
        $officialAggregate.periodEnd -cne $communityAggregate.periodEnd) {
        $record.status = 'semantic_mismatch'
    }
    elseif ($officialAggregate.observationStatus -ne 'observed' -or
        $communityAggregate.observationStatus -ne 'observed') {
        $record.status = 'source_not_observed'
        $record.officialCount = if ($officialAggregate.observationStatus -eq 'observed') { $officialAggregate.count } else { $null }
        $record.communityCount = if ($communityAggregate.observationStatus -eq 'observed') { $communityAggregate.count } else { $null }
    }
    else {
        $record.officialCount = $officialAggregate.count
        $record.communityCount = $communityAggregate.count
        $record.communityMinusOfficial = [long] $communityAggregate.count - [long] $officialAggregate.count
        if ([long] $officialAggregate.count -gt 0) {
            $record.communityToOfficialCountRatio = [math]::Round(
                ([double] $communityAggregate.count / [double] $officialAggregate.count), 6
            )
        }

        if ($officialAggregate.gapKind -eq 'none' -and $communityAggregate.gapKind -eq 'none') {
            $record.status = 'count_comparison_with_no_declared_gaps'
        }
        else {
            $record.status = 'count_comparison_with_gaps_or_unknowns'
        }
    }

    $comparisons.Add([pscustomobject] $record)
}

$result = [ordered]@{
    schemaVersion = 'community-disclosure-comparison/v1'
    privacyClass = 'local-path/no-network'
    dataClass = 'aggregate_metadata_only'
    generatedAt = [DateTimeOffset]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    networkCallsMadeByTool = $false
    cloudSyncChecked = $false
    privacyGuarantee = $false
    officialEvidence = $false
    coverageClaim = $false
    termsGate = $termsGate
    officialDatasetId = $official.datasetId
    officialSnapshotAt = $official.snapshotAt
    officialCodeLicenseStatus = $official.codeLicenseStatus
    officialPublisherArtifact = $official.publisherArtifact
    officialTermsEvidence = $official.termsEvidence
    communityDatasetId = $community.datasetId
    communitySnapshotAt = $community.snapshotAt
    communityCodeLicenseStatus = $community.codeLicenseStatus
    communityPublisherArtifact = $community.publisherArtifact
    communityTermsEvidence = $community.termsEvidence
    publisherMetadataHashesVerified = $true
    publisherAuthenticityVerified = $false
    interpretation = 'Local-path/no-network metadata count arithmetic only; local publisher metadata hashes matched the supplied digests, but source authenticity and count truth were not independently verified. Results do not establish source completeness, unique economic events, official facts, or permission to retain or redistribute source records.'
    comparisons = @($comparisons.ToArray())
}

$serialized = ConvertTo-Json -InputObject $result -Depth 10
[System.IO.File]::WriteAllText($outputFullPath, $serialized + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
Write-Host 'Wrote private local aggregate comparison metadata.'
