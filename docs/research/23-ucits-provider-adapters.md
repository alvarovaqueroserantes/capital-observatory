# Research 23 — UCITS holdings adapters and disabled provider catalog (F35)

**Reviewed:** 2026-10-07. **Status:** local normalization adapters implemented;
**no provider is enabled**; all six F35 gates remain open.

## Why provider adapters stay disabled

European / UCITS funds are not in EDGAR, so F35 looks them through from holdings
supplied locally. Two classes of input exist, and they are treated very
differently:

- **User-supplied files** are the operator's own data. There is no third-party
  rights issue, so they are supported today through `fund-holdings-import`.
- **Provider holdings feeds** (fund-family factsheet/CSV downloads, aggregators)
  carry their own access, storage, display and redistribution terms. Research 22
  ([provider-terms review](22-provider-terms-review.md)) records a **G1 review for
  private/local use only** and explicitly leaves provider holdings feeds **not
  enabled**: their storage/display/redistribution terms must be cleared per
  provider before any adapter runs. No provider is approved for scheduled
  collection, redistribution or commercial use.

This note does **not** grant rights, does **not** enable any provider, and does
**not** fetch anything. The provider catalog is a **disabled placeholder** so the
boundary is explicit in code: calling a provider import raises instead of
quietly doing a network read.

## What the local adapters do

`observatory/sources/ucits.py` exposes `ADAPTERS` and `available_adapters()`.
Every adapter takes a list of raw holdings records and returns normalized
holdings in the same shape as an N-PORT parse, so the exposure engine is
unchanged. Adapters fetch nothing.

| Adapter | Behaviour |
|---|---|
| `generic` (default) | The existing flexible normalization: it recognizes common aliases (`Name`, `ISIN`, `weight_pct`, `country`, `asset_class`, …). Default behaviour is identical to before. |
| `column_map` | Takes `column_map: dict[str, str]` mapping **source column name → canonical field** (`name`, `isin`, `cusip`, `weight`, `value`, `country`, `category`), renames each record (case/punctuation tolerant), then normalizes. The map is required; an unknown target field raises `UcitsError`. |
| `auto` | Detects common header names (for example `Security Name`, `Weight (%)`, `Market Value (USD)`) and applies the resulting column map; if no known header is found it falls back to `generic`. |

`import_fund_holdings(..., adapter="generic", column_map=None, ...)` normalizes
through the chosen adapter. A canonical `weight` becomes `pct_value` and a
canonical `value` becomes `value_usd` during normalization; a holding still needs
an identifier/name **and** a weight or value, exactly as before.

## How to add a provider adapter once a gate is recorded

1. **Record the gate first.** Clear G1 for that **specific** provider and record
   the decision in the source-gate register (see
   [provider-terms review](22-provider-terms-review.md) and
   [UCITS fund look-through](19-ucits-fund-lookthrough.md)). No adapter is turned
   on before its per-provider rights decision exists.
2. **Keep user-supplied as the default path** while provider rights stay open.
3. **Implement off-by-default.** Add the provider to `PROVIDER_CATALOG` with a
   real `status` and `note`, wire any parsing behind an explicit opt-in, and keep
   the download bounded, read-only and separate. Preserve source identifiers and
   do not convert a snapshot into a transaction.
4. **Update the catalog and the tests** in the same change so a disabled provider
   cannot be mistaken for an enabled one, and update `docs/roadmap.md` and this
   note when a previously proposed capability changes.
