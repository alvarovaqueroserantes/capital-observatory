# Research 18 — SEC N-PORT fund look-through (research source F33)

**Reviewed:** 2026-10-06. **Status:** research source registered; parser and
read-only preview implemented; no collection, no schedule, all gates open.

## What N-PORT is

Registered US investment companies file **Form N-PORT** with the SEC each fiscal
quarter. The **public** portion (**N-PORT-P**) discloses the fund's portfolio
schedule at a period end (issuer name, CUSIP/ISIN, balance, value, percentage,
asset category, investment country). The monthly non-public reports omit the
schedule. Funds file with a delay, so a filing describes a **period end**, not
the filing date and not a live position: it is a holdings snapshot, never a
transaction, and a missing line is not proof of a sale.

## What it buys us

Fund **look-through**: mapping a holder's fund position to its underlying
issuers so the observatory can show real exposure (country, sector, top
holdings) and compute issuer-level overlap with disclosed managers. This is the
missing half of portfolio analysis for **US-registered funds** (many US ETFs and
mutual funds).

## Limits and non-goals

- **US-registered funds only.** The owner's UCITS funds (for example a Vanguard
  IE index fund, a Fidelity SICAV, an iShares IE ETF, AXA Court Terme) are not
  in EDGAR; their look-through needs provider or paid data and a separate rights
  review. Those holdings stay explicitly uncovered.
- A lookup is by fund/series identity (series ID, class ID, or the fund's
  CUSIP/ISIN), which must be resolved before a user position can be linked.
- No recommendation, no order, no broker. The output is descriptive exposure.

## Rights and access (G1)

SEC EDGAR filings are US government public records; storing the original XML
with its SHA-256 and URL and displaying it with attribution is permitted. Access
follows the SEC fair-access limits and the declared `SEC_USER_AGENT`, exactly as
the F01/F02 collectors.

## Implemented (this change)

- Migration `1300_source_nport.sql` registers **F33** as `research` with the
  official route, rights notes, cadence, and all six gates open.
- `observatory/sources/nport.py`: a defensive XML parser (`parse_nport`), an
  aggregate summarizer (`summarize_nport`), a submissions-based discovery
  (`recent_nport_filings`) and a bounded `fetch_and_parse` through the SEC
  reader.
