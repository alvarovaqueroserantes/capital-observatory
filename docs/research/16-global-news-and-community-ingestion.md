# Research 16 — Worldwide multilingual news, community and continuous sources

**Reviewed:** 2026-10-05. **Status:** sourced research plus the first implementation. `observatory/feeds.py` ingests a curated global feed catalog and arbitrary Google News queries as discovery **leads** (never facts), with language/region stored. All coverage counts and third-party claims are **UNVERIFIED** until replayed against the primary source. Legal boundaries from `AGENTS.md` and Research 11 still apply.

## Goal

Recover the maximum amount of free, public, continuously-updated market information from **every region and language**, index it with provenance, and turn it into trend signals — without ever promoting a news item or a social post to a filing fact.

## What is implemented now

- `observatory/data/feeds.json`: a curated catalog of **~72 feeds** across central banks, newswires, national business press and blogs, spanning `US, CA, UK, IE, EU, DE, FR, ES, IT, NL, SE, NO, PL, BR, MX, AR, JP, KR, HK, SG, IN, ID, VN, TH, SA, ZA, NG, KE, AU, NZ` and languages `en, de, fr, es, pt, ja, sv, no, pl, it, nl, da, id, vi`.
- `observatory/feeds.py`: robust RSS 2.0 / Atom parsing (stdlib, entity-declaration rejected), retry/backoff, per-feed health, and **Google News RSS by language/country** for any query (`hl/gl/ceid`), so any topic can be pulled in any language.
- Migration `0900`: `discovery_lead.language` and `.region` (indexed).
- Commands `feeds-list` and `feeds-refresh` (preview by default, `--execute` to store).

## Source map (verified where noted)

### A. Global backbones and wires
| Source | Access | Notes |
|---|---|---|
| **GDELT 2.0 DOC API** | JSON/RSS, free | 65 languages auto-translated, back to 2017; rate-limited (429) — already used, errors surfaced |
| **Google News RSS** | RSS, free | `news.google.com/rss/search?q=..&hl=..&gl=..&ceid=cc:lang`; the best free multilingual tape for arbitrary topics/entities |
| **PR Newswire / GlobeNewswire / Business Wire / Media OutReach** | RSS, free | Corporate releases; redistribution restricted (headline + link only) |
| **RSSHub (self-host, AGPL)** | converts scrape-only sites to RSS | for Reuters/AP/WeChat and JS-only publishers; needs self-hosting |

### B. Central banks & regulators (high-signal, feed-native)
Fed (press/metrics), ECB (press/blog), Bank of England (news/publications), Bank of Japan, Bank of Canada, RBI, SEBI — all RSS. Others (PBoC, Banxico, BCB, HKEX, LSE RNS, SGX, TWSE, cninfo, ASX, JSE, Tadawul) are **scrape/HTML-only** and brittle → park behind a maintained scraper with parser versions.

### C. National business press by region (RSS)
US (WSJ, CNBC, MarketWatch, NYT), UK/IE (BBC, Guardian, Sky, FT, City AM, RTE), EU (Handelsblatt, FAZ, Spiegel, DW, Le Monde, France24, El País, Expansión, ANSA, NOS, DI, E24, Bankier), LatAm (InfoMoney, Exame, G1, Valor, El Financiero, El Economista MX, Ámbito), Asia (NHK, Japan Times, Nikkei Asia, Yonhap, KED, SCMP, Straits Times, CNA, Economic Times, Mint, Kontan, VnExpress, City J Post), ME/Africa/Oceania (Arab News, Moneyweb, BusinessDay NG, Nairametrics, Capital FM KE, ABC, SMH, RNZ).

### D. Continuously-updated code/data repositories (consume via raw/releases/Actions artifacts/commit `.atom`)
`wilsonfreitas/awesome-quant`, `JerBouma/FinanceDatabase` (300k+ symbols, daily), `dgunning/edgartools`, `sec-edgar/sec-edgar`, `austin-starks/sec-ownership-disclosures`, `kovagent/fundskit` (nightly 13F parquet), `pydata/pandas-datareader`, `OpenBB`, `dbnomics` clients, `simonlin1212/global-stock-data`, HuggingFace market datasets. These publish datasets/docs that have **no conventional API**; Releases/Actions artifacts are the under-used half.

