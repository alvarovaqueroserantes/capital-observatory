[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PoliticalDisclosureVersioning.psm1") -Force

function Assert-True {
    param([Parameter(Mandatory)][bool]$Condition, [Parameter(Mandatory)][string]$Message)
    if (-not $Condition) { throw "Assertion failed: $Message" }
}

function Assert-ThrowsContaining {
    param(
        [Parameter(Mandatory)][scriptblock]$Action,
        [Parameter(Mandatory)][string]$ExpectedText
    )
    $didThrow = $false
    try { & $Action }
    catch {
        $didThrow = $true
        if ($_.Exception.Message -notlike "*$ExpectedText*") {
            throw "Expected an error containing '$ExpectedText'; received '$($_.Exception.Message)'."
        }
    }
    if (-not $didThrow) { throw "Expected an error containing '$ExpectedText', but no error was raised." }
}

$store = New-PoliticalDisclosureLineageStore
$syntheticHashA = "a" * 64
$syntheticHashB = "b" * 64
$syntheticHashC = "c" * 64
$syntheticHashD = "d" * 64
$syntheticHashE = "e" * 64

# Synthetic filing versions retain all independent date dimensions and their source identifiers.
$original = Add-PoliticalDisclosureFilingVersion -Store $store `
    -VersionId "synthetic-house-v1" -SourceId F05 -SourceFilingId "synthetic-house-report-001" `
    -DocumentId "synthetic-doc-001" -SourceUrl "https://example.invalid/synthetic/house-001.pdf" `
    -Sha256 $syntheticHashA -FormLabel "Periodic Transaction Report" -FilingDate "2026-02-01" `
    -PublicationAt "2026-02-02T10:15:00+01:00" -PublicationPrecision minute `
    -PublicationEvidenceReference "synthetic index row" -ObservedAt "2026-02-02T09:20:00Z" `
    -IngestedAt "2026-02-02T09:21:00Z"

Assert-True ($original.sha256 -ceq $syntheticHashA) "source hash is retained"
Assert-True ($original.source_filing_id -ceq "synthetic-house-report-001") "source filing identifier is retained"
Assert-True ($original.filing_date -ceq "2026-02-01") "filing date is distinct"
Assert-True ($original.publication_at_text -ceq "2026-02-02T10:15:00+01:00") "publication timestamp text is retained"
Assert-True ($original.publication_at_utc -ceq "2026-02-02T09:15:00.0000000Z") "publication time is normalized separately"
Assert-True ($original.observed_at_utc -ceq "2026-02-02T09:20:00.0000000Z") "observation time is distinct"
Assert-True ($original.ingested_at_utc -ceq "2026-02-02T09:21:00.0000000Z") "ingestion time is distinct"
Assert-True (-not $store.PSObject.Properties.Name.Contains("filing_versions")) "the store handle does not expose backing records"
$original.sha256 = $syntheticHashE
$detachedSnapshot = Get-PoliticalDisclosureLineageSnapshot -Store $store
$detachedSnapshot.filing_versions[0].sha256 = $syntheticHashC
$freshSnapshot = Get-PoliticalDisclosureLineageSnapshot -Store $store
Assert-True ($freshSnapshot.filing_versions[0].sha256 -ceq $syntheticHashA) "mutating the returned record and snapshot cannot alter stored records"

$unresolvedVersion = Add-PoliticalDisclosureFilingVersion -Store $store `
    -VersionId "synthetic-oge-unresolved-v1" -SourceId F07 -SourceFilingId $null `
    -DocumentId "synthetic-doc-unresolved" -SourceUrl "https://example.invalid/synthetic/oge-unresolved.pdf" `
    -Sha256 $syntheticHashD -FormLabel "" -ObservedAt "2026-02-02T09:30:00Z" `
    -IngestedAt "2026-02-02T09:31:00Z"
Assert-True ($null -eq $unresolvedVersion.source_filing_id) "unresolved source filing ID is retained as unknown"
Assert-True ($null -eq $unresolvedVersion.publication_at_utc) "unknown publication time stays null"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureFilingVersion -Store $store `
        -VersionId "synthetic-house-v1-duplicate" -SourceId F05 -SourceFilingId "synthetic-house-report-001" `
        -DocumentId "synthetic-doc-001" -SourceUrl "https://example.invalid/synthetic/house-001.pdf" `
        -Sha256 $syntheticHashA -FormLabel "Periodic Transaction Report" -ObservedAt "2026-02-02T09:20:00Z" `
        -IngestedAt "2026-02-02T09:21:00Z"
} "already registered"