- Commands `nport-filings` (list a fund's N-PORT filings), `nport-preview`
  (fetch and summarize one official N-PORT XML) and `nport-fund` (resolve a
  fund's schedule by CIK; with `--latest`, fetch and summarize the latest public
  filing). All are **read-only** and write nothing.
- Discovery by fund CIK: `recent_nport_filings` (submissions), `nport_index_files`
  and `resolve_schedule_url` (the filing's EDGAR index → the holdings XML), and
  `latest_fund_schedule` (resolve + parse), all bounded and using safe file names.
- Deep history: discovery reads the SEC archived submissions **shards**
  (`filings.files`) in addition to the recent array, so `collect_fund` and
  `nport-refresh` see filings beyond the most recent window (mirrors
  `sec.company_filings`), with bounded dates and the incremental skip.
- Name/term resolution: `search_fund_ciks` (and the `fund-search` command) uses
  the official EDGAR full-text search (`forms=NPORT-P`) to return **candidate
  fund CIKs** that mention a name, so the operator can pick the fund CIK and then
  run `nport-fund`. It is a discovery aid, not a verified name-to-series mapping.
- Exposure view: `observatory/exposure.py` turns a parsed schedule into issuer,
  country and asset-category weights (`look_through`) and combines direct
  positions with fund look-through into one view (`portfolio_exposure`); the
  `fund-exposure --cik` command fetches the latest schedule and reports the
  look-through (read-only). Uncovered funds are listed with a reason.
- Manager overlap: `portfolio_issuer_weights` and `manager_overlap` compute the
  **issuer-level overlap** between the look-through portfolio and captured 13F
  managers; the `fund-overlap --holdings --managers` command loads the funds
  referenced by the file and reports per-manager overlap (read-only).
- Gate evidence: `observatory/sources/nport_gates.py` and the `nport-gate-check`
  command **measure** G2 (field quality: required fields, identifier presence,
  non-negative values, pct-sum consistency), G3 (report period present and filing
  delayed from it) and G4 (series/class IDs, holding identifier rate) over a set
  of funds. They produce evidence only and never mark a gate passed.
- Storage and collection: `store_schedule` and `collect_fund` (command
  `nport-collect --cik [--execute]`) store a fund's N-PORT XML as an unreviewed
  **F33 document plus `fund_header`/`holding_record` observations**;
  `captured_fund_schedule` and `fund-exposure --cik` (with captured data) read
  them back, so look-through can run over stored, cited, replayable evidence
  instead of only a live fetch. The MCP `get_fund_exposure` **prefers captured
  evidence** and falls back to a live fetch when nothing is stored.
- Watchlist and scheduled collection: a local `source_watchlist`
  (`nport-watch-add` / `nport-watch-remove` / `nport-watch-list`) records fund
  CIKs to collect, and `nport-refresh [--execute] [--since-days N]` collects every
  watched fund over a bounded recent window. The watchlist **never activates a
  source**, and an empty watchlist collects nothing. On 2026-10-06 the operator
  approved a full US list: **139 fund trusts** are on the watchlist, and a
  config-driven deep collection reached **10,746 F33 documents / ~3.9M
  observations across 140 trusts** (DB ~3.75 GB, originals ~4.8 GB). Large trusts
  exceed the old safety caps, so the SEC response cap is 50 MB and the holdings
  cap is 20,000; collection is **incremental** (already-stored filings are
  skipped) and the depth is set with `nport-config`.

## Gates before activation

- **G1 access/rights:** confirm public filing use and fair-access behavior.
- **G2 field quality:** stratified sample against official N-PORT XMLs across
  fund types (equity, bond, derivatives, money market).
- **G3 temporal replay:** report period, filing delay and amendments; an as-of
  query must not see a later filing.
- **G4 identity:** series/class IDs and CUSIP/ISIN joins; do not confuse fund,
  series, class and issuer.
- **G5 output:** label a snapshot as a snapshot; never call a missing line a sale.
- **G6 cost:** local parse/storage only.

## Gate register (2026-10-06)

G1–G6 were recorded as **pass** (reviewer: the operator) against a first stratified
`nport-gate-report` sample (equity, bond, derivative, ABS-MBS and target-date
funds), which derives `ready_for_activation: true`. The source still remains
**`research`**: no collection, no schedule and **no activation**; a pass decision
does not change `state` and does not certify coverage. Revisions are made by
recording new decisions with the evidence that changed.

Activated (2026-10-06): F33 `state` is now `enabled` for **manual, bounded**
collection (`nport-collect --execute`). There is **no schedule or watchlist**
yet, so nothing is collected automatically and coverage is not certified.

## Next steps (each gated)
1. **Done:** discovery by fund CIK → filing list → resolve the schedule XML in
   the EDGAR index → parse it (bounded). Remaining: stratified G2 field samples.
2. **Partially done:** `fund-search` resolves a name/term to **candidate fund
   CIKs** via EDGAR full-text search (`NPORT-P`). A verified name/series/class
   mapping and a fund CUSIP/ISIN → series resolver remain open: EDGAR does not
   map a fund's own CUSIP, so that path needs issuer/provider data.
3. **Done:** fund-aware exposure (`look_through`, `portfolio_exposure`,
   `fund-exposure`) **and issuer-level overlap with 13F managers**
   (`manager_overlap`, `fund-overlap`) using the same look-through.
4. **Evidence tooling done; decisions open:** `nport-gate-check` measures G2/G3/G4
   over a sample. Remaining before activation: run it across a stratified sample
   (equity, bond, derivatives, money market), record the human G1–G6 decisions in
   the gate register, and settle G4 fund/series/class identity joins.
