Set-StrictMode -Version Latest
$script:PoliticalDisclosureLineageStores = @{}

function New-PoliticalDisclosureLineageStore {
    [CmdletBinding()]
    param()

    $storeId = [guid]::NewGuid().ToString("N")
    $state = [pscustomobject][ordered]@{
        schema_version    = 1
        filing_versions   = [System.Collections.Generic.List[object]]::new()
        parser_runs       = [System.Collections.Generic.List[object]]::new()
        observations      = [System.Collections.Generic.List[object]]::new()
        amendment_links   = [System.Collections.Generic.List[object]]::new()
        row_corrections   = [System.Collections.Generic.List[object]]::new()
        event_links       = [System.Collections.Generic.List[object]]::new()
    }
    $handle = [pscustomobject][ordered]@{ store_id = $storeId }
    $script:PoliticalDisclosureLineageStores[$storeId] = [pscustomobject]@{
        handle = $handle
        state = $state
    }
    return $handle
}

function Get-PrivatePoliticalDisclosureLineageState {
    param([Parameter(Mandatory)]$Store)

    if ($null -eq $Store -or $null -eq $Store.PSObject.Properties["store_id"]) {
        throw "The political-disclosure lineage handle is invalid or has been released."
    }
    $storeId = [string]$Store.store_id
    if (-not $script:PoliticalDisclosureLineageStores.ContainsKey($storeId)) {
        throw "The political-disclosure lineage handle is invalid or has been released."
    }
    $entry = $script:PoliticalDisclosureLineageStores[$storeId]
    if (-not [object]::ReferenceEquals($Store, $entry.handle)) {
        throw "The political-disclosure lineage handle is invalid or has been released."
    }
    return $entry.state
}

function Copy-PoliticalDisclosureRecord {
    param([Parameter(Mandatory)]$Record)

    $copy = [ordered]@{}
    foreach ($property in $Record.PSObject.Properties) {
        $value = $property.Value
        if ($value -is [array]) { $value = $value.Clone() }
        $copy[$property.Name] = $value
    }
    return [pscustomobject]$copy
}

function Remove-PoliticalDisclosureLineageStore {
    [CmdletBinding()]
    param([Parameter(Mandatory)]$Store)

    $null = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    $storeId = [string]$Store.store_id
    [void]$script:PoliticalDisclosureLineageStores.Remove($storeId)
}