$originalRun = Add-PoliticalDisclosureParserRun -Store $store -ParserRunId "synthetic-run-v1" `
    -FilingVersionId "synthetic-house-v1" -ParserVersion "synthetic-parser-1.0" `
    -ResultState success -ParsedAt "2026-02-02T09:22:00Z"
$originalRow = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-row-v1" `
    -ParserRunId $originalRun.parser_run_id -RowAnchorId "synthetic-row-anchor-01" `
    -ObservationType reported_transaction -ReportedDateText "01/15/26" `
    -TransactionDateStart "2026-01-15" -TransactionDateEnd "2026-01-15" `
    -ReportedAmountText '$1,001-$15,000' -ReportedAssetLabel "Synthetic Holding A" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 1 row 1"
Assert-True ($originalRow.reported_amount_text -ceq '$1,001-$15,000') "reported amount range remains text"
Assert-True (-not $originalRow.PSObject.Properties.Name.Contains("exact_amount")) "no exact amount is derived"

# A parser correction is appended as a separate run and observation; it does not rewrite the prior value.
$correctedRun = Add-PoliticalDisclosureParserRun -Store $store -ParserRunId "synthetic-run-v2" `
    -FilingVersionId "synthetic-house-v1" -ParserVersion "synthetic-parser-2.0" `
    -ResultState partial -ParsedAt "2026-02-03T09:22:00Z"
$correctedRow = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-row-v2" `
    -ParserRunId $correctedRun.parser_run_id -RowAnchorId "synthetic-row-anchor-01" `
    -ObservationType reported_transaction -ReportedDateText "01/15/26" `
    -TransactionDateStart "2026-01-15" -TransactionDateEnd "2026-01-15" `
    -ReportedAmountText '$15,001-$50,000' -ReportedAssetLabel "Synthetic Holding A" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 1 row 1"
Assert-True ($originalRow.reported_amount_text -ceq '$1,001-$15,000') "old parsed value remains available"
Assert-True ($correctedRow.reported_amount_text -ceq '$15,001-$50,000') "corrected parser value is retained separately"
Assert-True ($correctedRow.parser_version -ceq "synthetic-parser-2.0") "parser version is preserved per observation"
$parserCorrection = Add-PoliticalDisclosureRowCorrection -Store $store `
    -CorrectionId "synthetic-parser-row-correction" -PriorObservationId "synthetic-row-v1" `
    -CorrectingFilingVersionId "synthetic-house-v1" -ReplacementObservationId "synthetic-row-v2" `
    -CorrectionType supersedes -EvidenceType reviewer_verified `
    -EvidenceReference "synthetic row values manually compared across parser runs" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-03T09:23:00Z"
Assert-True ($parserCorrection.correction_type -ceq "supersedes") "parser correction relation preserves old and corrected observations"
Assert-ThrowsContaining {
    Add-PoliticalDisclosureRowCorrection -Store $store `
        -CorrectionId "synthetic-row-cycle" -PriorObservationId "synthetic-row-v2" `
        -CorrectingFilingVersionId "synthetic-house-v1" -ReplacementObservationId "synthetic-row-v1" `
        -CorrectionType supersedes -EvidenceType reviewer_verified `
        -EvidenceReference "synthetic cycle attempt" -ReviewedBy "synthetic-reviewer" `
        -ReviewedAt "2026-02-03T09:24:00Z"
} "lineage cycle"

