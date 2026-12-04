# Research 04 — Proposed evidence-led architecture

**Reviewed:** 2026-10-04. **Status:** proposed architecture with a bounded read-only MCP access path now implemented and tested in ChatGPT in Spanish, English, and French; continuous source collection, temporal multi-agent workflow and portfolio analysis remain design, not implementation. This document combines the 32 source families in [Research 02](02-global-capital-sources.md) with the 21 candidate repositories and vendors in [Research 03](03-existing-projects.md). It is a plan for an internal research observatory, not investment advice or an automated trading system.

## Decision in plain language

Reuse source-specific collectors and parsers where they survive inspection, while owning a common record of original documents, corrections, entity identities, publication times and review decisions. In the first visible pilot, cover a small SEC and European watchlist well; show unsupported regions and failed feeds explicitly. The system answers **what a source reported, when the market could have known, and what remains uncertain**. A model may draft a summary from verified records; it may not invent an official fact or act on a brokerage account.

```mermaid
flowchart TB
    A["Regulators and issuers"] --> C["Source-specific collectors"]
    B["Licensed providers"] --> C
    C --> D["Original documents and versions"]
    D --> E["Extracted observations and dates"]
    E --> F["Entity and event reconciliation"]
    F --> G["Evidence-backed claims"]
    G --> H["Dashboard and alerts"]
```

Every sentence in the dashboard links back to a claim, extracted row, document version and source URL. The original filing stays distinct from a provider's copy. News, social discussions and models enter as discovery or attribution, never as official transactions by themselves.

## Scope and policy of evidence

The proposed first users are an individual researcher or a small private team. In scope: filings, reported holdings, identifiable deals, aggregate flows, demand indicators, corrections, source health and cited reports. Out of the first release: copied trades, order execution, hidden accounts, claims of wrongdoing, uncalibrated forecasts and resale of third-party datasets. “Global” means explicitly selected markets rather than complete worldwide coverage.

| Evidence class | Allowed claim | Important boundary |
|---|---|---|
| Official filing | “The filer disclosed X on filing Y” | The document can be wrong, amended or incomplete |
| Fund/issuer publication | “The fund reported this holding/deal for cut Z” | An announcement may not be a closed or personally owned transaction |
| Aggregate series | “Defined category changed between releases” | Does not identify an individual buyer |
| Provider attribution | “Provider associates address/entity A with B” | Not independently verified beneficial ownership |
| Hypothesis | “This pattern could warrant investigation” | Not a proven cause, price prediction or illegal-information allegation |
| Missing/conflicting | “Source not checked / versions disagree” | Never display a failed query as zero activity |

Evidence strength and extraction confidence are distinct. A flawless OCR of a blog is still a blog claim; a poor OCR of an official filing requires human review.

## Source onboarding and collection

For every F-series source, register the owner, official endpoint, jurisdiction, precise form, release calendar, allowed access method, rate, storage/display/redistribution rights, cost, credentials, amendment signal and health check. Operational states are `research`, `enabled`, `paused` and `blocked_by_terms`. A new source remains `research` until rights and sample accuracy are proven.

A connector reads only what its registered method allows, checkpoints a watermark, and stores a native document ID, URL, retrieval timestamp, raw XML/PDF/HTML/JSON or lawful reference, SHA-256 digest, and parser version. Failed jobs record an error; only a successful empty result means “no new document.” Recheck a limited history window because records can be corrected after publication. SEC access should follow its declared User-Agent, current fair-access limit and index correction behavior; the [SEC guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) explicitly says daily indexes may not reflect later removals while broader indexes are rebuilt.

The extractor emits literal fields plus parsed values, field location/page, confidence, error flags, and software version. Scanned PDF OCR and model extraction are reviewable proposals. Retain text as filed, including uncertainty and amount ranges. An updated parser creates a new extraction version; it must not silently mutate the old historical claim.

## Entity identity and double-counting

