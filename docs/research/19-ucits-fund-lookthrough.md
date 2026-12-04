# Research 19 — UCITS / European fund look-through (research source F35)

**Reviewed:** 2026-10-06. **Status:** research source registered; **user-supplied**
holdings supported locally; provider adapters not enabled; all gates open.

## Why a separate source

European funds (UCITS) are **not** filed in EDGAR, so SEC N-PORT (F33) cannot look
them through. Covering a European portfolio therefore needs a different data path:
provider or **user-supplied** holdings. F35 keeps that boundary explicit and gated.

## What is implemented

- A local **fund-holdings store** (`fund_holdings`: scheme, identifier, source,
  as_of date, fund name, normalized holdings, content hash).
- `observatory/sources/ucits.py` normalizes a flexible holdings record to the
  **same shape as an N-PORT parse** (`fund` + `holdings` + `holdings_count`), so
  the exposure engine (`look_through`, `portfolio_exposure`, `portfolio_analysis`)
  works unchanged.
- Commands: `fund-holdings-import --isin --file [--name --as-of --execute]`
  (preview by default) and `fund-exposure --isin <ISIN>`.
- MCP `get_fund_exposure` accepts **`cik` (SEC N-PORT)** or **`isin` (stored F35
  holdings)** — exactly one.

## Rights and gates (G1 is the real gate)

- **User-supplied** data is the operator's own: no rights issue, supported today.
- **Provider** holdings (fund factsheets/CSV or aggregators) carry their own terms;
  storage/display/redistribution must be reviewed before any adapter is enabled.
  So F35 stays `research`: no provider fetch, no schedule, all six gates open.

## Limits

A stored schedule is a **snapshot at a date**, not a transaction, and only as
complete as its source. An unknown ISIN is reported as uncovered rather than
guessed. Identity uses the fund **ISIN**; instrument-level joins are not yet done.

## Next steps

1. Add provider adapters (per fund family) behind G1.
2. Version schedules by `as_of` and detect amendments.
3. Map ISIN → issuer identity to strengthen overlap with 13F managers.