# A form label that says amendment does not create an amendment edge by itself.
$amendment = Add-PoliticalDisclosureFilingVersion -Store $store `
    -VersionId "synthetic-house-v2" -SourceId F05 -SourceFilingId "synthetic-house-report-002" `
    -DocumentId "synthetic-doc-002" -SourceUrl "https://example.invalid/synthetic/house-002.pdf" `
    -Sha256 $syntheticHashB -FormLabel "Amendment" -FilingDate "2026-02-04" `
    -PublicationAt "2026-02-05T14:00:00Z" -PublicationPrecision exact `
    -ObservedAt "2026-02-05T14:01:00Z" -IngestedAt "2026-02-05T14:02:00Z"
Assert-True (@((Get-PoliticalDisclosureLineageSnapshot -Store $store).amendment_links).Count -eq 0) "the form label did not infer an amendment relationship"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureAmendmentLink -Store $store -LinkId "synthetic-label-only" `
        -OriginalVersionId "synthetic-house-v1" -CorrectingVersionId "synthetic-house-v2" `
        -EvidenceType form_label_only -EvidenceReference "synthetic form label" `
        -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-05T14:03:00Z"
} "form label alone"
Assert-True (@((Get-PoliticalDisclosureLineageSnapshot -Store $store).amendment_links).Count -eq 0) "rejected label-only link left no lineage edge"

$amendmentLink = Add-PoliticalDisclosureAmendmentLink -Store $store -LinkId "synthetic-amendment-link-01" `
    -OriginalVersionId "synthetic-house-v1" -CorrectingVersionId "synthetic-house-v2" `
    -EvidenceType official_amends_reference `
    -EvidenceReference "synthetic correction names synthetic-house-report-001" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-05T14:03:00Z"
Assert-True ($amendmentLink.review_state -ceq "confirmed") "explicitly reviewed amendment link is confirmed"
Assert-True (@((Get-PoliticalDisclosureLineageSnapshot -Store $store).amendment_links).Count -eq 1) "the reviewed amendment edge is retained in the private registry"

$amendmentRun = Add-PoliticalDisclosureParserRun -Store $store -ParserRunId "synthetic-run-amendment" `
    -FilingVersionId "synthetic-house-v2" -ParserVersion "synthetic-parser-2.0" `
    -ResultState success -ParsedAt "2026-02-05T14:04:00Z"
$amendedRow = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-row-amended" `
    -ParserRunId $amendmentRun.parser_run_id -RowAnchorId "synthetic-amended-row-anchor-01" `
    -ObservationType reported_transaction -ReportedDateText "01/15/26" `
    -TransactionDateStart "2026-01-15" -TransactionDateEnd "2026-01-15" `
    -ReportedAmountText '$15,001-$50,000' -ReportedAssetLabel "Synthetic Holding A" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 1 row 1"
$filingCorrection = Add-PoliticalDisclosureRowCorrection -Store $store `
    -CorrectionId "synthetic-filing-row-correction" -PriorObservationId "synthetic-row-v2" `
    -CorrectingFilingVersionId "synthetic-house-v2" -ReplacementObservationId "synthetic-row-amended" `
    -CorrectionType supersedes -EvidenceType explicit_source_cross_reference `
    -EvidenceReference "synthetic amended filing row explicitly tied to original report" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-05T14:05:00Z"
Assert-True ($filingCorrection.prior_observation_id -ceq "synthetic-row-v2") "row correction identifies the corrected observation"
Assert-True ($filingCorrection.replacement_observation_id -ceq "synthetic-row-amended") "row correction identifies its replacement"

$withdrawnRow = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-row-withdrawn" `
    -ParserRunId $amendmentRun.parser_run_id -RowAnchorId "synthetic-withdrawn-row-anchor" `
    -ObservationType reported_transaction -ReportedDateText "01/20/26" `
    -TransactionDateStart "2026-01-20" -TransactionDateEnd "2026-01-20" `
    -ReportedAmountText '$1,001-$15,000' -ReportedAssetLabel "Synthetic Holding B" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 1 row 2"
$withdrawalVersion = Add-PoliticalDisclosureFilingVersion -Store $store `
    -VersionId "synthetic-house-v3" -SourceId F05 -SourceFilingId "synthetic-house-report-003" `
    -DocumentId "synthetic-doc-004" -SourceUrl "https://example.invalid/synthetic/house-003.pdf" `
    -Sha256 $syntheticHashE -FormLabel "Correction" -FilingDate "2026-02-06" `
    -ObservedAt "2026-02-06T14:01:00Z" -IngestedAt "2026-02-06T14:02:00Z"
$withdrawalAmendmentLink = Add-PoliticalDisclosureAmendmentLink -Store $store `
    -LinkId "synthetic-amendment-link-02" -OriginalVersionId "synthetic-house-v2" `
    -CorrectingVersionId "synthetic-house-v3" -EvidenceType official_document_reference `
    -EvidenceReference "synthetic correction references synthetic-house-report-002" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T14:03:00Z"
