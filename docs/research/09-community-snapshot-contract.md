# Community disclosure snapshot comparison contract

**Reviewed:** 2026-10-04. **Status:** metadata-contract checks pass synthetically; a separate, bounded local R04 House document-ID comparison and 12-document official-byte hash sample completed. No community records were retained or imported into the observatory, no source was activated, and no political report or person-level result was sent to the remote MCP.

This manifest contract permits only annual filing-document count comparisons backed by publisher metadata. It does not authorize acquisition, retention, extraction, OCR, or redistribution of disclosure records. The manifest tool makes no network calls; it hashes caller-provided local JSON metadata without parsing or logging its contents. Supply only aggregate metadata artifacts to that tool, never report payloads, Parquet/SQLite data, JSON feed parts, or transaction rows.

Separately, the owner explicitly authorized private/local research. Two standalone R04 checks use this narrow exception: `scripts/Compare-CommunityHouseFilings.ps1` temporarily downloads bounded R04 Parquet shards and reads only `chamber`, `docId`, and `filingDate` in process memory to compare House document IDs against annual House Clerk index entries; `scripts/Verify-CommunityHouseOriginalHashes.ps1` temporarily reads the R04 source URL and expected hash, then compares a deterministic sample of original House PDF bytes. The scripts do not write shard contents, document IDs, report bytes, names, assets, amounts, or transaction rows to their output files. Their aggregate reports are written under `%LOCALAPPDATA%\CapitalObservatory\community-comparisons` with a current-user directory ACL. This constrains the scripts, but does not prove that Windows paging, endpoint backup, or another host process cannot retain data. Invocation requires `-AcceptPrivateLocalResearch`; that switch records the operator's scope, not legal approval, source authenticity, or permission for third-party distribution. Never copy these results to Git, PostgreSQL, Windmill, the remote MCP, or a hosted model.

## Review of the candidate accelerators