### E. Hard-to-access data routes (free)
Google News RSS per query/language; SEC structured (`submissions`, full-text, XBRL frames, bulk ZIP); GitHub as a data store; Wayback CDX change detection; CKAN (`data.gov.uk`), Socrata, Eurostat SDMX, World Bank, IMF DataMapper, UN Comtrade preview, GLEIF LEI, Wikidata SPARQL, OpenFIGI crosswalk.

## Multilingual indexing plan (buildable on an 8 GB GPU)

1. **Language**: `fastText lid.176.ftz` first (176 langs, CPU), **Lingua** fallback for short social text, GlotLID for long-tail; store detector + version + confidence. (A script-only heuristic ships in `feeds.detect_script` for feeds that declare no language.)
2. **Embed natively**: **BGE-M3** (MIT; dense+sparse+ColBERT, 8192 tokens, 100+ langs) so a query in one language retrieves documents in another; translate only the small subset that needs English-only extraction (FinBERT/NER), storing the translation as a derived artifact.
3. **Dedup/cluster**: SimHash (near-dup) → MinHash-LSH (`datasketch`, MIT) → semantic dedup + time-windowed clustering (HDBSCAN over BGE-M3 embeddings). **Count independent origins, not articles**: N copies of one wire = 1 origin.
4. **Entity link**: multilingual NER → canonical IDs (**GLEIF LEI** preferred, **SEC CIK** for US, **OpenFIGI/ISIN** for instruments, Wikidata as a crosswalk). Store every candidate + confidence + registry version.
5. **Index**: vector store (faiss/Qdrant) + full-text (Postgres FTS or OpenSearch) + the event/entity graph, keeping **FACTS** (filings/registers) and **LEADS** (news/social) in separate layers.
6. **Trend signal**: aggregate by canonical entity/event over windows; tone via FinBERT; require **independent-origin count**, temporal precedence, a primary-source link, and FDR/out-of-sample checks before calling anything a "trend".

## Validity rules
1. **Corroborate by independent origin**, never by article count (dedup first).
2. **Prefer the primary source**; news/social stay `{claim, verdict:none}` leads until a filing/registry supports them.
3. **Control for multiplicity and time**: pre-registered thresholds, base rates, temporal precedence, FDR, and out-of-sample backtest (the `observatory/evaluation.py` harness).

## Legal caveats
1. **EU DSM Art. 15 (press-publisher right)** — no reproduction of more than *very short* extracts of EU press publications without authorization; hyperlinks and individual words are excluded, snippets are not. Store **link + minimal snippet** only.
2. **Reddit / X / Seeking Alpha / StockTwits** — commercial use, redistribution and indexing restricted or banned (already handled by keeping these out or internal/attributed).
3. **robots.txt (RFC 9309) + GDPR** — honor per-site rules (robots is not a license) and support erasure/opt-out for personal data mentioned in articles; keep feeds as discovery, not a content license.

## Pipeline (target)

```
raw multilingual feed / GDELT / Google News
  → store URL, source, fetched_at, hash, robots/ToS snapshot        (leads layer)
  → language ID (fastText/Lingua)          → dedup/cluster (SimHash/MinHash/embeddings)
  → entity link (LEI/CIK/OpenFIGI/Wikidata) → index (vector + FTS + graph)
  → trend signal (independent origins + primary-source flag + FDR)  → claim record
```

## UNVERIFIED items to replay before operational claims
GlotLID coverage; MBFC methodology; Ad Fontes/Cohere pricing; mGENRE/FSD paper IDs; BGE-M3 benchmark claims on our corpus; exact GLEIF API limits; current scraping case law; per-feed `⚠` paths (several catalog entries are best-effort and may 403/404 — the refresh reports each as an explicit error).