Join on official IDs before names: SEC CIK and accession, LEI for legal entities, UK company number, ISIN and venue for instruments, and local official IDs elsewhere. A ticker can change or refer to a different security. The SEC notes that the accession's initial CIK can identify a filing agent rather than the economic owner; do not infer owner solely from that prefix. A documented relation `person → role → vehicle → issuer` records source, relation type and validity period. GLEIF consolidation relationships and UK persons with significant control have particular meanings, not a worldwide natural-person ownership graph.

A PDF, its parsed transaction row, a consolidated event and three aggregators can describe **one** economic action. Keep all observations as evidence while presenting one event version for counting. Amendment handling is reversible and records which filing superseded or clarified what. Distinguish an award from an obligation and payment, and a financing announcement from a closed deal. Unknown relationships remain unknown; competing provider interpretations stay visible.

## Temporal contract

Store distinct values with timezone, precision and provenance:

- `economic_at`: trade or actual economic-event date.
- `period_end_at`: reporting cut for holdings or aggregate data.
- `filed_at`: submission date/time if provided.
- `public_at`: demonstrable public dissemination date/time.
- `first_observed_at`: when our monitor first saw it.
- `ingested_at`: when our parser wrote it.
- `superseded_at`: when the replacement/correction became known.

Never infer an 08:00 release from a date-only weekly file. If a reliable `public_at` is unavailable, use the system's first observation conservatively for research; exclude a row from intraday tests when access time cannot be proved. An as-of query for instant T selects only document/event versions demonstrably available at T, not a later backfill that describes an earlier trade. Preserve the exact claim and source status shown in reports generated at T. [R03's available-at model](https://github.com/austin-starks/sec-ownership-disclosures) and [R04's version model](https://github.com/austin-starks/congressional-disclosures) are starting points to verify, not a substitute for our own temporal tests.

## Logical data model

| Entity | Required data | Why it exists |
|---|---|---|
| `source_registry` | F ID, region, owner, access/rights states, expected cadence | Determines what may run and what is covered |
| `ingestion_run` | Source, start/end, watermark, counts, errors, software version | Distinguishes outage from no activity |
| `document` / `document_version` | Official ID, URL, hash, raw bytes or reference, dates, supersession | Reproduces the original and amendments |
| `observation` | Raw and parsed field values, location, parser, extraction confidence | Avoids losing what the source literally says |
| `event` / `event_version` | Economic event identity, subject, instrument, amounts, version reason | Counts once while preserving correction history |
| `entity` / `entity_link` | CIK/LEI/ISIN/other IDs, role, relation, validity, evidence | Prevents person/vehicle/issuer confusion |
| `evidence_link` | Claim, observations, source role, review status | Explains each displayed statement |
| `source_status` | Last success/publication, lag, incidents, unsupported intents | Makes coverage gaps visible |
| `claim` | Text, evidence IDs, as-of cut, limitations, reviewer | Powers a trustworthy interface and export |

Use a relational store such as Postgres plus versioned object/file storage as a proposed multi-user deployment. For a single-user pilot, SQLite and files can reduce operations. Read-only Parquet/DuckDB exports support reproducible research. TypeScript adapters from R01/R03/R05 can be isolated behind versioned JSON contracts; R06 Python can handle selected SEC forms if validated. This is a **replaceable modular design**, not a requirement to run every upstream project or language at once.

## Component choices and integration contracts

| Candidate | Proposed role | Gate before adoption |
|---|---|---|
| R03 | Primary candidate for SEC Forms 3/4/5 and 13F | Field-by-field SEC sample, original archive keys, individual availability and amendments |
| R01/R02 | US contracts, COT, FINRA and other permitted datasets; SEC shadow comparator | Source manifest, provenance, freshness, deduplication, original data terms |
| R06 | 13D/G, Form D and exceptional SEC parser | Per-form corpus incl. amendments and complex tables |
| R04 | Political filing/row/event model and optional gated collector | Source-use decision, OCR accuracy, lineage, cost, no premature publication |
| R05 | Corporate identity and international adapters per jurisdiction and intent | Official document comparison for every selected country/form; GB TR-1 and HK DI remain explicit gaps |
| R07–R09 | Comparator and UI/capture examples | Not three simultaneous political production pipelines |
| R10–R14/R19 | Alternative platform, hosted APIs, MCP or raw download utilities | Feature, rights, hosting, licensing and dependency evaluation |
| R15–R21 | Own accounts, agents, general research, temporal graph, finance models | Introduce only against a defined measurable need, not into the evidence core by default |

Pin upstream versions; scan dependencies and secrets; retain notices; test difficult and easy official documents; measure missed rows, parser errors and historical replays. A README's country/tool count does not meet a gate. An upstream MIT/Apache code license does not override a regulator's or commercial provider's data conditions. Equibles AGPL-3.0 and network use require review if its code enters a deployed product.

## Source implementation waves

| Wave | Sources | Why this order |
|---|---|---|
| A, first visible pilot | F01 13F, F02 insider forms, F03 13D/G, F09 AFM, F10 CNMV, F11 AMF, F28 GLEIF/Companies House | Named holdings, transactions and defensible identity across the US and selected Europe |
| A, after one complete worked example per source | F21 sovereign funds, F23 CFTC, F24 ICI | Adds distinct strategic and aggregate perspectives without inflating person-level claims |
| B, selective expansion | F04, F08, F12–F16, F18–F19, F22, F25–F26, F29, F31 | Depends on form-level access, rights and an actor watchlist; commercial vendors only if their marginal value is measured |
| C, gated or incomplete | F05–F07, F17, F20, F27, F30, F32 | Political-disclosure use conditions and access, SGX access, China per-exchange gaps, crypto attribution, aggregation licenses and community reliability |

No source becomes “connected” merely because R05 mentions its country. For example, GB Companies House data does not supply TR-1 by default; HKEXnews documents and CCASS custodian positions do not replace HKEX DI. AFM updates, CNMV registers, CFTC's calendar, ICI's vintages and sovereign publication cuts each deserve their own schedule.

### U.S. federal public-office disclosures (profiles connected; reports not collected)

F05 House, F06 Senate, and F07 Office of Government Ethics (OGE) are now registered separately and visible through the read-only `get_source_profile` MCP tool. This is a source catalog integration only: no report contents have been downloaded, parsed, or exposed through the MCP, and no political-source collector or schedule exists. The owner selected private/local research for the POC and no third-party exposure of reports or derived person-level results. Keep the MCP profile limited to source metadata until that boundary and each source's access/use conditions are verified. These are distinct filing systems, not more SEC forms:

1. **House (F05):** the Clerk's official archive currently lists annual report downloads from 2008 through 2026 and a member/candidate search. House Ethics says qualifying PTRs are due by the earlier of 30 days after the filer learns of the transaction or 45 days after the transaction. The archive's use notice prohibits commercial use except news/communications media for public dissemination, plus other specified uses. History completeness, allowed automated/bulk retrieval, amendments, redactions, and report-level dates still need sample validation. [Clerk archive](https://disclosures-clerk.house.gov/FinancialDisclosure) · [House PTR timing](https://ethics.house.gov/periodic-transaction-report-calculator/).
2. **Senate (F06):** treat eFD as a separate source and permission boundary. The official Senate site says Member and candidate reports have been online since 2012; reports are generally retained for public inspection six years after receipt, with a different period for certain non-elected candidates. PTRs are due within 30 days after notice and no later than 45 days after the transaction. The site prohibits specified uses, including commercial use except by news/communications media for public dissemination. Do not infer that a GitHub aggregator or copied dataset grants broader rights. [Senate filing rules and terms](https://www.ethics.senate.gov/public/index.cfm/financialdisclosure) · [eFD search](https://efdsearch.senate.gov/search/home/).
3. **Executive branch (F07):** OGE's collection serves specified filer groups; some senior reports are directly downloadable, other OGE-held reports require Form 201, and many public filers' reports must be requested from their employing agency. OGE says most reports are destroyed after 6–7 years, so this route cannot provide a complete 15-year history. Form 201 is a named request process, not a bulk feed. [OGE access guide](https://www.oge.gov/Web/OGE.nsf/publicresources_disclosure-quickstart?OpenForm=&Seq=1) · [Form 201 instructions](https://extapps2.oge.gov/201/Presiden.nsf/201%2BRequest?OpenForm=).

These are covered-person regimes, not a list of every politician or senior official. Reporting deadlines, official posting/request delay, amount ranges, household roles, omissions, retention and amendments mean the reports are delayed and partial evidence, never a real-time transaction stream. Preserve original ranges and all separate dates. The user's private/local scope selection does not by itself settle how report content may be processed by a remote ChatGPT service; therefore political report contents remain unavailable through the ChatGPT MCP until that processing boundary is explicitly cleared. R04 may help with filing/row/event lineage and R01/R02 with completeness comparison, but neither is primary proof or a second count. A source profile or one sample does not enable a source.

## Five end-to-end examples

1. **Form 4 insider transaction.** Read the SEC filing, retain CIK, accession, insider, company, instrument, transaction code, quantity, derivative table and notes. A `P` code may support an open-market purchase after context review; an `A` acquisition is not automatically a buy. Record public/observed times, link any R01 shadow row without incrementing count, and version any amendment. The card says what the filer declared, not whether it was legal or profitable.
2. **13F manager snapshot.** Record holdings at the quarter-end and later public filing. Compare share quantity across comparable cuts with corporate actions and identifiers. “Reported 120,000 at June 30 versus 100,000 at March 31” can be justified by documents; “bought 20,000 on filing day” cannot. No full personal wealth or short-position inference. [SEC FAQ](https://www.sec.gov/rules-regulations/staff-guidance/division-investment-management-frequently-asked-questions/frequently-asked-questions-about-form-13f).
3. **European major-holding notification.** AFM or CNMV provides issuer, voting rights, instrument and threshold. Preserve denominator, event/report/public dates and amendments. GLEIF may link a legal entity to a declared parent. For UK TR-1, build/authorize a separate source path; R05 GB's default PSC result operates at a different threshold and cannot stand in for TR-1.
4. **Sector thesis on AI infrastructure.** Compare a reported holding, a sovereign-fund publication, company capex announcement and USAspending/TED award. Distinguish independent origins and announced from realized spend, award from payment, and holding from a proven acquisition. The output may say “public evidence of financing and demand across this segment,” not predict a share-price increase.
5. **Congressional PTR.** Keep filing PDF, printed row, consolidated event, household role, transaction-date range, publication lag and amendment. The operational feed remains disabled pending source-specific use review. If enabled, an alert starts no earlier than provable availability; range amount remains a range. [Senate terms](https://www.ethics.senate.gov/public/index.cfm/financialdisclosure) and [statutory provision](https://www.govinfo.gov/content/pkg/USCODE-2024-title5/html/USCODE-2024-title5-partIV-chap131-subchapI-sec13107.htm).

## User interface and operations

The dashboard shows new verified filings, actor/vehicle changes, sector evidence, aggregate trends and source freshness. Every card exposes actor, type, literal size, economic cut, public/detection date, original link, review state and limitation. Filters include official ID, actor, vehicle, issuer, sector, jurisdiction, form, available-at interval and amendment status. Natural-language questions run against approved claims and evidence IDs; downloaded content cannot issue tool instructions to the model. A daily digest includes source failures and gaps as well as new facts.

Schedule according to actual releases: daily for selected filings/registers/issuer announcements, after market close for funds publishing daily, weekly for CFTC/ICI, per published quarter for 13F and sovereign holdings, and monthly for identity reconciliation. A 13F polled every minute is not a live trade feed. Indicators include successful source checks, lag between public and observed timestamps where known, official-versus-extracted counts, unresolved OCR and ticker rates, duplicate/amendment rates, valid source-link percentage and cost per reviewed claim. Report denominators and cut dates; “unsupported” is never zero transactions.

The private ChatGPT app and OpenAI Secure MCP Tunnel are configured. The MCP adapter is a read-only boundary over the internal collector, not direct database access. It exposes seventeen bounded, read-only tools: source status, source profile, one accession's evidence, evidence by an as-of instant, local F01/F02 history coverage, search of already captured F01/F02 filing versions by CIK and availability interval, a point-in-time 13F manager trend, a bounded page of the projected entity graph, an instrument resolver, a price-symbol resolver that returns a stored mapping, a price-provider candidate, or an OpenFIGI candidate for an ISIN/CUSIP/ticker/name, a cited search over captured news/community leads (bm25, cross-lingual semantic or hybrid), a descriptive overlap between supplied holdings and several captured 13F managers, a look-through of a registered fund's latest SEC N-PORT to issuer/country/category exposure, one combined portfolio analysis (look-through exposure plus issuer-level manager overlap), a descriptive risk report over stored open prices, an evidence-bound opinion, and a passage search over captured originals. The analysis tools are read-only projections over captured, unreviewed evidence; the resolver links an identifier to a captured entity and its captured evidence (an unmatched identifier stays explicit; a registered fund has no SEC look-through), the lead search returns attributed leads for verification rather than facts, the opinion tool resolves supplied holdings to captured entities and cites real evidence ids while processing holdings in memory only, and the document search locates passages with citations rather than endorsing them. `get_source_profile` exposes the registry, official route, known access/use limits, open G1–G6 gates, and local document counts for F01/F02/F05/F06/F07; it does not expose or imply political report data. Filing and as-of evidence are paginated with bounded offsets and explicit `next_offset` metadata. The local acceptance test exercises the read-only tools. ChatGPT settings refreshed the app after this tool change, and a fresh Spanish chat successfully queried the new profile tool for F05/F06/F07; this verifies only Spanish invocation of the metadata tool. Earlier Spanish/English/French acceptance otherwise exercised the five-tool version. Users must select or mention Capital Observatory in each conversation where they need its private evidence. The MCP still contains stored F01/F02 evidence only; it does not include F05–F07 report contents or collect new filings. Tools cannot collect data, change source state, approve observations, save portfolio data, place orders or issue investment recommendations. The tunnel sidecar runs in the owner's Docker network and connects outbound, so no Cloudflare tunnel or public ingress is needed.

The current historical API is suitable for bounded evidence lookups, not large analytical sweeps. A full as-of acceptance over 1,095 rows required 22 pages per cut and took 3 minutes 44 seconds. Keep Postgres as the evidence record, then optimize repeated research with server-side filters before pagination, stable keyset pagination and indexes aligned with source, availability time, accession, CIK and row ID. For larger reproducible backtests, add immutable Parquet exports and DuckDB as an analytical read layer only after source samples pass review; never replace original filings or their version lineage. Compare optimized results to the existing paginated MCP results at the same cut, and retain tests for boundary timestamps, amendments, duplicates, exclusions and no future leakage. As an explicit privacy boundary, the MCP's as-of and accession queries are hard-limited to F01/F02, and local acceptance rejects any other source in their results. These are backlog improvements, not claims about current MCP performance.

Windmill currently performs a daily health/source-state check. It does not yet collect SEC filings on a weekly schedule, and the ChatGPT app is not itself the scheduler or evidence store. Automated collection remains a separate Windmill flow that must pass the source's access/rights and quality gates, record successful-empty versus failed runs, checkpoint each batch and refresh a correction window. ChatGPT can query the data after a successful collector run; it must show source lag or errors rather than infer “no activity.”

### Controlled analysis workflow (proposed; not yet implemented)

Use a bounded workflow graph with typed outputs, not a free-running agent swarm:

1. **Question router** classifies status, filing lookup, historical comparison, contextual research or user-portfolio analysis and requests a date cut when needed.
2. **Evidence retriever** calls only registered read tools and returns original URLs, hashes, timestamps, source state, result limits and evidence IDs. Independent sources can be retrieved in parallel.
3. **Deterministic analyst** performs SQL/Python calculations for counts, exposures, quarter-to-quarter position changes, concentration or scenarios. LLMs may explain the computed values but do not supply arithmetic or interpolate missing data.
4. **Evidence reviewer** checks original filing lineage, parser version, amendments, source coverage, date precision, duplicated origin and review status. It rejects snapshots described as trades and source failures described as zero activity.
5. **Adversarial critic** tests for look-ahead leakage, affiliation double-counts, identity ambiguity, grants misclassified as purchases and unsupported causal or return claims.
6. **Report validator** emits claims only when each has evidence references, cut date, source state, assumptions and limitations; it records a reproducible run ID and tool/parser versions.

This design borrows workflow patterns from R16/R17 and report-citation patterns from R18 without adopting their investment claims. Agent count is an experiment: compare a single model with the workflow on a fixed test set, and retain extra agents only if measured citation/field accuracy or appropriate abstention improves at an acceptable cost. The first version can encode these roles as ordered steps in Windmill and ordinary deterministic Python; add LangGraph only if pause/resume, human approval or long-running multi-turn checkpoints demonstrate a need.

### User-portfolio analysis (proposed; not yet implemented)

Start with a synthetic portfolio and then an optional user-provided CSV/manual input. Ask only for security identifier, market, currency, quantity or weight, valuation date/value when known and cash by currency. Do not ask for brokerage passwords or account access. Process user holdings in memory by default; persistence requires explicit opt-in, local encryption, access control and retention/deletion behavior. Explain that a portfolio typed into ChatGPT is also shared with the connected service. Use deterministic calculations for allocation, concentration and user-defined stress scenarios; keep public filing evidence separate from the user's private holdings. A 13F overlap means a security appeared in a reported snapshot, not that its manager bought it recently or that the holding will outperform. Tax treatment is out of scope until jurisdiction, tax year and official primary sources are specified and tested. Initial outputs are exposure comparisons and scenarios, not personalized buy/sell/hold recommendations; a disclaimer alone does not remove applicable investment-advice obligations.

Cost components are hosting, original storage/backup, OCR or model usage, parser maintenance, licensed prices and commercial feeds. Research 04 did not measure a budget, and no subscription is assumed. A small private pilot can be much cheaper than global/commercial operation, but engineering and validation time is material. Do not assert a payback or trading edge from these sources.

Security controls: isolate parsers, limit document size/type, keep API keys in a secret manager with per-source scope, never send raw account exports to a research model without authorization, log access/export and protect personal data. Own-broker comparison, if later requested, uses a separately authorized read-only module; the core cannot place orders.

The owner has selected private/local research and no third-party exposure of F05–F07 reports or person-level results. The remote MCP's accession and as-of evidence are hard-limited to F01/F02; political report text and derived rows must not be exposed through that interface. Before capturing political reports, define a separate local-only store, backup boundary, and local analysis route. The Senate eFD acknowledgement has been accepted for private/local research, but no search or report download has occurred. See [the political-source capture boundary](06-political-source-capture.md).

## Quality gates and unresolved choices

Use [the roadmap gates](../roadmap.md): access/rights; field extraction against a stratified official sample; amendments and as-of replay; evidenced identity; citation/failure-aware output; measurable cost. Include difficult documents, scans, empty fields, identifier changes and near-cutoff timestamps. Set accuracy thresholds only after measuring a baseline, rather than inventing a success percentage now.

The owner still needs to choose personal/internal versus commercial use; an initial actor, vehicle and issuer watchlist; which countries matter first; budget; review ownership; and whether price/backtesting or own-portfolio comparison is needed. These choices change which Wave A subsets are implemented first. The default recommendation is R03 as SEC primary, R01 shadow comparator and adjacent US sources, R06 per missing SEC form, R05 per proven international intent, and R04 as a gated political module. This is a **proposal**, not a record of installations or live integrations.