| Candidate | What reviewed metadata supports | Local-only decision and limit |
|---|---|---|
| House Clerk annual archive | The official page lists annual indexes from 2008 through 2026. The project’s aggregate inventory read 19 indexes; PTR entries were enumerated from 2015 in that sweep. | Use an official annual aggregate only when its metadata artifact, report class, filing-year basis, covered dates, and hash are recorded. An index with no PTR entries is an observed index result, not proof that no older transaction reports exist. It is not a 15-year coverage claim. [House Clerk archive](https://disclosures-clerk.house.gov/FinancialDisclosure) |
| Senate eFD | The official portal describes online Member and candidate reports beginning in 2012. A normal direct request from this machine failed; no report was searched or downloaded. | Keep the official aggregate `not_observed` until the normal access route succeeds and an aggregate metadata artifact is available. Do not substitute a community mirror for official access. [Senate eFD](https://efdsearch.senate.gov/search/home/) |
| OGE direct public subset | OGE directly publishes defined categories. Other OGE-reviewed and agency reports generally use Form 201, which requests requester information and purpose. | The two congressional community sources below have no OGE report class in this contract. An OGE row therefore remains unmatched; do not treat it as a community comparison. Never present the direct subset as all executive-branch reports. [OGE access guide](https://www.oge.gov/Web/OGE.nsf/publicresources_disclosure-quickstart?OpenForm=&Seq=1), [Form 201](https://extapps2.oge.gov/201/Presiden.nsf/201%20Request?OpenForm=) |
| `austin-starks/congressional-disclosures` snapshot | The public README describes a historical snapshot with manifest, file hashes and row counts, plus a target refresh interval. The software repository is MIT-licensed; the data has a separate statutory-use notice. The README’s rebuild path documents OpenRouter/Mistral model/OCR defaults. | Its snapshot does not publish compatible annual metadata for the strict manifest comparator. A separate bounded local House identity/hash check completed (see results below); this does not validate extracted rows, establish coverage, or authorize historical import. Do not run `sync` or OCR. [README](https://github.com/austin-starks/congressional-disclosures/blob/main/README.md), [snapshot dataset card](https://huggingface.co/datasets/austin-starks/congressional-stock-trades), [data-use notice](https://huggingface.co/datasets/austin-starks/congressional-stock-trades/blob/main/LICENSE_DATA.md) |
| Public Filings corpus | The live `20261004.1` part index was generated at `2026-10-04T12:52:07Z`: 75,295 mixed disclosure items (72,240 transaction rows and 3,055 paper items), 29 parts, 2012–2026. Its methodology reports 5,582/5,942 House e-file parses (93.9%) and 1,827/1,827 Senate e-file parses (100%). | These are mixed-chamber transaction/paper item totals, not annual distinct House PTR documents. Do not compare them to House index entries or call the difference coverage. The metadata-only check saved these totals locally; no compatible filing-document count was entered in the strict manifest comparator. [Dataset metadata and part index](https://publicfilings.org/congress/data/), [methodology](https://publicfilings.org/methodology/) |

The current reviewed metadata does **not** demonstrate that either community source publishes the annual, distinct House/Senate PTR filing-document counts required by this manifest contract. A snapshot row count or a corpus headline total is not a substitute. The separate House R04 comparison below is an explicitly bounded local document-identity check, not a source-coverage denominator, event count, or public aggregate. Do not derive coverage by scanning person-level transactions or event values.

## Accepted manifest

[`scripts/Test-CommunityDisclosureSnapshot.ps1`](../../scripts/Test-CommunityDisclosureSnapshot.ps1) accepts one official manifest and one community manifest. Both use the exact allow-listed JSON shape below; unknown or repeated fields fail closed. They must declare `derivationMethod: "publisher_metadata_only"`; row scans, transaction tables, OCR, or any other derivation method are rejected. It requires PowerShell 7.5+, local paths outside the repository, no UNC/mapped-network/reparse-point paths, and inputs no larger than 1 MiB. The publisher metadata artifact must be a local `.json` file no larger than 1 MiB; the tool reads it only to check the supplied SHA-256 and never parses or prints it.

Allowed dataset IDs and artifact kinds are fixed:

| Role | Dataset ID | Publisher artifact kind | Allowed community report classes |
|---|---|---|---|
| Official | `house_clerk_annual_index` | `official_house_aggregate_metadata` | — |
| Official | `senate_efd_accession_aggregate` | `official_senate_aggregate_metadata` | — |
| Official | `oge_direct_public_subset` | `official_oge_subset_aggregate_metadata` | — |
| Community | `r04_snapshot` | `r04_snapshot_manifest_metadata` | `house_ptr`, `senate_ptr` |
| Community | `public_filings_corpus` | `public_filings_aggregate_index` | `house_ptr`, `senate_ptr` |

The `publisherArtifact.metadataReference` and `termsEvidence.reference` must use HTTPS and the allow-listed host for that dataset. `publisherArtifact.buildId` must identify the exact publisher build or official metadata snapshot. `metadataSha256` must match the supplied local metadata file. The hash check detects changes to those local bytes; it does not authenticate the publisher or prove that the entered counts came from those bytes. The input manifest and output contain the recorded provenance but omit local artifact paths.

Every aggregate carries `sourceScope`, `reportClass`, `yearBasis`, `periodStart`, and `periodEnd`. The only community report classes accepted are `house_ptr` and `senate_ptr`; OGE is not a supported community scope. Arithmetic is withheld unless report class and year basis match exactly, the year basis is `filing_year`, and both period boundaries match. A transaction-year count or mismatched partial period is reported as `semantic_mismatch` without counts or arithmetic.

The official count kinds are fixed by source and scope:

| Scope | Report class | Official count kind |
|---|---|---|
| `house` | `house_ptr` | `official_ptr_index_entries` |
| `senate` | `senate_ptr` | `official_senate_ptr_accessions` |
| `oge` | `oge_direct_public_subset` | `official_direct_public_documents` |

The community count kind is `community_distinct_filing_documents`. Include it only when the publisher exposes that count in metadata. Do not derive it by scanning transaction rows or event tables. A corpus-wide row total, transaction count, event-version count, amount, ticker, or per-person statistic is outside this contract.

Minimal synthetic example (the hashes, build ID, and values are fixtures, not source data):

```json
{
  "schemaVersion": "community-disclosure-aggregate/v1",
  "datasetId": "house_clerk_annual_index",
  "snapshotAt": "2026-10-04T12:00:00Z",
  "codeLicenseStatus": "not_applicable",
  "derivationMethod": "publisher_metadata_only",
  "publisherArtifact": {
    "artifactKind": "official_house_aggregate_metadata",
    "buildId": "synthetic-house-build-2026",
    "metadataReference": "https://disclosures-clerk.house.gov/FinancialDisclosure",
    "metadataPath": "/path/to/AppData\\\\Local\\\\CapitalObservatory\\\\aggregate-manifests\\\\house-metadata.json",
    "metadataSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  },
  "termsEvidence": {
    "status": "reviewed_private_local",
    "reference": "https://uscode.house.gov/view.xhtml?req=title:5%20section:13107",
    "versionId": "synthetic-terms-2026-10-04",
    "evidenceSha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "reviewRecordId": "synthetic-review-2026-10-04",
    "reviewedAt": "2026-10-04T12:00:00Z"
  },
  "aggregates": [
    {
      "year": 2026,
      "sourceScope": "house",
      "reportClass": "house_ptr",
      "yearBasis": "filing_year",
      "periodStart": "2026-01-01",
      "periodEnd": "2026-10-04",
      "countKind": "official_ptr_index_entries",
      "count": 3,
      "observationStatus": "observed",
      "gapKind": "unknown",
      "gapCount": null
    }
  ]
}
```

`count` is a non-negative integer only for `observed`; otherwise it must be null. Thus a successful zero remains distinct from a failed, blocked, or unattempted query. `gapKind` is one of `none`, `unparsed_or_paper_filings`, `declared_source_gap`, or `unknown`; `gapCount` is an optional aggregate integer.

`termsEvidence` is separate from `codeLicenseStatus`. A reviewed status requires a source-terms reference, version ID, SHA-256 evidence reference, review record ID, and timestamp. Pending and blocked statuses require the source-terms reference but cannot claim a completed review. The comparator checks the fields and HTTPS host, but does not fetch or authenticate legal terms or the local review record. `reviewed_private_local` is an explicit operator assertion with provenance fields, not a legal conclusion or grant of rights. MIT code licensing does not license source data.

## Output meaning and privacy limit

The output uses `privacyClass: "local-path/no-network"`, `privacyGuarantee: false`, and `cloudSyncChecked: false`. It records that the tool made no network calls. A local path may still be synced or backed up by another process; the tool does not certify privacy. It also sets `officialEvidence` and `coverageClaim` to `false`.

For compatible observed pairs, output may include counts, `communityMinusOfficial`, `communityToOfficialCountRatio`, and aggregate gap metadata. These are count arithmetic only, never a coverage percentage, completeness estimate, unique-filing match rate, official fact, or event count. `publisherMetadataHashesVerified` means only that the local metadata artifact bytes matched the supplied digest; `publisherAuthenticityVerified` is always false.

## Bounded live local validation completed on 2026-10-04

### R04 House document-identity comparison

The local comparator pinned and hash-checked the R04 snapshot manifest (`generatedAt: 2026-10-03T21:49:43.687Z`, manifest SHA-256 `4a537e002eb58526cf74d16ee5d9ea4268285e0b50fc3f81ab47655247c070a6`). It compared House Clerk annual XML indexes observed on 2026-10-04 with R04 `political_filings` document IDs, using only the three allow-listed Parquet columns. Results were written only to the protected local application-data directory.

| Check | Result | Interpretation limit |
|---|---:|---|
| Distinct House PTR IDs in observed annual indexes | 7,677 | IDs exposed by these XML indexes, not a complete filing catalog |
| Distinct R04 House filing IDs by R04 `filingDate` year | 8,386 | Community documents; not validated report rows or economic events |
| Exact IDs matching within the same year | 7,507 | Identity matches only |
| Same-year index-only / R04-only IDs, summed per comparable year | 170 / 879 | Includes filing-year mismatches; not the all-years unmatched count |
| Exact IDs matching across any observed index year | 7,671 | Includes 164 cross-year-only matches; filing-year assignment differs for those IDs |
| Official index IDs absent from the R04 House set | 6 | Not proof of a community omission without reviewing index semantics and timing |
| R04 House IDs absent from every observed XML index | 715 | Not proof of unsupported reports; direct official PDF routes can sit outside the annual XML index |
| R04 records with missing ID/date or invalid ID shape | 0 | Basic structural checks only |
| R04 rows whose `filingDate` year differs from their published partition | 7 | Partition/date drift; retained as a quality flag |

These counts do not establish coverage, completeness, unique filing totals, extraction accuracy, event identity, or official validation. The 2014 partition illustrates why: the annual House XML index exposed no PTR IDs, while R04 rows may reference direct official `ptr-pdfs` URLs. The official-byte test below confirms some such URLs, but not the entire partition. The R04 point-in-time snapshot date and the House index observation time also differ; temporal alignment is not proven.

### R04 source-byte sample against official House PDFs

A deterministic sample selected two R04 House records per year for 2014, 2015, 2018, 2021, 2024, and 2026. The verifier checked each source URL against the official House Clerk HTTPS host/path, downloaded each bounded PDF into process memory, and compared its SHA-256 with the R04 `rawSha256` value. **12/12** sampled byte hashes matched, with **0** mismatches and **0** request/format failures. No PDF bytes, IDs, names, or row values were persisted. This confirms byte-level identity only for the 12 selected reports; it does not validate R04 parsing, amendment semantics, completeness, or legal rights to redistribute records.

### Public Filings metadata freshness

The metadata-only checker read the publisher's part index (not the feed parts) for build `20261004.1`, generated `2026-10-04T12:52:07Z`. The index reports **75,295 mixed items** across **29** parts and **2012–2026**, comprising **72,240 transaction rows** and **3,055 paper items**. Because those totals mix chambers, row/document grains, and paper placeholders, this index is not comparable to House PTR document IDs. No part was downloaded and no row was compared to an official filing. Dataset-specific terms must be reviewed before any future row-level use.

Example invocation with synthetic or reviewed metadata files kept outside Git:

```powershell
pwsh -NoProfile -File scripts/Test-CommunityDisclosureSnapshot.ps1 `
  -OfficialManifest "$env:LOCALAPPDATA\CapitalObservatory\aggregate-manifests\house-official.json" `
  -CommunityManifest "$env:LOCALAPPDATA\CapitalObservatory\aggregate-manifests\house-community.json" `
  -OutputPath "$env:LOCALAPPDATA\CapitalObservatory\aggregate-manifests\house-comparison.json"
```

The manifest comparator does not access the DPAPI sample store, download community sources, inspect disclosure rows, or establish that a publisher exposes compatible annual aggregates. Keep all manifests, metadata artifacts, and outputs outside the repository and use only aggregate metadata artifacts with that tool.

## Current decision

F05/F06/F07 remain `research` / `not_connected`, and source-quality and rights gates remain open. No community dataset is ingested into PostgreSQL or represented as operational source evidence. The R04 House scripts are bounded private/local validation tools; they do not create a comparable coverage denominator. Public Filings remains metadata-only because its index does not offer a compatible distinct-filing count. Keep the R04 snapshot and reports outside the repository, review source-specific use terms before expanding use, and preserve the unresolved year/date drift and missing-index semantics. Senate and OGE have no live community comparison here. No community data or political report is exposed through the remote MCP.
