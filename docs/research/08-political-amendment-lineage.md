# Political disclosure filing and amendment lineage model

**Status:** synthetic, in-memory reference model only. The module and test use synthetic fixture values; they do not read, download, decrypt, parse, or emit actual political filings. They do not change F05/F06/F07 source state or close any G1–G6 gate.

## Scope and source basis

The House's official PTR form distinguishes an initial report from an amended report and asks for the date of the report being amended. The Senate Ethics Committee says a filer may submit an amendment to correct or clarify an earlier report, either after a committee request or voluntarily. These are useful source-level relationship signals, but a form label by itself does not establish which prior filing or row is corrected. The model therefore stores source filing versions independently and creates an amendment edge only when a reviewer records explicit evidence for its endpoints. [House PTR form](https://ethics.house.gov/wp-content/uploads/2025/04/Final-PTR-Form-CY-2024-1.pdf) · [Senate financial disclosure guidance](https://www.ethics.senate.gov/public/index.cfm/financialdisclosure)

House, Senate, and OGE filings use separate source IDs and remain separate private/local research boundaries. OGE identifies Form 278-T as its periodic transaction report, while the Senate source describes its own PTR and correction process. Shared report concepts do not make the filing identifiers, amendments, or access routes interchangeable. [OGE Form 278-T guidance](https://www.oge.gov/web/278eGuide.nsf/Form_278-T) · [OGE public access guide](https://www.oge.gov/Web/OGE.nsf/publicresources_disclosure-quickstart?OpenForm=&Seq=1)

## Data model

| Record | Purpose | Important fields |
|---|---|---|
| Filing version | One captured source document/version, retained independently | Source ID and filing ID, document ID, original URL, SHA-256, source form label, filing date, publication timestamp text and precision/evidence, observation timestamp, ingestion timestamp |
| Parser run | One parse attempt against one immutable filing version | Parser run ID, filing version ID, parser version, result state, parse time |
| Row observation | Values reported or extracted for one row under one parser run | Observation ID, row anchor, type, reported date/amount text, optional normalized date bounds, optional holding as-of date, asset label, owner role, source row locator |
| Amendment link | A reviewed relationship from the prior filing version to a correcting version | Both version IDs, evidence kind/reference, reviewer, review time, confirmed state |
| Row correction | A reviewed relationship from an earlier row observation to a superseding observation, or a withdrawal with no replacement row | Prior observation ID, correcting filing version ID, optional replacement observation ID, correction type, evidence kind/reference, reviewer, review time |
| Economic-event link | A separately reviewed decision that multiple reported transaction row observations describe one economic event | Event ID, observation IDs, evidence kind/reference, reviewer, review time, confirmed state |

The date fields remain separate. Filing date is a date; publication text and precision are retained alongside a normalized UTC instant when known; observed, ingested, and parsed timestamps are independent. Transaction date bounds belong to the row observation and can preserve a disclosed interval. Reported amount text remains text, so an amount category such as `$1,001-$15,000` is not converted into a point estimate.

## Rules encoded by the module

1. **Append-only records.** Filing versions, parser runs, row observations, and confirmed lineage decisions receive unique IDs. A second parser version appends a new run and new observations; it does not overwrite the prior extracted values. Row corrections append either a `supersedes` relation with a replacement observation or a `withdrawal` relation without one; both retain the previous observations. A repeated known source filing ID plus identical hash is rejected as a duplicate registration. Missing source IDs remain unknown.
2. **Private in-memory backing state.** The store handle contains only an opaque ID. Backing collections stay in the module's private registry. Add functions and snapshot reads return detached record copies, including copied observation ID arrays, so ordinary caller edits to returned objects cannot mutate stored evidence. `Remove-PoliticalDisclosureLineageStore` releases a store. This is process-local integrity, not durable or adversary-resistant storage.
3. **No amendment inference from labels.** `form_label` is retained verbatim. An amendment edge requires both existing filing versions, the same source, an allowed evidence type, a nonempty evidence reference, reviewer identity, and review time. `form_label_only` is rejected. A confirmed edge cannot create a cycle. The module validates the shape and review fields, not whether a human-provided evidence reference is substantively adequate.
4. **Row correction is separate from event identity.** A cross-filing row correction requires an already confirmed amendment edge between its filing versions. Same-filing parser corrections require an explicit reviewer decision. `supersedes` must name a replacement observation in the correcting filing; `withdrawal` must not invent a replacement. Correction relations are append-only, same-source, and cycle-checked. Membership output labels observations as `superseded`, `withdrawn`, or `correction_conflict`; it does not silently delete old rows or pick a winner when competing corrections exist.
5. **Event deduplication is a separate decision.** An amendment or row-correction edge does not merge events. A confirmed event link requires two or more existing `reported_transaction` observations plus explicit evidence and review metadata. The module does not compare asset names, dates, or amount ranges to generate candidates. An observation can belong to at most one confirmed event link; all unlinked observations are reported as separate. Membership output preserves correction state alongside any event ID, so consumers must not count superseded or withdrawn row values as current without resolving the correction chain.
6. **Snapshots are not transactions.** `holding_snapshot` observations require a holding as-of date and cannot carry transaction-date bounds. They cannot join an economic-event link. The module never translates a position snapshot or a change between snapshots into a transaction.
7. **Unknown evidence stays unlinked.** Missing or unresolved source identifiers can remain in filing versions, but they do not gain an inferred amendment or event relationship.
8. **No network or persistence path.** The PowerShell module only modifies private in-memory registry state through its API. It does not import the private store module, access the filesystem, call official sites, OCR documents, use a model, or write to PostgreSQL, Windmill, Git, or MCP.

## Private PDF text-probe boundary

The adjacent `PrivatePdfProbe.py` helper uses pypdf to inspect an existing local PDF's text layer; it does not OCR. It reports pages with and without extractable text. A document with no extracted text is marked `ocr_or_manual_review_required`; a document with both text-bearing and textless pages is marked `mixed_text_manual_review`. Only a document with extractable text on every page gets `text_layer_available`. A textless page may be blank or scanned, and extractable text can still be incomplete, so these states are triage metadata rather than field-quality evidence.

`amendment_cue_pages` is a page-level keyword match in extracted text. It is only a search cue: boilerplate may cause a match, image-only pages may hide one, and the probe does not identify an amended filing, target version, corrected row, or event. It cannot create an amendment or row-correction link.

The PowerShell wrapper clears the decrypted byte array after each document and the Python child best-effort zeroes its mutable input buffers. BytesIO, pypdf, the base64 transfer string, and the Python runtime may retain copies; subprocess exit after one document is the primary memory cleanup boundary, not a guarantee of secure erasure. Input, page, text, and time limits are present, but peak-memory isolation has not been validated.

## Synthetic verification

Run the fixture-only checks from the repository root:

```powershell
pwsh -NoProfile -File scripts/Test-PoliticalDisclosureVersioning.ps1
```

The script uses only `example.invalid` URLs, synthetic identifiers, synthetic hashes, and synthetic row values. It checks independent date retention, immutable parser revisions, detached snapshot behavior, amount-range text preservation, label-only amendment rejection, explicit filing and row correction links, supersession and withdrawal, correction-cycle rejection, explicit event grouping across parser/amendment versions, preservation of a similar but unlinked transaction as separate, and exclusion of a holding snapshot from event groups. It does not call the existing store or any network service. The PDF probe has separate synthetic text-only, textless, mixed-page, invalid-input, and encrypted-fixture tests; none use a real report.

One real F05 House PDF was processed by the separate in-memory text-layer probe. That probe returned aggregate page/text-character counts and a generic amendment/correction-cue count only; it did not expose or persist report text, extract transaction fields, identify a prior filing, compare versions, or create a lineage edge. No real filing-field sample or amendment link was tested. Real-document field review, OCR/parse comparison, and source-specific amendment replay remain mandatory local review gates before this model can support production evidence or source activation.

Passing these fixtures verifies the in-memory rule behavior only. It does not validate OCR, source fields, amendment coverage, official availability timestamps, economic-event identity, access rights, storage/recovery, or production source coverage. F05, F06, and F07 remain `research` / `not_connected`; all source gates remain open. This work does not make a political-source adapter operational.

## Unresolved evidence gates

- Confirm allowed local collection, retention, backup, and analysis per source before connecting these records to a persistent workflow.
- Validate the model against separately authorized local human-review workflows for electronic and scanned official documents; current real-PDF probing establishes text availability only, not field accuracy or amendment semantics.
- Establish how each source exposes report IDs, amendments, redactions, corrections, and publication timing. Retain unknown links and timestamp precision rather than guessing.
- Measure field-level extraction and row reconciliation against official originals before creating event links.
- Decide how reviewer decisions and evidence references are stored durably and audited without exposing report contents to Git, hosted models, MCP, Windmill, or the shared SEC database.

Project boundaries and source status are described in [the political-source capture boundary](06-political-source-capture.md), [the community-ingestion review](07-political-community-ingestion.md), [the project context](../project-context.md), and [the proposed architecture](04-proposed-architecture.md). The source activation gates remain in [the roadmap](../roadmap.md).
