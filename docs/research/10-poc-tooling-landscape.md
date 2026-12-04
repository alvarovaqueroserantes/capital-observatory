# Research 10 — POC tooling landscape (ingestion, registers, identity, retrieval)

**Reviewed:** 2026-10-05. **Status:** sourced internet research, not tested integrations. Star counts, release tags and push dates were observed via the GitHub API / PyPI / official pages during this session; they are snapshots. Every "coverage count" inside a README or vendor page is a **claim** and is marked UNVERIFIED until it is replayed against the primary source and passes the gates in `docs/roadmap.md`. A code license never licenses source data.

**Classification:** `OFFICIAL-FREE` (government/regulator source) · `COMMERCIAL` (paid) · `COMMUNITY` (open-source repository) · `MCP` (Model Context Protocol interface, may wrap any of the above).

## 1. SEC EDGAR ingestion / parsing

| Name | URL | Type | What it does | Language | License (code) | Freshness | Stars | Fit for us | Data-rights / terms risk | Integration note |
|---|---|---|---|---|---|---|---|---|---|---|
| SEC EDGAR APIs (official) | https://www.sec.gov/edgar/sec-api-documentation | OFFICIAL-FREE | `data.sec.gov/submissions`, XBRL companyconcept/companyfacts/frames, nightly bulk ZIPs; no key | Any (JSON/REST) | Public domain (US Gov) | Live | n/a | **Core source of truth** | Descriptive User-Agent + <=10 req/s; no CORS; redistribution fine | Already our upstream; bulk `submissions.zip` + `companyfacts.zip` for backfill |
| EDGAR Full-Text Search (official) | https://efts.sec.gov/LATEST/search-index | OFFICIAL-FREE | Full-text search since 2001 | Any | Public domain | Live | n/a | Resolution layer over filings | Same fair-access limits | Undocumented but stable; used by MCP servers below |
| dgunning/edgartools | https://github.com/dgunning/edgartools | COMMUNITY + MCP | Typed Python API (10-K/Q, 8-K, Forms 3/4/5, 13F, ADV, proxies, XBRL), pandas, caching, built-in MCP + LLM-ready text | Python | MIT | v5.60.0 (2026-10-02), pushed 2026-10-05 | 2,768 | **Strongest general parser** | Wraps public EDGAR; fair-access | Import as library; MIT. Powers edgar.tools |
| jadchaar/sec-edgar-downloader | https://github.com/jadchaar/sec-edgar-downloader | COMMUNITY | Downloads filing documents with rate-limit handling | Python | MIT | 5.1.0 (2026-02-02) | 717 | Bulk document fetch only | Public EDGAR | Pairs with a parser; no parsing itself |
| jadchaar/sec-edgar-api | https://github.com/jadchaar/sec-edgar-api | COMMUNITY | Lightweight wrapper of EDGAR submissions/XBRL JSON | Python | MIT | pushed 2026-08-25 | 107 | Thin client for official APIs | Public EDGAR | Low-dependency alternative |
| austin-starks/sec-ownership-disclosures | https://github.com/austin-starks/sec-ownership-disclosures | COMMUNITY | Point-in-time lake of Forms 3/4/5 + 13F; `availableAt`; amendment-as-version; idempotent; audit-by-reparse; SQLite/Parquet | TypeScript/Node >=22 | MIT | v0.4.0 (2026-09-24) | 1 | **Best conceptual fit** for our temporal/evidence rules (already R03) | Public EDGAR | Young + tiny; vendor the logic, don't depend on it operationally |
| LuxAlgo/market-trackers | https://github.com/LuxAlgo/market-trackers | COMMUNITY + MCP | 18 primary-source datasets -> normalized schema -> MCP + CLI + free dumps; insider 3/4/5, 13F-HR, congress, USAspending, lobbying; provenance deep-link; SQLite/Postgres | TypeScript | MIT code / CC0 data | pushed 2026-10-05 | 37 | **Closest architecture match** (R01) | SEC User-Agent required; CC0 data easy to reuse | `sync --source edgar`; `--db postgres://...`; data at LuxAlgo/market-trackers-data |
| daniel3303/Equibles | https://github.com/daniel3303/Equibles | COMMUNITY + MCP | Self-hosted financial-data MCP (README claims 64 tools): SEC, XBRL, 13F, insider + congressional, short interest, FRED, prices; paid cloud adds transcripts/options | C#/.NET | AGPL-3.0 | v1.6.1 (2026-08-22) | 230 | Broad one-stop MCP | AGPL copyleft; commercial upsell | License caution for a closed product |
| sec-api.io | https://www.sec-api.io/ | COMMERCIAL | Search/stream/parse EDGAR; structured Forms 3/4/5 JSON (claims 11.4M insider transactions 2003-present), 13F, XBRL, bulk, websocket | REST | Proprietary | Live | n/a | Fast normalized insider/13F JSON | Paid; contract governs redistribution | Optional accelerator; official EDGAR is enough for v1 |
| stefanoamorelli/sec-edgar-mcp | https://github.com/stefanoamorelli/sec-edgar-mcp | MCP | Read-only MCP: company/CIK, filings, XBRL, Forms 3/4/5; SEC URL per response | Python | AGPL-3.0 | v1.1.0 (2026-08-20) | 364 | Mature comparison for our 6-tool MCP | AGPL | May block embedding |
| cyanheads/secedgar-mcp-server | https://github.com/cyanheads/secedgar-mcp-server | MCP | Query EDGAR filings/XBRL; STDIO or Streamable HTTP | TypeScript | Apache-2.0 | v0.15.11 (2026-10-04) | 10 | Permissive MCP alternative | Apache-2.0 | Low adoption |
| sareegpt/edgartools-mcp | https://github.com/sareegpt/edgartools-mcp | MCP | MCP wrapper around edgartools | Python | MIT | pushed 2026-02-18 | 16 | Thin MCP over edgartools | MIT | Monitor maintenance |
| edgar.tools MCP (hosted) | https://www.edgar.tools/mcp | COMMERCIAL MCP | Hosted MCP over edgartools with enriched signals; free/Pro/Analyst | HTTP | Proprietary | Live | n/a | Fast natural-language filing QA | Paid; data leaves your machine | Contrast with local OSS edgartools MCP |