$withdrawal = Add-PoliticalDisclosureRowCorrection -Store $store `
    -CorrectionId "synthetic-row-withdrawal" -PriorObservationId "synthetic-row-withdrawn" `
    -CorrectingFilingVersionId "synthetic-house-v3" -ReplacementObservationId $null `
    -CorrectionType withdrawal -EvidenceType explicit_source_cross_reference `
    -EvidenceReference "synthetic correction explicitly withdraws the row" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T14:04:00Z"
Assert-True ($null -eq $withdrawal.replacement_observation_id) "withdrawal is recorded without inventing a replacement row"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureAmendmentLink -Store $store -LinkId "synthetic-cycle-link" `
        -OriginalVersionId "synthetic-house-v2" -CorrectingVersionId "synthetic-house-v1" `
        -EvidenceType reviewer_verified -EvidenceReference "synthetic cycle attempt" `
        -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-05T14:05:00Z"
} "lineage cycle"
Assert-True (@((Get-PoliticalDisclosureLineageSnapshot -Store $store).amendment_links).Count -eq 2) "cycle rejection left the confirmed lineage unchanged"

# Similar-looking rows remain separate until an explicit review decision links them.
$separateVersion = Add-PoliticalDisclosureFilingVersion -Store $store `
    -VersionId "synthetic-senate-v1" -SourceId F06 -SourceFilingId "synthetic-senate-report-001" `
    -DocumentId "synthetic-doc-003" -SourceUrl "https://example.invalid/synthetic/senate-001.pdf" `
    -Sha256 $syntheticHashC -FormLabel "Periodic Transaction Report" -FilingDate "2026-02-01" `
    -ObservedAt "2026-02-06T09:20:00Z" -IngestedAt "2026-02-06T09:21:00Z"
$separateRun = Add-PoliticalDisclosureParserRun -Store $store -ParserRunId "synthetic-run-separate" `
    -FilingVersionId $separateVersion.version_id -ParserVersion "synthetic-parser-1.0" `
    -ResultState success -ParsedAt "2026-02-06T09:22:00Z"
$separateRow = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-row-separate" `
    -ParserRunId $separateRun.parser_run_id -RowAnchorId "synthetic-row-anchor-02" `
    -ObservationType reported_transaction -ReportedDateText "01/15/26" `
    -TransactionDateStart "2026-01-15" -TransactionDateEnd "2026-01-15" `
    -ReportedAmountText '$15,001-$50,000' -ReportedAssetLabel "Synthetic Holding A" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 1 row 1"

$snapshot = Add-PoliticalDisclosureObservation -Store $store -ObservationId "synthetic-snapshot-row" `
    -ParserRunId $separateRun.parser_run_id -RowAnchorId "synthetic-row-anchor-snapshot" `
    -ObservationType holding_snapshot -ReportedDateText "06/30/26" -HoldingAsOfDate "2026-06-30" `
    -ReportedAmountText "synthetic value category" -ReportedAssetLabel "Synthetic Holding A" `
    -ReportedOwnerRole "self" -SourceRowReference "synthetic page 2 row 1"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureRowCorrection -Store $store `
        -CorrectionId "synthetic-snapshot-to-transaction" -PriorObservationId "synthetic-snapshot-row" `
        -CorrectingFilingVersionId "synthetic-senate-v1" -ReplacementObservationId "synthetic-row-separate" `
        -CorrectionType supersedes -EvidenceType reviewer_verified `
        -EvidenceReference "synthetic prohibited snapshot conversion" -ReviewedBy "synthetic-reviewer" `
        -ReviewedAt "2026-02-06T09:23:00Z"
} "cannot be silently converted"
Assert-ThrowsContaining {
    Add-PoliticalDisclosureRowCorrection -Store $store `
        -CorrectionId "synthetic-transaction-to-snapshot" -PriorObservationId "synthetic-row-separate" `
        -CorrectingFilingVersionId "synthetic-senate-v1" -ReplacementObservationId "synthetic-snapshot-row" `
        -CorrectionType supersedes -EvidenceType reviewer_verified `
        -EvidenceReference "synthetic prohibited snapshot conversion" -ReviewedBy "synthetic-reviewer" `
        -ReviewedAt "2026-02-06T09:23:00Z"
} "cannot be silently converted"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureEconomicEventLink -Store $store -LinkId "synthetic-invalid-event-link" `
        -EconomicEventId "synthetic-event-invalid" -ObservationIds @("synthetic-row-v1", "synthetic-snapshot-row") `
        -EvidenceType reviewed_cross_filing_match -EvidenceReference "synthetic attempted snapshot join" `
        -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T09:23:00Z"
} "holding snapshots stay separate"
Assert-True (@((Get-PoliticalDisclosureLineageSnapshot -Store $store).event_links).Count -eq 0) "snapshot join rejection created no event link"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureEconomicEventLink -Store $store -LinkId "synthetic-unknown-event-link" `
        -EconomicEventId "synthetic-event-unknown" -ObservationIds @("synthetic-row-v1", "missing-observation") `
        -EvidenceType explicit_source_cross_reference -EvidenceReference "synthetic missing evidence row" `
        -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T09:23:00Z"
} "Unknown links stay separate"

$eventLink = Add-PoliticalDisclosureEconomicEventLink -Store $store -LinkId "synthetic-event-link-01" `
    -EconomicEventId "synthetic-event-01" `
    -ObservationIds @("synthetic-row-v1", "synthetic-row-v2", "synthetic-row-amended") `
    -EvidenceType reviewed_cross_filing_match `
    -EvidenceReference "synthetic reviewer compared the three reported row versions" `
    -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T09:24:00Z"
