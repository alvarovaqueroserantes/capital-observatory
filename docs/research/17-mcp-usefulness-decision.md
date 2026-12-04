# Research 17 — Read-only MCP usefulness decision (2026-10-06)

**Reviewed:** 2026-10-06. **Status:** decided and implemented (read-only surface only).

## Context

A live ChatGPT test against the private Capital Observatory app exposed three
weaknesses that made the tool look decorative rather than useful:

1. `get_evidence_opinion` returned `"insufficient evidence"` with an empty
   `findings` list and `evidence_ref_ids` that were only `status:<source>`. It did
   not use the supplied holdings, and a first call failed because `holdings_json`
   accepted only a JSON **string**, while the model passed an **array**.
2. The multilingual news/community layer (about 72 feeds plus topic Google News,
   15 languages, embedded leads) was invisible: no MCP tool could search it.
   `search_documents` only searches captured SEC originals.
3. `get_source_status` reported `ok`/`enabled` for a source that had never run,
   so a never-run feed could be read as covered.

## Decision

Extend the **read-only** MCP surface and make the analysis real, while keeping
the runtime deterministic (no free-running agent swarm):

- **Instrument resolution** (`resolve_instrument`): resolve a holder's
  ISIN/CUSIP/FIGI/ticker/CIK/LEI/CNPJ/name to a locally captured entity and
  report the captured evidence (SEC filing versions and linked community leads).
  Unmatched identifiers stay explicit; a match is not a filing fact; registered
  funds (for example UCITS) have no SEC look-through.
- **Evidence-backed opinion** (`get_evidence_opinion` v2): accept holdings as a
  JSON string **or** an array of objects (including `value_<currency>` amounts),
  resolve each holding, emit a finding per matched holding with **real**
  evidence ids, and list unmatched holdings explicitly.
- **Cited lead search** (`search_leads`): BM25, cross-lingual semantic (when the
  multilingual embedder is configured and leads are embedded) or hybrid (RRF)
  ranking over captured discovery leads, filtered by language, region and time.
  A lead is a pointer for verification, never a fact.
- **Portfolio overlap** (`get_portfolio_overlap`): descriptive issuer-level
  overlap between supplied holdings and up to five captured 13F managers.
- **Truthful health**: `get_source_status` derives a health label of `ok`,
  `running`, `failed`, `unverified` or `never_run`, so a never-run source is not
  read as covered or as no activity.

The surface stays bounded, paginated where relevant, and read-only. The
collector exposes matching internal GET routes (`/analysis/resolve`,
`/analysis/leads`, `/analysis/overlap`); no route writes state, collects data,
places orders or issues recommendations.

## Why not an agent swarm

Determinism, cost, reproducibility and prompt-injection safety. A model may
narrate over computed numbers; it may not compute them. Multi-role agent designs
remain an **offline** experiment to be adopted only if a fixed evaluation set
shows better citation accuracy or abstention. This follows research 04's
"controlled analysis workflow".

## Non-goals and next gates

- **UCITS look-through needs user-supplied data.** The holder's registered funds
  have no SEC filing. US-registered funds are covered by SEC **N-PORT**
  (`get_fund_exposure` by CIK, reusing the SEC rights); a European/UCITS fund is
  covered only from a stored **user-supplied** schedule imported with
  `fund-holdings-import` (source F35) and read by `get_fund_exposure` by ISIN. A
  provider/paid UCITS feed remains a separate G1 rights review and is not enabled.
- **Registered-fund prices depend on a provider symbol search.** `resolve_symbol`
  searches the price provider (Yahoo) by ISIN and returns the provider-servable
  symbol (for example `0P…F`) ahead of the OpenFIGI fund ticker, so price-based
  `risk` can run for a UCITS class. Some share classes still have thin or one-bar
  history and stay "not covered" — never a substitute number.
- **No write, no broker, no order, no personalized advice** beyond the owner's
  private, personal use, with evidence and limitations attached.

## Consequences

- The MCP advertises seventeen bounded read-only tools (thirteen at the time of
  this decision, plus `get_fund_exposure` for N-PORT fund look-through,
  `get_portfolio_analysis` combining look-through and manager overlap,
  `get_portfolio_risk` for descriptive risk metrics, and `resolve_symbol` for
  price-symbol resolution); the tool-contract test and
  the operations document were updated in the same change.
- `tests/test_instruments.py` and `tests/test_lead_search.py` were added; the
  suite passes (472 tests at the time of writing).
- **2026-10-07 follow-up:** an end-user ChatGPT test over a real UCITS portfolio
  (five funds) confirmed the connector stayed truthful — it resolved none of the
  five ISINs to a captured entity, invented no numbers, and refused to fabricate
  risk — but added little because nothing was loaded. The fix was data plus one
  new read tool, not new claims: (a) `resolve_symbol` resolves an ISIN/CUSIP/
  ticker/name to a stored mapping or an OpenFIGI candidate (a proposed symbol is
  a provider key to verify, not a validated feed); (b) four of the five funds'
  dated holdings were imported as user-supplied F35 schedules, so
  `get_fund_exposure` by ISIN now returns real look-through for them; (c) a price
  probe showed OpenFIGI resolves all five to fund tickers the open-price provider
  returns HTTP 404 for, so `risk` stays "not covered" for them (expected for
  non-listed share classes). A follow-up extended `resolve_symbol` with a Yahoo
  provider search, so those ISINs resolve to the servable `0P…F` symbol; prices
  then load for four of the five (the Fidelity class keeps only a one-bar series)
  and `get_portfolio_risk` returns real descriptive metrics. A further follow-up
  made the combined `get_portfolio_analysis` look through holdings supplied by
  ISIN (loading their stored F35 schedules, so `coverage_ratio` reflects real
  look-through and an unscheduled fund is `uncovered`), and made
  `get_portfolio_risk` tolerate a thin or misaligned series by excluding it and
  listing it under `excluded` — one bad symbol no longer fails the whole
  calculation. A further step canonicalized investment-country labels (ISO-2
  codes and name variants such as `US` and `United States` merge into one
  bucket), let the standalone `get_portfolio_risk` resolve an `isin`/`cusip`
  holding through its stored F34 mapping (an unmapped one is skipped into
  `missing` while its weight still counts in the coverage denominator), and
  corrected the F35 exposure scope text so a stored UCITS schedule no longer
  claims an N-PORT filing. The risk result now also carries per-symbol price
  provenance (`providers`, `observations`), a `price_sources` list and a `method`
  note; and AXA Court Terme's dated composition was loaded as an F35 schedule
  (from the manager's money-market-fund Art. 36 report), so all five funds in the
  test portfolio now have some look-through. The combined analysis now delegates
  its risk metrics to the same `portfolio_risk` path, so its embedded `missing`,
  `coverage_ratio` and provenance match a direct `get_portfolio_risk` call (the
  result also reports benchmark provenance).
- The next high-value gated work is N-PORT ingestion for fund look-through, then
  a fund-aware exposure view; both require their own access/rights and field
  gates before activation.