Additional SEC MCPs seen but not recommended without review: `cotrane/mcp-edgar-sec` (MIT, 7*, push 2025-04), `LuisRincon23/SEC-MCP` (MIT, 16*, 2025-07), `guptaprakhariitr/sec-edgar-mcp` (hosted Cloudflare; free tier 100 calls/mo/IP - claim), `kpace/sec-edgar-mcp-benchmarks` (MIT, evaluation harness only).

## 2. European / Asian ownership and insider registers

| Name | URL | Type | What it does | Language | License (code) | Freshness | Stars | Fit for us | Data-rights / terms risk | Integration note |
|---|---|---|---|---|---|---|---|---|---|---|
| carrotly-ai/disclosures | https://github.com/carrotly-ai/disclosures | COMMUNITY + MCP | TS library + MCP. README claims 26 official sources / 21 jurisdiction routes incl. SEC, GLEIF, Companies House, FCA NSM, OpenDART, EDINET, cninfo, SZSE, BSE, TWSE, CVM, BaFin, info-financiere, HKEXnews, ACRA, AFM, ASX, ASIC; source link per answer | TypeScript | Apache-2.0 | created 2026-08-05, pushed 2026-10-04 | 2 | **Best single candidate on paper** for the Europe/Asia expansion (R05) | "official sources only" is a **README claim UNVERIFIED**; per-source ToS apply | Validate each route against the primary portal before trusting; Apache-2.0 is embed-friendly |
| OpenDART (official, Korea) | https://opendart.fss.or.kr/ | OFFICIAL-FREE | FSS disclosure API: filings, financials, equity/ownership disclosures, major events | REST/XML | Government open API | Live | n/a | Official Korean source | Free API key; stated call limits (verify) | Requires registration + key |
| FinanceData/OpenDartReader | https://github.com/FinanceData/OpenDartReader | COMMUNITY | Python client for all documented OpenDART endpoints | Python | MIT | pushed 2026-08-10 | 478 | Mature KR connector | Wraps official API key | Canonical Python client |
| eddmpython/dartlab | https://github.com/eddmpython/dartlab | COMMUNITY | KR DART + SEC EDGAR filings as structured Python data; XBRL | Python | Apache-2.0 | v0.12.0 (2026-09-30) | 222 | Cross-market (KR+US) models | Apache-2.0 | Good if unified KR+US needed |
| chrisryugj/korean-dart-mcp | https://github.com/chrisryugj/korean-dart-mcp | MCP | README claims 83 DART APIs -> 15 MCP tools (disclosure, financials, ownership, XBRL, HWP/PDF->markdown) | TypeScript | MIT | pushed 2026-10-01 | 110 | Ready-made KR MCP | MIT | npm `korean-dart-mcp` |
| EDINET (official, Japan) | https://disclosure.edinet-fsa.go.jp/ | OFFICIAL-FREE | FSA disclosure incl. large-shareholding reports, XBRL; API v2 | REST | Government | Live | n/a | Official Japanese source incl. ownership | **Registration + API key now required** | Mirror documents + parse locally |
| matthelmer/edinet-tools | https://github.com/matthelmer/edinet-tools | COMMUNITY | README claims 42 EDINET doc types typed; entity resolution by name/ticker/EDINET code | Python | MIT | v0.8.4 (2026-09-10) | 55 | Best-maintained EDINET parser | Needs EDINET key | Prefer over abandoned edinet_xbrl |
| ajtgjmdjp/edinet-mcp | https://github.com/ajtgjmdjp/edinet-mcp | MCP | EDINET XBRL parsing + MCP server | Python | Apache-2.0 | pushed 2026-09-28 | 18 | JP MCP option | Apache-2.0 | Smaller project |
| BuffettCode/edinet_xbrl | https://github.com/BuffettCode/edinet_xbrl | COMMUNITY | Historical EDINET xbrl parser | Python | Apache-2.0 | **pushed 2020-10-30 - ABANDONED** | 140 | Historical only | Apache-2.0 | Do not adopt; API v2 changed |
| SakanaAI/edinet2dataset | https://github.com/SakanaAI/edinet2dataset | COMMUNITY | Builds datasets from EDINET | Python | Apache-2.0 | pushed 2026-09-18 | 41 | Dataset construction reference | Apache-2.0 | Research-lab maintained |
| FCA National Storage Mechanism (UK) | https://data.fca.org.uk/ | OFFICIAL-FREE | UK regulated-information repository incl. TR-1 major-shareholding notifications; site states M2M web services exist | Web/API | Government (FCA) | Live | n/a | Official UK ownership route | Terms per data.fca.org.uk; API surface not documented publicly | Confirm exact M2M endpoints; may need written access |
| AFM (Netherlands) | https://www.afm.nl/en/sector/registers | OFFICIAL-FREE | Registers incl. substantial holdings, issued capital, directors; daily update service; downloadable registers | Web | Government (AFM) | Live | n/a | Official Dutch route | Register/ToS; **programmatic API UNVERIFIED** | Bulk/downloadable registers likely; verify format + schedule |
| CNMV (Spain) | https://www.cnmv.es/portal/Consultas/OpenData/home.aspx | OFFICIAL-FREE | Open Data portal + filings (substantial holdings, inside information) | Web/API | Government (CNMV) | Live | n/a | Official Spanish route | **API/format UNVERIFIED** (403 to automated fetch here) | Fetch with allow-listed UA; community wrappers exist |
| JaviChulvi/cnmv-cli | https://github.com/JaviChulvi/cnmv-cli | COMMUNITY | CLI to discover/download CNMV annual filings -> JSONL | unknown | **none declared** | pushed 2026-09-27 | 1 | Practical CNMV connector | No license -> avoid redistribution | Reference only |
| BquantFinance/cnmv | https://github.com/BquantFinance/cnmv | COMMUNITY | CNMV portfolio/PDF extraction | Python | **none declared** | 2026-02 | 3 | Reference code | No license | Reference only |
| pudo/sedar | https://github.com/pudo/sedar | COMMUNITY | Scraping SEDAR (Canada) | Python | **none declared** | pushed 2026-09-11 | 33 | Historical SEDAR reference | No license; scraping ToS | SEDI retired; see SEDAR+ |
| andrewharrop/SEDARPlus | https://github.com/andrewharrop/SEDARPlus | COMMUNITY | Programmatic access to SEDAR+ | Python | MIT | **pushed 2023-08-05 - ABANDONED** | 6 | SEDAR+ attempt | Scraping/ToS | Don't rely on it |
| SEDAR+ (official, Canada) | https://www.sedarplus.ca/ | OFFICIAL | National filing system replacing SEDI/SEDAR; insider + issuer filings | Web | Government | Live | n/a | Official Canadian route | **Bot-protected (Radware); bulk/API UNVERIFIED** | Manual/allow-listed access; confirm terms |
| HKEXnews / SFC Disclosure of Interests (HK) | https://www2.hkexnews.hk/ · https://www.sfc.hk/ | OFFICIAL-FREE | HKEXnews + SFC DI register for directors/chiefs | Web | Government/exchange | Live | n/a | Official HK ownership route | **No documented free API; scraping likely** | Scrape with care; check terms |
| NSE / BSE (official, India) | https://www.nseindia.com/ · https://www.bseindia.com/ | OFFICIAL | Exchange filings/announcements incl. shareholding patterns | Web | Exchange | Live | n/a | Official Indian route | **No official free bulk API; anti-bot** | Expect scraping or paid vendor |
| Tapetide-hq/nse-bse-indian-stock-market-data-mcp | https://github.com/Tapetide-hq/nse-bse-indian-stock-market-data-mcp | MCP | README claims 52 tools over 8,200+ stocks (mostly market data, not filings) | TypeScript | MIT | pushed 2026-10-02 | 134 | India market-data MCP | MIT; upstream ToS | Validate filing/ownership coverage |
| CVM open data (Brazil) | https://dados.cvm.gov.br/dados/CIA_ABERTA/ | OFFICIAL-FREE | Open Data portal: registry, documents, events; bulk CSV/ZIP | Bulk CSV | Government open data | Live | n/a | Official Brazilian route, clean bulk | Open data; cite source | Straightforward bulk ingest |
| ASX (official, Australia) | https://www.asx.com.au/ | OFFICIAL | Company announcements incl. substantial-holder notices | Web | Exchange | Live | n/a | Official Australian route | **No free official API; scraping** | Community scrapers stale/unlicensed |

