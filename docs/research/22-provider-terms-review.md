# Research 22 — G1 provider-terms review: prices and UCITS holdings (F34/F35)

**Reviewed:** 2026-10-07. **Status:** G1 terms review recorded for **private,
local research use only**. No provider is approved for scheduled collection,
redistribution or commercial use.

## Scope

This note records a **G1 (access and rights)** review of the providers behind the
price and UCITS-holdings data that F34 (open market prices) and F35 (European /
UCITS fund holdings) may use. It covers four sources:

1. **Yahoo Finance chart JSON** (`query1.finance.yahoo.com`) — F34 price provider.
2. **Stooq CSV** (`stooq.com/q/d/l/`) — F34 price provider.
3. **OpenFIGI mapping API** (`api.openfigi.com/v3/mapping`) — instrument symbol /
   identifier mapping used to bridge a holding's ISIN/CUSIP/FIGI/ticker to a
   priced symbol for F34 and F35.
4. **User-supplied CSV** — the operator's own data (prices or fund holdings), with
   no third-party rights attached.

Each provider is reviewed against the same questions: official endpoint, access
method, rate limits, and an explicit stance for **storage / display /
redistribution**, plus a decision for **private, local research use only**.

This is a documentation review, not a license. Provider terms change and must be
re-checked before any scheduling or commercial use. Where a provider publishes no
explicit API license, this review defaults to the **most conservative** reading.

## Provider reviews

### 1. Yahoo Finance chart JSON

- **Endpoint:** `https://query1.finance.yahoo.com/v8/finance/chart/<symbol>`
  (the code builds `?range=&interval=`; see `observatory/sources/prices.py`).
- **Access method:** HTTP GET of undocumented chart JSON, no API key. This is not
  a supported public API and it has no published developer license.
- **Rate limits:** none published. The endpoint is aggressively throttled in
  practice and may return `429`/`5xx`; the client already retries with backoff.
- **Storage:** local daily bars are stored with a content hash for private
  research. Not an approved archival source.
- **Display:** only inside the operator's own local research output, with
  attribution; prices are descriptive and never advice.
- **Redistribution:** **not allowed.** Yahoo's terms restrict automated access and
  redistribution of its content; underlying exchange data may carry further
  restrictions.
- **Private, local use:** permitted only as an at-own-risk, personal,
  non-commercial research convenience; the operator accepts the terms risk.
- **G1 decision:** **not satisfied for scheduling or redistribution.** Tolerated
  for private/local research only; re-check Yahoo's terms before any schedule or
  external use. Prefer the operator's own data where possible.

### 2. Stooq CSV

- **Endpoint:** `https://stooq.com/q/d/l/?s=<symbol>&i=d` (daily CSV download).
- **Access method:** HTTP GET of a CSV export, no API key.
- **Rate limits:** none published. The download endpoint is intended for
  interactive, low-volume use; keep requests minimal and sequential.
- **Storage:** local daily bars for private research, with a content hash.
- **Display:** local research output only, with attribution to Stooq.
- **Redistribution:** **not allowed without review.** Stooq's site terms do not
  grant redistribution of the data; it also aggregates exchange data that may
  carry its own conditions.
- **Private, local use:** acceptable for personal, non-commercial research at low
  volume; no bulk or automated harvesting.
- **G1 decision:** **not satisfied for scheduling or redistribution.** Private
  local research only; re-check Stooq's terms before any schedule or external use.

### 3. OpenFIGI mapping API

- **Endpoint:** `https://api.openfigi.com/v3/mapping` (POST mapping jobs).
- **Access method:** HTTP POST JSON, optional free API key. The FIGI itself is a
  public, open standard (Bloomberg dedicated FIGI to the public domain), free to
  use and reproduce.
- **Rate limits:** documented and lower without a key; a free key raises the
  limit. Exact limits are published at OpenFIGI and must be re-read; the client
  should stay well under them and batch mapping jobs.
- **Storage:** store mapping results used for local instrument resolution with
  their provenance. FIGI is public; identifiers returned from third parties may
  be restricted.
- **Display:** local research output only, with attribution.
- **Redistribution:** the **FIGI** may be redistributed as public data, but
  **third-party identifiers** returned by the service (e.g. proprietary
  CUSIP/ISIN crosswalks) are **not** to be redistributed; review the OpenFIGI
  terms of service first.
- **Private, local use:** the intended use here; a mapping aid, not a verified
  owner or a filing fact.
- **G1 decision:** **satisfied for private/local mapping use** under the OpenFIGI
  terms, with no redistribution of restricted third-party identifiers. Re-check
  the terms and limits before any automated or higher-volume use.

### 4. User-supplied CSV

- **Endpoint / access:** none; the operator imports a local file
  (`prices-refresh --source local --file …` for F34,
  `fund-holdings-import --file …` for F35).
- **Access method:** local file read; no network, no key.
- **Rate limits:** not applicable.
- **Storage:** stays local; the operator's own data.
- **Display / redistribution:** governed by the operator's own rights, not by a
  provider. The operator must not embed third-party licensed content in the file.
- **Private, local use:** the clean path; no third-party rights issue.
- **G1 decision:** **satisfied** — the operator's own data, provided the operator
  holds the rights to it and keeps third-party licensed content out.

## Overall conclusion

- **F34 (open prices):** the only redistribution-safe input is **user-supplied**
  data. Yahoo Finance chart JSON and Stooq CSV are **tolerated for private, local
  research only**; prices must **not** be redistributed, and neither provider is
  approved for scheduled or commercial collection. **G1 is recorded for private
  use only**, so F34 stays `research` with all gates open; no schedule is enabled.
- **F35 (UCITS holdings):** user-supplied schedules are the operator's own and are
  supported locally. Provider holdings feeds remain **not enabled** and their
  storage/display/redistribution terms must be reviewed before any adapter is
  turned on. The same OpenFIGI mapping stance applies to ISIN/CUSIP → symbol
  lookups. F35 stays `research`; no provider fetch and no schedule.
- **Re-check discipline:** provider terms, endpoints and rate limits change. This
  review must be re-run before any scheduling decision, any move beyond private
  local research, or any commercial or third-party use. It grants no rights and
  does not instruct redistribution of any data.

## Next steps

1. Re-verify each provider's current terms and limits immediately before a
   scheduling decision (see [open prices and risk](20-open-prices-and-risk.md)).
2. Keep user-supplied data as the default path while provider rights stay open.
3. Record any future G1 decision in the source-gate register before enabling a
   schedule.
