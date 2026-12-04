# Political disclosures: community pipelines and private acquisition

**Reviewed:** 2026-10-04. **Status:** bounded F05 acquisition and aggregate-only local text probing work; synthetic amendment-lineage and encrypted-recovery tests pass. A bounded R04 House identity comparison and 12 original-PDF byte-hash checks completed locally, but no real amendment replay, real-store recovery, community snapshot import, or extracted-row comparison has passed. F05–F07 remain `research` / `not_connected`. This is a source/access review, not legal advice or source activation.

## Decision

The owner asked to avoid manually downloading reports. For the House, manual downloads are unnecessary: the official annual index can be fetched and scanned automatically, then selected PTR PDFs can be fetched directly into the isolated Windows DPAPI store. This path captured one unreviewed report. A bounded local subprocess probe read its text layer in memory and returned only aggregate status; it did not print or persist report text. A generic amendment/correction cue is not proof that this report amends another filing, and no transaction fields or economic events were validated. This is a proof of retrieval and text availability, not a historical coverage claim.

Keep political reports and derived person-level rows out of the shared PostgreSQL database and remote ChatGPT MCP. The existing private/local authorization supports local research only. [5 U.S.C. §13107(c)](https://www.govinfo.gov/content/pkg/USCODE-2024-title5/html/USCODE-2024-title5-partIV-chap131-subchapI-sec13107.htm) prohibits specified uses, including commercial use except for qualifying news/media public dissemination, credit-rating use, and solicitation. A code license or a GitHub data dump does not widen those rights. Do not make this dataset available through a public or commercial MCP without separate, qualified review.

## What the official House source supports

The [House Clerk disclosure page](https://disclosures-clerk.house.gov/FinancialDisclosure) lists annual downloads from 2008 to 2026. The annual archive contains an XML index; each indexed Periodic Transaction Report (PTR) has a document ID that identifies its direct PDF. This is a much cleaner automation route than clicking and saving each filing.

On 2026-10-04, the local aggregate-only inventory script fetched all 19 official annual indexes from 2008 through 2026. It did not save index files or print names, district fields, or document IDs. All years returned an index. The 2026 index was 62,080 bytes with 1,729 indexed documents, 407 marked `P`. In this archive sweep, records marked `P` appear from 2015 onward; the 2008–2014 indexes do not enumerate `P` records (the 2014 index has only 11 total entries). This does not establish that no older transaction disclosures exist; it means this annual-index route does not demonstrate 15-year PTR coverage. The sum of `P` rows is only an index count and has not been audited for completeness or unique economic events.

An HTTP `HEAD` request to one 2026 indexed PDF returned `200 application/pdf`; the bounded capture then downloaded one official PDF directly into memory and encrypted it into `%LOCALAPPDATA%\CapitalObservatory\private-disclosures`. The local text probe decrypted it in-process for aggregate-only analysis and cleared owned buffers on a best-effort basis. It has not been OCRed, manually field-reviewed, linked to an amendment, or transmitted to the remote MCP. It remains `unreviewed_sample`.

### Local commands

Inventory only (no report PDFs saved):

```powershell
pwsh -NoProfile -File scripts/Get-HouseDisclosureInventory.ps1 -StartYear 2008 -EndYear 2026
```

Preview the first bounded batch (no report PDFs downloaded):

```powershell
pwsh -NoProfile -File scripts/Sync-HousePrivatePtrs.ps1 -Year 2026 -MaxDocuments 25
```

Capture a bounded batch after affirming private/local research at invocation:

```powershell
pwsh -NoProfile -File scripts/Sync-HousePrivatePtrs.ps1 -Year 2026 -MaxDocuments 25 -Download -AcceptPrivateLocalResearch
```

The downloader uses the official Clerk host only, refuses redirects, validates the annual ZIP/XML shape, prohibits XML external entities, limits response sizes, requires the `%PDF-` signature, uses a two-second interval between report requests by default, hashes bytes, and stores them encrypted. It stores only opaque report references in its protected manifest. Reruns skip known references and can resume with another bounded batch. Its stdout contains aggregate counts only. A preview does not collect document contents.

The encrypted store uses current-user Windows DPAPI and is deliberately outside the shared database, Docker, Windmill, SEC backups, Git, and MCP. An AES-GCM encrypted export/restore workflow now passes synthetic round-trip, wrong-passphrase, tamper, hash, and no-overwrite tests. It has not been run on the real F05 store or copied to another device, so no independent recovery copy is yet verified. Do not launch a large unattended backfill or schedule until a real isolated restore, local field review, rights review, and amendment replay are complete.

## Senate and OGE: automation boundaries

### Senate (F06)

The [Senate Ethics disclosure guide](https://www.ethics.senate.gov/public/index.cfm/financialdisclosure) and [eFD search portal](https://efdsearch.senate.gov/search/home/) provide an official online route for Member and candidate reports beginning in 2012. The site's access flow includes the statutory-use acknowledgement, which the owner authorized for private/local research.

Several community projects demonstrate automation through an official-site session, CSRF token, acknowledgement, and paginated search. In this environment, a normal direct PowerShell GET to eFD did not pass. The project has not tried to impersonate a browser, route around bot controls, or fall back to a community mirror. A same-origin client remains technically plausible, but must work through the site's normal controls and keep source originals local. Senate Stock Watcher JSON can be a comparison lead only: it is a transformed derivative, some scanned reports have empty extracted transactions, and the repository's data license/rights do not establish a right to republish the official reports.

### Executive branch (F07 / OGE)

OGE is not a single bulk archive for every official. Its [access guide](https://www.oge.gov/Web/OGE.nsf/publicresources_disclosure-quickstart?OpenForm=&Seq=1) says its direct collection includes specified categories such as the 67 most senior Executive Pay Level I/II positions; roughly 1,000 other OGE-reviewed filers and approximately 25,000 agency filers are generally requested from OGE or the employing agency through Form 201. The public [Form 201 workflow](https://extapps2.oge.gov/201/Presiden.nsf/201%20Request?OpenForm=) asks for requester identity, occupation, contact details, the purpose/beneficiary, and a legal certification; the agency reviews the request and returns responsive documents. That can be automated only after a human supplies and approves the actual application. We will not invent or submit those personal attestations autonomously.

OGE states that public reports date from 2015, while its general retention is six years for 278e and seven years for 278-T. It cannot supply a complete 15-year executive-branch history from its current direct collection.

## Community projects: what to reuse

| Project | Useful capability | Fit for this private/local project |
|---|---|---|
| [R04 `congressional-disclosures`](https://github.com/austin-starks/congressional-disclosures) | Current MIT-licensed code provides resumable House/Senate source clients, original URLs/hashes, filing/row/event separation, amendment versioning, audit tooling, and a local SQLite path. Its [maintained Hugging Face snapshot](https://huggingface.co/datasets/austin-starks/congressional-stock-trades) publishes Parquet/SQLite inputs with SHA-256 and row-count checks; the maintainer gives a 20-hour refresh target and a snapshot timestamp. | Best candidate for an optional **local historical bootstrap and independent comparator**, after a data-terms gate. Snapshot freshness is a target, not a guarantee, and it is derived data rather than our official evidence originals. `sync` rebuilds from official sources, but its documented default extraction/OCR uses OpenRouter/Mistral; those adapters must be replaced or disabled to retain our local-only boundary. Code MIT does not license the report data; the dataset carries a separate [5 U.S.C. §13107(c) use notice](https://huggingface.co/datasets/austin-starks/congressional-stock-trades/blob/main/LICENSE_DATA.md). |
| [Public Filings congressional dataset](https://publicfilings.org/congress/data/) | The live `20261004.1` index, generated `2026-10-04T12:52:07Z`, lists 75,295 disclosure items across 2012–2026: 72,240 transaction rows and 3,055 paper-filing items in 29 parts. The methodology reports 5,582/5,942 (93.9%) House e-file parses and 1,827/1,827 Senate e-file parses, while retaining paper filings without transaction rows. These totals mix chambers and transaction rows; they are not distinct House PTR documents. | Useful for a later local validation benchmark, but the current public part index does not provide a like-for-like annual count of distinct House documents. Do not compare its transaction-row total to House PTR index entries or call the difference coverage. Confirm the current per-source data terms and use restrictions before downloading rows. No row-level comparison has been run. |
| [R07 Quantgress](https://github.com/DMulajkar/Quantgress) | Self-hosted resumable Python/DuckDB collectors for Senate, House, and adjacent public sources, with parser self-tests and a read-only API. Its maintainer documents conservative request pacing. | Good comparison for collector health and tests. Its API has no authentication if bound to a network interface; keep it local. Do not adopt the combined data lake blindly: every additional dataset and its terms need an independent source contract, and political rows must remain outside the remote MCP. |
| [R09 House/Senate pipelines](https://github.com/seralifatih/congress-trading-pipeline) | Separate House ZIP/XML/PDF and Senate session clients; SQLite and Apify adapters; MIT code. | Useful implementation example. Apify charges per result and may host results outside this PC, so it is not our private acquisition path. The code license does not license disclosure records. |
| [Senate Stock Watcher data](https://github.com/timothycarambat/senate-stock-watcher-data) | Community-maintained JSON derived from official eFD reports, with source links and ongoing updates. | Comparator only, never ground truth or a direct original archive. It reports unparsed gaps for scanned reports; no separate data license was verified in this review. |
| [Politician Trade Tracker](https://github.com/SmashOveride/Politician-Trade-Tracker) | Local desktop app with automatic refresh, official House/Senate attempts, parser shape checks, and fallback community data. | Product/UX and resilience comparison only. It refreshes hourly by default and falls back to community mirrors on source failure; preserve the source used on every row and never report fallback output as official coverage. |
| [Capitol Alpha pipeline](https://github.com/Builder106/capitol-alpha/tree/main/pipeline) | Playwright-based official House/Senate collection, with a separate community API fallback. | A useful access-path comparison, especially for an eFD browser session. Its default fallback mixes primary and community data, and its House path emits filing links before a separate PDF/OCR step; disable fallback and retain source provenance if borrowing design ideas. |
| [CongressInvests API](https://github.com/dianahub/congressinvests-api) | Maintainer advertises six-hour incremental refresh, daily full rescrape, and a free-tier read API. | Could be a freshness cross-check, not the owner-controlled knowledge base: it is hosted by a third party, returns person-level derived rows, and its advertised refresh is not an SLA. Do not send the response to the remote MCP or treat it as an official original. |

Code is reusable only after pinning a revision, reviewing its license and dependencies, and adapting a specific component. Community coverage claims, pre-parsed transaction rows, or a code license do not prove correctness or grant rights to source documents. The strict aggregate-manifest comparator (`scripts/Test-CommunityDisclosureSnapshot.ps1`) and its synthetic acceptance script (`scripts/Test-CommunityDisclosureSnapshotContract.ps1`) remain metadata-only: exact schemas, no row-shaped fields, explicit private/local terms-state, and no `officialEvidence` or `coverageClaim`. Separate tools now perform bounded local R04 House document-ID comparison and sampled original-byte verification. These tools use allow-listed columns, fixed byte limits, source/snapshot hashes, official-host checks, aggregate-only output, current-user ACLs, and no Postgres/MCP route. They are not source ingestion and do not turn community values into facts.

### Live bounded checks (2026-10-04)

The R04 snapshot manifest (`generatedAt: 2026-10-03T21:49:43.687Z`, SHA-256 `4a537e002eb58526cf74d16ee5d9ea4268285e0b50fc3f81ab47655247c070a6`) was fetched, and the House `political_filings` shards were read transiently using only `chamber`, `docId`, and `filingDate`. Compared with House Clerk annual PTR (`P`) index IDs observed on 2026-10-04, the run found **7,507 same-year exact ID matches** and **7,671 exact matches across any observed index year**; the global sets contained 7,677 official-index IDs and 8,386 R04 House IDs. There were 164 cross-year-only matches, 6 official-index IDs absent from the community set, 715 R04 IDs absent from all observed annual indexes, and 7 rows with filing-date year/partition-year drift. These are identity and quality counts, not coverage or completeness. An annual index omits some direct-PDF paths, timing differs between the sources, and the 2014 route illustrates the mismatch.

A deterministic sample of two R04 House reports in each of 2014, 2015, 2018, 2021, 2024, and 2026 was checked against official House Clerk PDF bytes. **12/12 SHA-256 values matched**, with no mismatch or request/format failure. That proves the sampled source-byte identity only, not extracted-field accuracy, event identity, amendment semantics, or license to redistribute. Outputs are outside the repo under `%LOCALAPPDATA%\CapitalObservatory\community-comparisons`; shards, document IDs, and PDFs were not saved by the tools. Operating-system paging and separate endpoint backup/sync are outside this control.

The Public Filings checker read build `20261004.1` metadata only: 75,295 mixed items (72,240 transaction rows and 3,055 paper items) in 29 parts spanning 2012–2026. It did not download any feed part. Those totals do not match the House document grain, so no arithmetic comparison or row import was made. The publisher reports parser completion metrics in its methodology, but those remain publisher claims and are not independent evidence of accuracy. See the [live validation and comparison contract](09-community-snapshot-contract.md) for the captured limits and exact results.

## Gates and next implementation order

1. **House local quality:** the in-memory text-layer probe is implemented, but OCR and transaction-row extraction are not. Review actual transaction fields and a representative amendment chain against official originals; the existing 12-document check verifies source-byte identity only. Keep all unreviewed rows local and mark uncertainty.
2. **House history and cadence:** count index candidates by year and form; estimate PDF storage before bulk download; test batch interruption/resume; add a watermark/overlap policy for amendments. Only then schedule the current-year index sync under the same Windows user.
3. **Recovery:** synthetic encrypted export/restore tests pass. Export the actual DPAPI store to a new AES-GCM bundle, keep the unique passphrase separately, copy only the encrypted bundle to user-controlled removable media, restore to a fresh path, and verify document hashes before treating the store as durable.
4. **Senate:** inspect the official portal's normal session contract, test the acknowledged session and small bounded query without a browser-fingerprint bypass, then download originals only into the separate local store. If the server blocks ordinary requests, report it as blocked and stop.
5. **OGE:** automate only the directly downloadable public subset after its portal acknowledgement and use notice are tested. Form 201 requests remain human-authored and human-submitted.
6. **Analysis access:** a hosted ChatGPT MCP cannot inspect these local records under the current no-third-party boundary. Build a local-only analysis route or change that boundary explicitly; do not describe the existing Capital Observatory plugin as able to answer questions from the DPAPI report store.

F05/F06/F07 remain `research` / `not_connected`, all G1–G6 remain open, no recurring political-source schedule exists, and the one House file is not a reviewed event. The actual House amendment semantics, Senate normal-access path, OGE direct-subset download, real recovery copy, source-specific terms, extracted-row validation, and broad community ingestion remain open. The bounded House community identity/hash checks are complete but do not close source activation gates. See [the political-source capture boundary](06-political-source-capture.md) and [roadmap](../roadmap.md).
