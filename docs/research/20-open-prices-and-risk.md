# Research 20 — Open market prices for descriptive risk (research source F34)

**Reviewed:** 2026-10-06. **Status:** research source registered; open and
user-supplied daily prices are supported; no schedule and all gates open.

## Why

The tool held evidence and exposure but had **no prices**, so it could not show
risk or validate any forecasting. F34 adds a small, gated price layer used for
**descriptive** metrics only.

## What is implemented

- A local **daily-close store** (`price_bar`: source, symbol, optional instrument,
  date, open/high/low/close/volume, content hash).
- `observatory/sources/prices.py`: pluggable providers — **Yahoo Finance** (open
  chart JSON, no key, default) and **Stooq** (open CSV; may require JavaScript in
  some networks) plus **user-supplied CSV** (local) — with `parse_daily_csv` /
  `parse_yahoo_json`, `import_prices` (preview/execute) and `price_series`.
- `observatory/risk.py`: returns, volatility (annualized), max drawdown, Sharpe
  (reusing the evaluation harness) and optional **beta/correlation** vs a
  benchmark; `portfolio_risk(holdings)` aligns dates across symbols and computes
  portfolio metrics with an explicit **coverage ratio**, **missing** symbols and
  an **excluded** list (a thin or misaligned series is dropped, not fatal). A
  holding may carry a `symbol`/`ticker` or an `isin`/`cusip` resolved through its
  stored mapping. The result also carries per-symbol **price provenance**
  (`providers`, `observations`), a `price_sources` list and a `method` note
  (stored closes are kept as returned; no distribution-adjustment policy is
  recorded).
- Commands `prices-refresh --symbol [--source stooq|local --file …]` and
  `risk --holdings … [--benchmark]`; MCP tool `get_portfolio_risk`.

## Rights and limits

- Data rights are **per provider** and are not granted by the code license. An
  **open** endpoint (Yahoo chart / Stooq CSV) is used for private/local research;
  do not redistribute prices without review. **User-supplied** files are the
  operator's own.
- Metrics are **descriptive** arithmetic, not advice, and there is **no forecast**:
  symbols are provider-specific and coverage is never implied.

## Next steps

1. Review G1 provider terms before any scheduled price collection.
2. Map ISIN/CUSIP → symbol to price reported fund holdings.
3. Optional price-aware evaluation once coverage and rights are settled.
