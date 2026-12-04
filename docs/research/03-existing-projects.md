# Research 03 — Existing repositories, services, and community material

**Reviewed:** 2026-10-04. **Method:** maintainer READMEs, selected jurisdiction documents, provider pages, recent releases and primary research; no third-party code was installed or benchmarked in this review. A project's tool count, coverage count, test claim, refresh target or performance result is its maintainer's claim until independently reproduced. A code license does not confer upstream data rights. `R01`–`R21` are stable project references, matched against sources `F01`–`F32` in Research 02.

## Main finding

US filings have several reusable pipelines. International coverage is fragmented by **intent**: a country resolver may not return substantial shareholders, and issuer announcements do not become a beneficial-ownership register. Existing AI/MCP products are interfaces or analysis workflows, not proof of primary-source fidelity or investment performance. The architecture should pick parsers per source and maintain its own temporal evidence ledger.

## Candidate repository inventory

| ID | Project | What is already built | Reuse judgement and caveat |
|---|---|---|---|
| R01 | [LuxAlgo Market Trackers](https://github.com/LuxAlgo/market-trackers) | Incremental US public-record collection, provenance links, local storage, CLI/MCP; maintainer describes 18 datasets including congressional trades, SEC insider/13F, contracts, COT and FINRA | High-priority comparison for adjacent US data. Validate completeness, source health, source rights and ticker mapping; do not count its SEC records again when R03 is primary. MIT code claimed. |
| R02 | [Market Trackers Data](https://github.com/LuxAlgo/market-trackers-data) | Published JSON snapshots and ingestion-day deltas, Parquet siblings, RSS and `manifest.json` with watermarks/health | Good historical/input comparison. Newer deltas can be rewritten; JSON is canonical while Parquet types are inferred. Published CC0 claim does not settle original Senate/House terms. |
| R03 | [sec-ownership-disclosures](https://github.com/austin-starks/sec-ownership-disclosures) | SEC Forms 3/4/5 and 13F lake, Parquet/SQLite distribution, accession/CIK/CUSIP keys, `availableAt` point-in-time field | Leading SEC extractor candidate. Confirm individual filing time, amendments, derivative and symbol semantics. Does not claim full 13D/G or world coverage. MIT code. |
| R04 | [congressional-disclosures](https://github.com/austin-starks/congressional-disclosures) | House/Senate OCR and extraction, distinct filings/printed rows/economic events, version/supersession history, checksum-verified snapshot | Useful event model. Rebuild may require OCR/model APIs; the reported refresh target is not a guarantee. Political-disclosure use conditions require separate review before operational ingestion. |
| R05 | [disclosures](https://github.com/carrotly-ai/disclosures) | TypeScript library/MCP with jurisdictional adapters, GLEIF and official links; maintainer advertises 26 sources and 21 routes | Evaluate each source/intent individually. [GB](https://github.com/carrotly-ai/disclosures/blob/main/docs/jurisdictions/GB.md) requires a supplied fetch function for TR-1; default does not read FCA NSM TR-1. [HK](https://github.com/carrotly-ai/disclosures/blob/main/docs/jurisdictions/HK.md) provides filings and partial CCASS custodian positions, not full DI ownership. Apache-2.0 code. |
| R06 | [EdgarTools](https://github.com/dgunning/edgartools) | Python SEC filing reading/parsing and financial statement access | Strong per-form parser candidate and fallback for 13D/G/Form D after fixture-level tests. It is not a complete audited event lake. MIT code. |
| R07 | [Quantgress](https://github.com/DMulajkar/Quantgress) | US Congress and adjacent alternative-data scrapers into DuckDB with read-only API | Useful source breadth and comparison, but each scraper, provenance link, as-of timestamp and non-government input need separate audit. MIT code. |
| R08 | [Congress Trading Monitor](https://github.com/kadoa-org/congress-trading-monitor) | Congressional/OGE dashboard and published dataset; README advertises large counts | UI and coverage comparator. Some OGE request-only and historical files remain on its own roadmap. A scheduled refresh commit does not prove new official data, and code MIT does not cover the commercial collection process. |
| R09 | [congress-trading-pipeline](https://github.com/seralifatih/congress-trading-pipeline) | Distinct House ZIP/PDF and Senate pipelines, normalized JSON, hosted Apify actors | Useful extraction example. House/Senate field names differ; Apify runs are billed, and a lobbying module is marked deprecated. |
| R10 | [Equibles](https://github.com/daniel3303/Equibles) | Self-hosted core for SEC, macro, Congress and market data via MCP; cloud offers additional capabilities | Compare as an all-in-one alternative, but self-hosted and cloud feature lists differ. AGPL-3.0 code and deployment obligations need case-specific review. Tool counts are not coverage tests. |
| R11 | [SEC EDGAR MCP](https://github.com/SEC-API-io/sec-edgar-mcp) | Client setup/examples for hosted sec-api.io endpoint with key; README advertises 49 tools | Managed service option, **not** a self-hostable SEC server obtained by cloning this docs repository. MIT repo license is separate from API contract. |
| R12 | [LuxAlgo MCP](https://github.com/LuxAlgo/luxalgo-mcp-server) | MCP access to R01/R02 and other LuxAlgo features; local read-only brokerage tools | Optional user interface. It does not add an independent primary regulatory feed; local own-broker functions differ from hosted public tools. |
| R13 | [OpenBB ODP](https://github.com/openbq-org/OpenBB) | Python data connector platform, API surface and downstream analytics integration | Potential query/UI adapter after evidence semantics stabilize. ODP code and OpenBB Workspace are different layers. Apache-2.0 platform license does not license data vendors. |
| R14 | [sec-edgar-downloader](https://github.com/jadchaar/sec-edgar-downloader) | Downloads SEC filings by CIK/ticker/form | Good fallback for raw bytes; extraction, amendments, available-at history and evidence ledger remain ours. |
| R15 | [LuxAlgo broker-sdk](https://github.com/LuxAlgo/broker-sdk) | Read-only normalization of a user's own brokerage accounts and statements | Optional own-portfolio module only. Interactive Brokers Flex is statement-based, not universal live account streaming. Never use as evidence of someone else's accounts. |
| R16 | [TradingAgents](https://github.com/TauricResearch/TradingAgents) | Multi-agent research/report flow and backtesting changes intended to respect data publication | Optional experimental analytics. No solution to source ownership/identity and no independently validated trading edge. Apache-2.0. |
| R17 | [AI Hedge Fund](https://github.com/virattt/ai-hedge-fund) | Educational multi-agent investment simulation, requiring financial-data and model keys | Inspiration for workflow only. The author explicitly says it does not place real trades. MIT. |
| R18 | [GPT Researcher](https://github.com/assafelovic/gpt-researcher) | General web/local research and cited report drafting | May help draft a narrative **after** verifying filing-level evidence. Citations alone do not validate a filing's fields or public time. Apache-2.0. |
| R19 | [Financial Datasets MCP](https://github.com/financial-datasets/mcp-server) | API-backed price/financial-data tool interface | Possible licensed price context. It is not a complete official ownership register; check subscription and redistribution. |
| R20 | [Graphiti](https://github.com/getzep/graphiti) | Temporal knowledge graph infrastructure | Could represent changing relationships later. It ingests no regulator by itself; avoid an early dependency without a demonstrated query need. |
| R21 | [FinGPT](https://github.com/AI4Finance-Foundation/FinGPT) | Financial NLP/model research | Optional experimentation. A financial language model is neither an original filing nor evidence of strategy returns. MIT. |

Recent commits were observed for a subset during the investigation (R01 Sep 24; R03 Sep 27; R05 Sep 22; R06 Oct 2; R08 Oct 2; R07 Sep 10; R10 Oct 3; R16 Sep 29; R17 Oct 2; R18 Sep 26; R11 Aug 17; R13 Oct 2, 2026). That measures activity only. A docs-only commit or scheduled data publish does not prove tests, production uptime, or complete coverage. Other projects' latest-commit dates were not checked consistently.

## Source-to-repository crosswalk

| Source families | Candidate components | Remaining question |
|---|---|---|
| F01–F02 SEC 13F and 3/4/5 | R03 primary candidate; R01/R06/R10 comparison | Exact forms, amendments, as-of and derivatives |
| F03–F04 13D/G, Form D, corporate events | R05/R06/R10/R11/R14 partially | Per-form extraction and investor identification |
| F05–F07 House, Senate, OGE | R01/R04/R07–R10/R12; OGE mainly R08 | Source terms, OCR, versioning, request-only gaps |
| F08–F11 UK, NL, ES, FR | R05 partial; no verified CNMV component | TR-1 injection, type-by-country test, original portal |
| F12–F20 Canada, HK, JP, AU, IN, SG, KR, BR, CN | R05 by selected intent; many specific gaps | HK DI and SGX not covered by HKEXnews/ACRA; each form needs proof |
| F21–F25 sovereign/transparent funds, CFTC, ICI, FINRA | R01/R10 for some US market data; no validated fund/ICI import | Independent fund downloads and series vintages |
| F26–F30 private deals, crypto, identity, procurement, Quiver | R05 identity/Form D; R01/R07/R10 US contracts; commercial providers for others | Contract rights, attribution, TED and individual investment evidence |
| F31–F32 news and community | R18/R21 only as general tools | Primary source verification and no unsupported trade claims |

These are candidates, not integrations already shown to work. A README's country count is not a certification of every filing or ownership event in that country.

## Services and documentation to consider

| Service | Purpose and decision condition |
|---|---|
| [Quiver](https://www.quiverquant.com/) | Searchable US alternative-data aggregates; compare against filings, licensed API scope, refresh and corrections. |
| [PitchBook](https://pitchbook.com/products/direct-access-data/api), [Crunchbase](https://about.crunchbase.com/data), [Preqin](https://www.preqin.com/our-products/preqin-pro) | Private companies, funding rounds, fund profiles; request coverage, provenance, prices and permitted redistribution for a defined universe. |
| [Nansen](https://docs.nansen.ai/api/smart-money), [Arkham](https://info.arkm.com/research/a-guide-to-arkham-intels-industry-leading-tagging-system) | Attributed on-chain entities; inspect chain transactions and confidence in labels separately. |
| [sec-api.io](https://github.com/SEC-API-io/sec-edgar-mcp) | Hosted SEC research; dependent on API credentials and terms, unlike self-run filing downloads. |
| [Apify](https://github.com/seralifatih/congress-trading-pipeline) | Managed R09 runs; budget per execution/result and verify source permissions. |

Useful maintainer documentation: [SEC access policy](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data), [EdgarTools guide](https://edgartools.readthedocs.io/en/latest/), [R03 point-in-time guidance](https://github.com/austin-starks/sec-ownership-disclosures#point-in-time-or-it-is-not-usable-for-research), [R04 table/version guide](https://github.com/austin-starks/congressional-disclosures#what-lands-in-sqlite), [LuxAlgo disclosure-date walkthrough](https://github.com/LuxAlgo/market-trackers/blob/main/notebooks/congress-disclosure-returns.md), [R05 GB](https://github.com/carrotly-ai/disclosures/blob/main/docs/jurisdictions/GB.md) and [HK](https://github.com/carrotly-ai/disclosures/blob/main/docs/jurisdictions/HK.md).

Community threads such as a [self-reported congressional disclosure-lag calculation](https://www.reddit.com/r/tradewithcongress/comments/1vzqya8/i_measured_the_disclosure_lag_on_14288/) and [look-ahead-bias discussion](https://www.reddit.com/r/algotrading/comments/1tadlhy/forward_testing_of_model_posted_last_week/) can motivate validation tests. They are not audited latency distributions or performance evidence. The LuxAlgo walkthrough explicitly uses filing date rather than earlier trade date and user-supplied licensed prices; even then a descriptive price move is not causation, exact dollar P&L, or a tradeable advantage.

## Integration risk register

| Risk | Required check |
|---|---|
| Double counting across PDFs, parser rows and vendors | Document-level IDs, economic-event reconciliation, reversible amendment history |
| Future leakage | Public/observed timestamps, as-of queries and excluded rows with unknown availability |
| Wrong transaction or owner semantics | Form-code reference, custodian versus beneficial owner, corporate-action denominator |
| Broken portals and stale datasets | Source-health canaries, manifest/snapshot generation time, documented failures |
| Upstream code/data license mismatch | Separate code review from each original-source and product term |
| OCR/model or symbol bias | Manual stratified samples, missing-ticker rates, extraction confidence and cost |

The architecture in Research 04 evaluates R01/R02, R03, R04, R05 and R06 first. The others are comparison points or modules justified only by a concrete need. No project is adopted wholesale at this stage.

## POC reuse decisions rechecked 2026-10-04

- **R03 + SEC originals:** keep the current R03 import pinned and accession-scoped. It is a parser and comparison dataset, not the evidence authority; every surfaced fact must retain the SEC original, hash, parser version and amendment context.
- **R01/R02:** evaluate the year-sharded historical snapshots and manifest/watermark pattern as a cross-check after checking the actual source URL, freshness, per-source terms, and duplicate origins. R01/R02 do not count as independent SEC evidence when they repackage the same filing.
- **R06:** add only when a concrete SEC form or XML variant is missing; compare fixtures to SEC original documents instead of replacing the common evidence model.
- **R05:** use only a tested country/form/intent route. An adapter count in a README is not a country coverage claim.
- **R12:** borrow interface patterns such as bounded query windows, pagination, byte limits and provenance; do not expose its combined journal writes, broker actions or broad MCP surface in this read-only app.
- **R13:** postpone provider integrations until the evidence contracts stabilize; verify the exact provider and data-use terms, not only the platform license.
- **R15:** keep brokerage normalization separate and read-only, after the synthetic/manual portfolio workflow is proven. Exclude order modules.
- **R16/R17/R18:** use workflow/checkpoint and cited-research patterns as design references only. They do not establish a trading edge, SEC field correctness or a right to persist third-party web data.
- **R20:** do not add a graph database while Postgres can answer current source, filing and as-of questions. Revisit only if entity/temporal multi-hop queries show measurable gaps; any graph stays a projection with evidence lineage, not the record of truth.
- **R10:** do not bring AGPL-licensed code into the current service unless its obligations are reviewed against the intended deployment.

For a multi-agent flow, use explicit planner/retriever/calculator/evidence-review/critic/validator steps with structured outputs. Parallelize independent retrieval only. The orchestrator must test whether extra agents improve exact citations, date correctness and abstention at acceptable cost; agent count itself is not a quality metric. The ICML 2024 evaluation found multi-agent debate was not reliably superior to simpler baselines without task-specific optimization ([PMLR paper](https://proceedings.mlr.press/v235/smit24a.html)). A recent review of financial agent systems also motivates stronger point-in-time splits, transaction-cost reporting and reproducibility checks ([review](https://arxiv.org/abs/2605.19337)); neither source demonstrates investment returns for this observatory.