Note: `datasinking` (https://github.com/heubme2020/datasinking, MIT, 20*, pushed 2026-10-04) exposes full-text financial reports for US/China/Japan/Korea/Taiwan as Markdown via REST + MCP - useful for retrieval, not a register connector.

## 3. Entity identity

| Name | URL | Type | What it does | Language | License (code) | Freshness | Fit for us | Data-rights / terms risk |
|---|---|---|---|---|---|---|---|---|
| GLEIF API + Golden Copy | https://www.gleif.org/en/lei-data/gleif-api | OFFICIAL-FREE | LEI Level 1 + who-owns-whom Level 2; API + bulk + delta; ISIN/MIC/OpenCorporates->LEI mappings | REST + bulk | GLEIF open data policy | Live | **Primary entity-ID spine** | GLEIF terms; Level 2 has separate ROC policy |
| olgasafonova/gleif-mcp-server | https://github.com/olgasafonova/gleif-mcp-server | MCP | MCP access to GLEIF | TypeScript | MIT | pushed 2026-10-05 | Turnkey GLEIF in MCP | MIT; wraps GLEIF |
| Companies House API (UK) | https://developer.company-information.service.gov.uk/ | OFFICIAL-FREE | Company data, officers, filing history, charges, PSC | REST/JSON | Government (OGL-style) | Live | **Core UK identity/ownership** | Free key; rate limits; personal-data handling |
| stefanoamorelli/companies-house-mcp | https://github.com/stefanoamorelli/companies-house-mcp | MCP | CH search/profile/filings/officers/charges | Python | AGPL-3.0 | pushed 2026-06-21 | CH MCP (AGPL caveat) | AGPL-3.0 |
| aicayzer/companies-house-mcp | https://github.com/aicayzer/companies-house-mcp | MCP | CLI + MCP for CH incl. ownership/DD | TypeScript | MIT | pushed 2026-09-30 | MIT CH MCP option | MIT; needs CH key |
| openownership/bods-uk-psc-pipeline | https://github.com/openownership/bods-uk-psc-pipeline | COMMUNITY | CH PSC + company data -> BODS v0.4 statements | Python | AGPL-3.0 | pushed 2026-04-13 | Standardized beneficial-ownership model | AGPL; OGL source |
| StephenAbbott/bods-mapper | https://github.com/StephenAbbott/bods-mapper | COMMUNITY | CH PSC -> BODS v0.4 mapper | Python | MIT | pushed 2026-06-19 | Lightweight BODS mapping | MIT; OGL source |
| bellingcat/sugartrail | https://github.com/bellingcat/sugartrail | COMMUNITY | Visual company/officer/address networks over CH | Python/JS | MIT | pushed 2026-02-21 | Investigations UX reference | MIT |
| OpenCorporates | https://opencorporates.com/ | COMMERCIAL | Global company registry aggregation + beneficial ownership | REST | Proprietary | Live | Broad cross-jurisdiction data | Commercial license; bulk needs agreement |
| pjryan126/opyncorporates | https://github.com/pjryan126/opyncorporates | COMMUNITY | OpenCorporates client | Python | MIT | **pushed 2019-02 - ABANDONED** | Reference | MIT |
| Wikidata | https://www.wikidata.org/ | OFFICIAL-FREE (community-run) | Company entities (LEI, tickers, HQ, industry) | SPARQL/REST | CC0 | Live | Free enrichment/reconciliation aid | CC0; lower authority than GLEIF |
| swiftkit-dev/wikidata-company-lookup | https://github.com/swiftkit-dev/wikidata-company-lookup | COMMUNITY | Name -> website/logo/country/industry/tickers | JS | MIT | pushed 2026-10-04 | Tiny enrichment helper | CC0 source, MIT code |

## 4. Retrieval / RAG over filings and document graphs

| Name | URL | Type | What it does | Language | License (code) | Freshness | Fit for us | Data-rights / terms risk |
|---|---|---|---|---|---|---|---|---|
| Microsoft GraphRAG | https://github.com/microsoft/graphrag | COMMUNITY | Graph-based RAG: entity/relation extraction -> community summaries; query over a document graph | Python | MIT | pushed 2026-10-05 | Reference for KG-of-documents | MIT; heavy LLM cost to build |
| HKUDS/LightRAG | https://github.com/HKUDS/LightRAG | COMMUNITY | Lightweight dual-level (graph + vector) RAG | Python | MIT | pushed 2026-10-03 | Pragmatic retrieval baseline | MIT |
| RAGFlow | https://github.com/infiniflow/ragflow | COMMUNITY | Full RAG engine with deep document understanding, citation, agents | Python | Apache-2.0 | pushed 2026-10-04 | Citation-first self-hosted platform | Apache-2.0 |
| docling-project/docling | https://github.com/docling-project/docling | COMMUNITY | Document -> structured Markdown/JSON (PDF/DOCX/PPTX/HTML/images), tables + OCR, layout | Python | MIT | pushed 2026-10-05 | **Front-end parser** before chunk/embed | MIT; `docling-serve` for batch API |
| edgartools (MCP + LLM text) | https://github.com/dgunning/edgartools | COMMUNITY | Built-in MCP and LLM-ready section text | Python | MIT | v5.60.0 (2026-10-02) | Ties parsing to retrieval | MIT |
| OpenBB | https://github.com/OpenBB-finance/OpenBB | COMMUNITY | Open data platform; connectors + MCP; SEC among providers | Python | Apache-2.0 | pushed 2026-10-02 | Broad research platform / agent surface | Apache-2.0; large surface |
| carrotly-ai/disclosures (MCP) | https://github.com/carrotly-ai/disclosures | MCP | Structured retrieval across registers with source links | TypeScript | Apache-2.0 | pushed 2026-10-04 | Retrieval layer over Europe/Asia | Apache-2.0; per-source ToS |
| LuxAlgo/market-trackers (MCP) | https://github.com/LuxAlgo/market-trackers | MCP | Structured retrieval (not vector RAG) over US public record | TypeScript | MIT / CC0 | pushed 2026-10-05 | Deterministic retrieval for facts | MIT/CC0 |

## Synthesis — best bets

**Tier 1 — adopt / prototype now**
1. **SEC EDGAR official APIs + `dgunning/edgartools` (MIT, 2.8k*).** Our unaudited source of truth plus the best-maintained parser (13F, Forms 3/4/5, XBRL, MCP, LLM text). Keep our own parser-version/accession provenance on top rather than trusting edgartools' convenience fields.
2. **`LuxAlgo/market-trackers` (MIT code / CC0 data) and `austin-starks/sec-ownership-disclosures` (MIT).** The first mirrors our collector + read-only MCP + per-row provenance and normalizes insider 3/4/5 and 13F with idempotent, watermark-based sync. The second encodes filing-time vs time-first-knowable plus amendment-as-version without overwrites (already R03). Both are young/low-star: treat as blueprints to vendor, not runtime dependencies.
3. **GLEIF API + Golden Copy and UK Companies House API (official, free).** Entity-identity spine (LEI Level 1 + Level 2) plus PSC beneficial ownership, without commercial lock-in.

**Tier 2 — the Europe/Asia expansion layer**
4. **`carrotly-ai/disclosures` (Apache-2.0, MCP + TS library).** Single best match on paper for Europe/Asia registers; **brand-new (created 2026-08), 2*, "26 sources / 21 routes" is a README claim UNVERIFIED.** Use to learn the route map, then validate each route against the primary portal.
5. **Official register APIs that are genuinely free: OpenDART (Korea), EDINET (Japan, API v2 key), CVM open data (Brazil bulk).** Use `FinanceData/OpenDartReader` (MIT) and `matthelmer/edinet-tools` (MIT). **Avoid `BuffettCode/edinet_xbrl` (abandoned 2020).**
6. **FCA NSM (UK) and AFM (NL)** official and free; FCA advertises M2M services, AFM publishes downloadable registers plus a daily update feed. Treat exact API/format as UNVERIFIED and confirm terms in writing.

**Tier 3 — retrieval (keep separate from facts)**
7. **`docling` (MIT) -> chunk/embed -> `LightRAG` (MIT), `microsoft/graphrag` (MIT) or self-hosted `RAGFlow` (Apache-2.0)** for narrative retrieval over filing text, with citation-to-source enforced at the schema level. RAG locates passages; it does not author facts.

**Explicitly de-prioritized / avoid**
- **`sec-api.io`, OpenCorporates, Equibles Cloud, edgar.tools** - commercial accelerators with redistribution constraints; derived-from-public data should not be a paid dependency in v1.
- **Abandoned repos:** `pjryan126/opyncorporates` (2019), `BuffettCode/edinet_xbrl` (2020), `andrewharrop/SEDARPlus` (2023).
- **India (NSE/BSE), HK (HKEX/SFC), Canada (SEDAR+), Australia (ASX):** official but **no verified free bulk/API**; expect anti-bot scraping and per-site ToS risk. Budget legal review before automating.

**Cross-cutting cautions**
- Every coverage count above is a vendor/README claim: **UNVERIFIED** until replayed against the primary source and passing G2/G3/G4.
- SEC fair-access (descriptive User-Agent, <=10 req/s) applies to every US wrapper; GLEIF Level 2 carries a separate ROC policy; Companies House imposes keyed rate limits and PSC personal-data handling.
- Prefer **MIT/Apache/CC0** components for embedding; flag **AGPL** (sec-edgar-mcp, Equibles, companies-house-mcp, BODS pipeline) as a deliberate decision.