function Get-PoliticalDisclosureLineageSnapshot {
    [CmdletBinding()]
    param([Parameter(Mandatory)]$Store)

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    [pscustomobject][ordered]@{
        schema_version  = $state.schema_version
        filing_versions = @($state.filing_versions | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
        parser_runs     = @($state.parser_runs | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
        observations    = @($state.observations | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
        amendment_links = @($state.amendment_links | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
        row_corrections = @($state.row_corrections | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
        event_links     = @($state.event_links | ForEach-Object { Copy-PoliticalDisclosureRecord -Record $_ })
    }
}

function ConvertTo-PoliticalDisclosureDate {
    param(
        [AllowNull()][string]$Value,
        [Parameter(Mandatory)][string]$FieldName
    )

    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    $parsed = [datetime]::MinValue
    if (-not [datetime]::TryParseExact(
        $Value,
        "yyyy-MM-dd",
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::None,
        [ref]$parsed
    )) {
        throw "$FieldName must use YYYY-MM-DD."
    }
    return $Value
}

function ConvertTo-PoliticalDisclosureUtcTimestamp {
    param(
        [AllowNull()][string]$Value,
        [Parameter(Mandatory)][string]$FieldName,
        [switch]$Optional
    )

    if ([string]::IsNullOrWhiteSpace($Value)) {
        if ($Optional) { return $null }
        throw "$FieldName is required."
    }
    if ($Value -notmatch '(?:Z|[+-]\d{2}:\d{2})$') {
        throw "$FieldName must include an explicit UTC offset."
    }

    $parsed = [datetimeoffset]::MinValue
    if (-not [datetimeoffset]::TryParse(
        $Value,
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::RoundtripKind,
        [ref]$parsed
    )) {
        throw "$FieldName must be a valid ISO-8601 timestamp."
    }
    return $parsed.ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.fffffffZ", [System.Globalization.CultureInfo]::InvariantCulture)
}

function Get-PoliticalDisclosureById {
    param(
        [Parameter(Mandatory)][System.Collections.IEnumerable]$Items,
        [Parameter(Mandatory)][string]$PropertyName,
        [Parameter(Mandatory)][string]$Id
    )
    return @($Items | Where-Object { [string]$_.$PropertyName -ceq $Id } | Select-Object -First 1)
}

function Add-PoliticalDisclosureFilingVersion {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$VersionId,
        [Parameter(Mandatory)][ValidateSet("F05", "F06", "F07")][string]$SourceId,
        [AllowNull()][string]$SourceFilingId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$DocumentId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$SourceUrl,
        [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$Sha256,
        [Parameter(Mandatory)][AllowEmptyString()][string]$FormLabel,
        [AllowNull()][string]$FilingDate,
        [AllowNull()][string]$PublicationAt,
        [ValidateSet("exact", "minute", "day", "unknown")][string]$PublicationPrecision = "unknown",
        [AllowNull()][string]$PublicationEvidenceReference,
        [Parameter(Mandatory)][string]$ObservedAt,
        [Parameter(Mandatory)][string]$IngestedAt
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $VersionId).Count -gt 0) {
        throw "Filing version ID already exists; filing versions are append-only."
    }

    $uri = $null
    if (-not [uri]::TryCreate($SourceUrl, [System.UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -ne "https" -or
        -not [string]::IsNullOrEmpty($uri.UserInfo)) {
        throw "SourceUrl must be an absolute HTTPS URL without embedded credentials."
    }

    $normalizedFilingDate = ConvertTo-PoliticalDisclosureDate -Value $FilingDate -FieldName "FilingDate"
    $normalizedPublicationAt = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $PublicationAt -FieldName "PublicationAt" -Optional
    $normalizedObservedAt = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $ObservedAt -FieldName "ObservedAt"
    $normalizedIngestedAt = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $IngestedAt -FieldName "IngestedAt"
    $normalizedHash = $Sha256.ToLowerInvariant()
    $normalizedSourceFilingId = if ([string]::IsNullOrWhiteSpace($SourceFilingId)) { $null } else { $SourceFilingId }

    $duplicateContent = @()
    if (-not [string]::IsNullOrWhiteSpace($SourceFilingId)) {
        $duplicateContent = @($state.filing_versions | Where-Object {
            $_.source_id -ceq $SourceId -and
            $_.source_filing_id -ceq $SourceFilingId -and
            $_.sha256 -ceq $normalizedHash
        } | Select-Object -First 1)
    }
    if ($duplicateContent.Count -gt 0) {
        throw "This source filing ID and document hash are already registered."
    }

    $record = [pscustomobject][ordered]@{
        version_id                    = $VersionId
        source_id                     = $SourceId
        source_filing_id              = $normalizedSourceFilingId
        document_id                   = $DocumentId
        source_url                    = $SourceUrl
        sha256                        = $normalizedHash
        form_label                    = $FormLabel
        filing_date                   = $normalizedFilingDate
        publication_at_text           = $PublicationAt
        publication_at_utc            = $normalizedPublicationAt
        publication_precision         = $PublicationPrecision
        publication_evidence_reference = $PublicationEvidenceReference
        observed_at_utc               = $normalizedObservedAt
        ingested_at_utc               = $normalizedIngestedAt
        review_state                  = "unreviewed"
    }

    [void]$state.filing_versions.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Add-PoliticalDisclosureParserRun {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ParserRunId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$FilingVersionId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ParserVersion,
        [Parameter(Mandatory)][ValidateSet("success", "partial", "failed")][string]$ResultState,
        [Parameter(Mandatory)][string]$ParsedAt
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.parser_runs -PropertyName "parser_run_id" -Id $ParserRunId).Count -gt 0) {
        throw "Parser run ID already exists; parser runs are append-only."
    }
    $filing = @(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $FilingVersionId)
    if ($filing.Count -ne 1) { throw "The parser run must reference one registered filing version." }

    $record = [pscustomobject][ordered]@{
        parser_run_id     = $ParserRunId
        filing_version_id = $FilingVersionId
        parser_version    = $ParserVersion
        result_state      = $ResultState
        parsed_at_utc     = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $ParsedAt -FieldName "ParsedAt"
    }
    [void]$state.parser_runs.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Add-PoliticalDisclosureObservation {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ObservationId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ParserRunId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$RowAnchorId,
        [Parameter(Mandatory)][ValidateSet("reported_transaction", "holding_snapshot", "unknown")][string]$ObservationType,
        [Parameter(Mandatory)][AllowEmptyString()][string]$ReportedDateText,
        [AllowNull()][string]$TransactionDateStart,
        [AllowNull()][string]$TransactionDateEnd,
        [AllowNull()][string]$HoldingAsOfDate,
        [Parameter(Mandatory)][AllowEmptyString()][string]$ReportedAmountText,
        [Parameter(Mandatory)][AllowEmptyString()][string]$ReportedAssetLabel,
        [AllowNull()][string]$ReportedOwnerRole,
        [AllowNull()][string]$SourceRowReference
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.observations -PropertyName "observation_id" -Id $ObservationId).Count -gt 0) {
        throw "Observation ID already exists; observations are append-only."
    }
    $parserRun = @(Get-PoliticalDisclosureById -Items $state.parser_runs -PropertyName "parser_run_id" -Id $ParserRunId)
    if ($parserRun.Count -ne 1) { throw "The observation must reference one registered parser run." }
    if ($parserRun[0].result_state -eq "failed") {
        throw "Observations cannot be attached to a failed parser run."
    }

    $normalizedStart = ConvertTo-PoliticalDisclosureDate -Value $TransactionDateStart -FieldName "TransactionDateStart"
    $normalizedEnd = ConvertTo-PoliticalDisclosureDate -Value $TransactionDateEnd -FieldName "TransactionDateEnd"
    $normalizedHoldingDate = ConvertTo-PoliticalDisclosureDate -Value $HoldingAsOfDate -FieldName "HoldingAsOfDate"
    if ($ObservationType -eq "holding_snapshot") {
        if ($null -eq $normalizedHoldingDate -or $null -ne $normalizedStart -or $null -ne $normalizedEnd) {
            throw "A holding snapshot needs a holding as-of date and cannot carry transaction-date bounds."
        }
    }
    elseif ($null -ne $normalizedHoldingDate) {
        throw "HoldingAsOfDate is only valid for a holding_snapshot observation."
    }
    if (($null -eq $normalizedStart) -xor ($null -eq $normalizedEnd)) {
        throw "TransactionDateStart and TransactionDateEnd must either both be present or both be absent."
    }
    if ($null -ne $normalizedStart -and $normalizedStart -gt $normalizedEnd) {
        throw "Transaction date bounds are reversed."
    }
    $record = [pscustomobject][ordered]@{
        observation_id          = $ObservationId
        filing_version_id       = [string]$parserRun[0].filing_version_id
        parser_run_id           = $ParserRunId
        parser_version          = [string]$parserRun[0].parser_version
        row_anchor_id           = $RowAnchorId
        observation_type        = $ObservationType
        reported_date_text      = $ReportedDateText
        transaction_date_start  = $normalizedStart
        transaction_date_end    = $normalizedEnd
        holding_as_of_date      = $normalizedHoldingDate
        reported_amount_text    = $ReportedAmountText
        reported_asset_label    = $ReportedAssetLabel
        reported_owner_role     = $ReportedOwnerRole
        source_row_reference    = $SourceRowReference
        review_state            = "unreviewed"
    }
    [void]$state.observations.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Test-PoliticalDisclosureAmendmentCycle {
    param(
        [Parameter(Mandatory)]$State,
        [Parameter(Mandatory)][string]$OriginalVersionId,
        [Parameter(Mandatory)][string]$CorrectingVersionId
    )

    $pending = [System.Collections.Generic.Stack[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    $pending.Push($CorrectingVersionId)
    while ($pending.Count -gt 0) {
        $current = $pending.Pop()
        if ($current -ceq $OriginalVersionId) { return $true }
        if (-not $seen.Add($current)) { continue }
        foreach ($link in $State.amendment_links) {
            if ($link.original_version_id -ceq $current -and $link.review_state -ceq "confirmed") {
                $pending.Push([string]$link.correcting_version_id)
            }
        }
    }
    return $false
}

function Add-PoliticalDisclosureAmendmentLink {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$LinkId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$OriginalVersionId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$CorrectingVersionId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$EvidenceType,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$EvidenceReference,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ReviewedBy,
        [Parameter(Mandatory)][string]$ReviewedAt
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.amendment_links -PropertyName "link_id" -Id $LinkId).Count -gt 0) {
        throw "Amendment link ID already exists; lineage decisions are append-only."
    }
    $original = @(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $OriginalVersionId)
    $correcting = @(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $CorrectingVersionId)
    if ($original.Count -ne 1 -or $correcting.Count -ne 1) {
        throw "Both filing versions must exist before an amendment link can be confirmed."
    }
    if ($OriginalVersionId -ceq $CorrectingVersionId) { throw "A filing version cannot amend itself." }
    if ($original[0].source_id -cne $correcting[0].source_id) {
        throw "An amendment link must stay within one filing source."
    }
    if ($EvidenceType -eq "form_label_only") {
        throw "A form label alone cannot establish an amendment relationship."
    }
    if ($EvidenceType -notin @("official_amends_reference", "official_document_reference", "reviewer_verified")) {
        throw "EvidenceType must identify an explicit source reference or a reviewer-verified comparison."
    }
    if (Test-PoliticalDisclosureAmendmentCycle -State $state -OriginalVersionId $OriginalVersionId -CorrectingVersionId $CorrectingVersionId) {
        throw "The amendment link would create a lineage cycle."
    }

    $record = [pscustomobject][ordered]@{
        link_id               = $LinkId
        original_version_id   = $OriginalVersionId
        correcting_version_id = $CorrectingVersionId
        evidence_type         = $EvidenceType
        evidence_reference    = $EvidenceReference
        review_state          = "confirmed"
        reviewed_by           = $ReviewedBy
        reviewed_at_utc       = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $ReviewedAt -FieldName "ReviewedAt"
    }
    [void]$state.amendment_links.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Test-PoliticalDisclosureRowCorrectionCycle {
    param(
        [Parameter(Mandatory)]$State,
        [Parameter(Mandatory)][string]$PriorObservationId,
        [Parameter(Mandatory)][string]$ReplacementObservationId
    )

    $pending = [System.Collections.Generic.Stack[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    $pending.Push($ReplacementObservationId)
    while ($pending.Count -gt 0) {
        $current = $pending.Pop()
        if ($current -ceq $PriorObservationId) { return $true }
        if (-not $seen.Add($current)) { continue }
        foreach ($correction in $State.row_corrections) {
            if ($correction.prior_observation_id -ceq $current -and $correction.correction_type -ceq "supersedes") {
                $pending.Push([string]$correction.replacement_observation_id)
            }
        }
    }
    return $false
}

function Add-PoliticalDisclosureRowCorrection {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$CorrectionId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$PriorObservationId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$CorrectingFilingVersionId,
        [AllowNull()][string]$ReplacementObservationId,
        [Parameter(Mandatory)][ValidateSet("supersedes", "withdrawal")][string]$CorrectionType,
        [Parameter(Mandatory)][ValidateSet("explicit_source_cross_reference", "reviewer_verified")][string]$EvidenceType,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$EvidenceReference,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ReviewedBy,
        [Parameter(Mandatory)][string]$ReviewedAt
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.row_corrections -PropertyName "correction_id" -Id $CorrectionId).Count -gt 0) {
        throw "Row-correction ID already exists; correction decisions are append-only."
    }
    $prior = @(Get-PoliticalDisclosureById -Items $state.observations -PropertyName "observation_id" -Id $PriorObservationId)
    $correctingVersion = @(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $CorrectingFilingVersionId)
    if ($prior.Count -ne 1 -or $correctingVersion.Count -ne 1) {
        throw "The prior observation and correcting filing version must exist."
    }
    $priorVersionId = [string]$prior[0].filing_version_id
    $priorVersion = @(Get-PoliticalDisclosureById -Items $state.filing_versions -PropertyName "version_id" -Id $priorVersionId)
    if ($priorVersion.Count -ne 1 -or $priorVersion[0].source_id -cne $correctingVersion[0].source_id) {
        throw "A row correction must stay within one filing source."
    }
    if ($CorrectingFilingVersionId -cne $priorVersionId) {
        $amendmentEvidence = @($state.amendment_links | Where-Object {
            $_.original_version_id -ceq $priorVersionId -and
            $_.correcting_version_id -ceq $CorrectingFilingVersionId -and
            $_.review_state -ceq "confirmed"
        } | Select-Object -First 1)
        if ($amendmentEvidence.Count -eq 0) {
            throw "A cross-version row correction requires a confirmed filing amendment link."
        }
    }

    $normalizedReplacementId = if ([string]::IsNullOrWhiteSpace($ReplacementObservationId)) { $null } else { $ReplacementObservationId }
    if ($CorrectionType -eq "supersedes") {
        if ($null -eq $normalizedReplacementId) { throw "A supersedes correction requires a replacement observation." }
        if ($PriorObservationId -ceq $normalizedReplacementId) { throw "An observation cannot supersede itself." }
        $replacement = @(Get-PoliticalDisclosureById -Items $state.observations -PropertyName "observation_id" -Id $normalizedReplacementId)
        if ($replacement.Count -ne 1) { throw "The replacement observation must exist. Unknown rows stay separate." }
        if ($replacement[0].filing_version_id -cne $CorrectingFilingVersionId) {
            throw "The replacement observation must belong to the correcting filing version."
        }
        if (($replacement[0].observation_type -eq "holding_snapshot") -xor ($prior[0].observation_type -eq "holding_snapshot")) {
            throw "A holding snapshot cannot be silently converted to or from a transaction row."
        }
        if (Test-PoliticalDisclosureRowCorrectionCycle -State $state -PriorObservationId $PriorObservationId -ReplacementObservationId $normalizedReplacementId) {
            throw "The row correction would create a lineage cycle."
        }
    }
    elseif ($null -ne $normalizedReplacementId) {
        throw "A withdrawal correction must not name a replacement observation."
    }

    $record = [pscustomobject][ordered]@{
        correction_id                = $CorrectionId
        prior_observation_id         = $PriorObservationId
        correcting_filing_version_id = $CorrectingFilingVersionId
        replacement_observation_id   = $normalizedReplacementId
        correction_type              = $CorrectionType
        evidence_type                = $EvidenceType
        evidence_reference           = $EvidenceReference
        review_state                 = "confirmed"
        reviewed_by                  = $ReviewedBy
        reviewed_at_utc              = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $ReviewedAt -FieldName "ReviewedAt"
    }
    [void]$state.row_corrections.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Add-PoliticalDisclosureEconomicEventLink {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$LinkId,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$EconomicEventId,
        [Parameter(Mandatory)][ValidateCount(2, 100)][string[]]$ObservationIds,
        [Parameter(Mandatory)][ValidateSet("explicit_source_cross_reference", "reviewed_cross_filing_match")][string]$EvidenceType,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$EvidenceReference,
        [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ReviewedBy,
        [Parameter(Mandatory)][string]$ReviewedAt
    )

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    if (@(Get-PoliticalDisclosureById -Items $state.event_links -PropertyName "link_id" -Id $LinkId).Count -gt 0) {
        throw "Economic-event link ID already exists; lineage decisions are append-only."
    }
    if (@($ObservationIds | Select-Object -Unique).Count -ne $ObservationIds.Count) {
        throw "An economic-event link cannot repeat an observation ID."
    }

    $observations = [System.Collections.Generic.List[object]]::new()
    foreach ($observationId in $ObservationIds) {
        $found = @(Get-PoliticalDisclosureById -Items $state.observations -PropertyName "observation_id" -Id $observationId)
        if ($found.Count -ne 1) { throw "Every linked observation must exist. Unknown links stay separate." }
        if ($found[0].observation_type -cne "reported_transaction") {
            throw "Only explicitly reported transaction observations can join an economic event; holding snapshots stay separate."
        }
        [void]$observations.Add($found[0])
    }

    foreach ($existing in $state.event_links) {
        if ($existing.review_state -cne "confirmed") { continue }
        foreach ($observationId in $ObservationIds) {
            if ($existing.observation_ids -ccontains $observationId) {
                throw "An observation is already assigned to a confirmed economic event."
            }
        }
        if ($existing.economic_event_id -ceq $EconomicEventId) {
            throw "Economic event ID already exists; each confirmed event has one explicit membership decision."
        }
    }

    $record = [pscustomobject][ordered]@{
        link_id            = $LinkId
        economic_event_id  = $EconomicEventId
        observation_ids    = @($ObservationIds)
        evidence_type      = $EvidenceType
        evidence_reference = $EvidenceReference
        review_state       = "confirmed"
        reviewed_by        = $ReviewedBy
        reviewed_at_utc    = ConvertTo-PoliticalDisclosureUtcTimestamp -Value $ReviewedAt -FieldName "ReviewedAt"
    }
    [void]$state.event_links.Add($record)
    return Copy-PoliticalDisclosureRecord -Record $record
}

function Get-PoliticalDisclosureEconomicEventMembership {
    [CmdletBinding()]
    param([Parameter(Mandatory)]$Store)

    $state = Get-PrivatePoliticalDisclosureLineageState -Store $Store
    $membership = @{}
    foreach ($link in $state.event_links) {
        if ($link.review_state -ne "confirmed") { continue }
        foreach ($observationId in $link.observation_ids) {
            $membership[[string]$observationId] = [string]$link.economic_event_id
        }
    }

    $correctionStates = @{}
    foreach ($correction in $state.row_corrections) {
        $observationId = [string]$correction.prior_observation_id
        $newState = if ($correction.correction_type -eq "withdrawal") { "withdrawn" } else { "superseded" }
        if ($correctionStates.ContainsKey($observationId)) {
            $correctionStates[$observationId] = "correction_conflict"
        }
        else {
            $correctionStates[$observationId] = $newState
        }
    }

    foreach ($observation in $state.observations) {
        [pscustomobject][ordered]@{
            observation_id      = [string]$observation.observation_id
            observation_type    = [string]$observation.observation_type
            economic_event_id   = if ($membership.ContainsKey([string]$observation.observation_id)) { $membership[[string]$observation.observation_id] } else { $null }
            review_state        = if ($membership.ContainsKey([string]$observation.observation_id)) { "confirmed_link" } else { "unlinked_separate" }
            correction_state    = if ($correctionStates.ContainsKey([string]$observation.observation_id)) { $correctionStates[[string]$observation.observation_id] } else { "unchanged" }
        }
    }
}

Export-ModuleMember -Function New-PoliticalDisclosureLineageStore, Remove-PoliticalDisclosureLineageStore, Get-PoliticalDisclosureLineageSnapshot, Add-PoliticalDisclosureFilingVersion, Add-PoliticalDisclosureParserRun, Add-PoliticalDisclosureObservation, Add-PoliticalDisclosureAmendmentLink, Add-PoliticalDisclosureRowCorrection, Add-PoliticalDisclosureEconomicEventLink, Get-PoliticalDisclosureEconomicEventMembership
