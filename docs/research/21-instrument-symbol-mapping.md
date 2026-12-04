# Research 21 — Instrument identifiers to market-price symbols (research source F34)

**Reviewed:** 2026-10-07. **Status:** research source F34 extension; identifier-to-symbol
mappings and OpenFIGI lookup are supported locally; no schedule and all gates open.

## Why

A reported holding carries an **ISIN**, **CUSIP** or **ticker**, but a price
provider wants its **own symbol** (for example a Yahoo or Stooq key). Without a
mapping the F34 price layer cannot price a reported holding. This adds a small,
explicit mapping step; it is plumbing between an identifier and a provider key,
not an identity and not a filing fact.

## What is implemented

- A local mapping table `instrument_symbol` (scheme, identifier, symbol, provider,
  source, updated_at) with a `(scheme, identifier, provider)` primary key.
- `observatory/sources/symbols.py`: `map_symbol` (preview by default; upsert on
  `execute`), `resolve_symbol` (first stored mapping, upper-normalized),
  `list_symbols`, and `lookup_openfigi` against the OpenFIGI `/v3/mapping`
  endpoint (optional `OPENFIGI_API_KEY`), plus `resolve_or_store` which prefers a
  stored mapping and otherwise proposes the top OpenFIGI ticker.
- Commands `symbol-map --identifier … --symbol … [--scheme ISIN --provider yahoo
  --execute]`, `symbol-lookup --identifier … [--scheme ISIN]` and `symbol-resolve
  --identifier … [--scheme ISIN]`. Everything is read-only except
  `symbol-map --execute`.
- `portfolio_analysis` resolves **stored** mappings for holdings that carry an
  ISIN/CUSIP but no explicit symbol/ticker (offline, no network lookup), so the
  descriptive risk section can price them.

## Rights and limits

- A symbol is a **provider key**, not an identity: two providers may use different
  symbols for the same security, and a mapping never overrides the identifier the
  holder wrote down. OpenFIGI is a third-party service with its own terms; the API
  key is read from the environment and never stored in Git.
- The mapping fetches no prices, redistributes nothing and places no order. It does
  not activate F34, does not schedule collection and does not change any gate.

## Next steps

1. Review F34 provider terms (G1) before any scheduled price collection.
2. Feed resolved symbols into the price layer to price reported fund holdings.
3. Track coverage: report matched versus unmatched holdings and never imply full
   symbol coverage.