Assert-True ($eventLink.observation_ids.Count -eq 3) "explicit event group retains each filing/parser row observation"

$membership = @(Get-PoliticalDisclosureEconomicEventMembership -Store $store)
$linkedRows = @($membership | Where-Object { $_.economic_event_id -ceq "synthetic-event-01" })
$separateRows = @($membership | Where-Object { $_.observation_id -ceq "synthetic-row-separate" -and $_.review_state -ceq "unlinked_separate" })
$separateSnapshot = @($membership | Where-Object { $_.observation_id -ceq "synthetic-snapshot-row" -and $_.review_state -ceq "unlinked_separate" })
$supersededRow = @($membership | Where-Object { $_.observation_id -ceq "synthetic-row-v1" -and $_.correction_state -ceq "superseded" })
$currentAmendedRow = @($membership | Where-Object { $_.observation_id -ceq "synthetic-row-amended" -and $_.correction_state -ceq "unchanged" })
$withdrawnMembership = @($membership | Where-Object { $_.observation_id -ceq "synthetic-row-withdrawn" -and $_.correction_state -ceq "withdrawn" })
Assert-True ($linkedRows.Count -eq 3) "reviewed filing/parser observations count as one explicit event group"
Assert-True ($separateRows.Count -eq 1) "a similar but unlinked reported transaction remains separate"
Assert-True ($separateSnapshot.Count -eq 1) "holding snapshot remains a separate non-event observation"
Assert-True ($supersededRow.Count -eq 1) "event membership marks the prior observation as superseded"
Assert-True ($currentAmendedRow.Count -eq 1) "event membership retains the corrected observation as current within its correction chain"
Assert-True ($withdrawnMembership.Count -eq 1) "withdrawn observations remain traceable and are marked withdrawn"

$finalSnapshot = Get-PoliticalDisclosureLineageSnapshot -Store $store
Assert-True ($finalSnapshot.row_corrections.Count -eq 3) "supersedes and withdrawal decisions are retained as append-only records"

Assert-ThrowsContaining {
    Add-PoliticalDisclosureEconomicEventLink -Store $store -LinkId "synthetic-overlap-link" `
        -EconomicEventId "synthetic-event-02" -ObservationIds @("synthetic-row-v1", "synthetic-row-separate") `
        -EvidenceType reviewed_cross_filing_match -EvidenceReference "synthetic overlap attempt" `
        -ReviewedBy "synthetic-reviewer" -ReviewedAt "2026-02-06T09:25:00Z"
} "already assigned"

Remove-PoliticalDisclosureLineageStore -Store $store
Assert-ThrowsContaining { Get-PoliticalDisclosureLineageSnapshot -Store $store } "invalid or has been released"

Write-Output "Synthetic political-disclosure lineage checks passed. No network or private-store access was used."
