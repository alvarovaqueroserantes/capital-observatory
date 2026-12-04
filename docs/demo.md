# A five-minute tour

Everything below is **read-only** and **cited**. The numbers come from a local
collector; the exact ones depend on what your sources have captured. Nothing here
is investment advice.

Start the stack (`make init`), then run the CLI inside the collector:

```bash
docker compose --env-file .env -f infra/compose.yaml exec -T collector \
  python -m observatory.cli <command>
```

## 1. What is covered (and what is not)

`status` reports each source's state and a truthful health label (a source that
never ran says `never_run`, not `ok`):

| Source | State | Health |
|--------|-------|--------|
| F01 SEC 13F | enabled | ok |
| F02 SEC insiders | enabled | ok |
| F33 SEC N-PORT funds | enabled | ok |
| F32 community/news | enabled | never_run |
| F05/F06/F07 political | research | never_run |
| F18/F19/F28 registers/identity | research | never_run |

## 2. Resolve an instrument

`resolve-instruments CIK:1067983` → it maps the identifier to a captured entity
and shows the evidence behind it:

```json
{"label": "1067983", "entity_name": "BERKSHIRE HATHAWAY INC",
 "match_type": "identifier:CIK", "filings": 320,
 "latest_accession": "0001728451-26-000004"}
```

## 3. A point-in-time manager trend

`manager-trend 1067983` — a 13F is a **snapshot**, so changes are reported as
reported-holdings deltas, never trades:

```json
{"cik": "1067983", "periods": 6, "latest_period": "2026-06-30",
 "positions": 29, "effective_n": 8.56,
 "new": 1, "exited": 1, "increased": 27, "decreased": 1}
```

## 4. Fund look-through (US funds)

`fund-exposure --cik 1100663 --top 3` reads the fund's latest N-PORT schedule
(here from **captured** evidence) and opens up the underlying exposure:

```json
{"data_source": "captured", "holdings_count": 231,
 "top_issuers": [["BLACKROCK CASH FUNDS TREASURY SL AGENCY SHARES", 0.2004],
                 ["BlackRock Funds III", 0.033], ["ABBVIE INC", 0.0151]],
 "countries": [["US", 0.859], ["CA", 0.059], ["IE", 0.021]]}
```

> UCITS funds (common in Europe) are **not** in EDGAR and are reported as
> uncovered instead of guessed.

## 5. Global news as cited leads

`search-leads oil --limit 2` returns *leads* for verification — a headline, its
source, language and region, never a fact:

```json
[{"source_id": "RSS_STRAITSTIMES", "language": "en", "region": "SG",
  "title": "Mid-East oil exports exceeded pre-Iran war levels: Kpler data"},
 {"source_id": "RSS_GUARDIAN_BUSINESS", "language": "en", "region": "UK",
  "title": "Iran's oil minister resigns as country's economic crisis worsens"}]
```

## 6. An evidence-bound opinion on a portfolio

Pass your holdings; each matched position cites **real** evidence ids, and the
uncovered ones are listed explicitly:

```json
{"stance": "limited alignment with the disclosed snapshot", "confidence": 0.4,
 "findings": [
   "Latest captured 13F for CIK 1067983 is 2026-06-30 with 29 positions and effective-N 8.5604.",
   "Versus the prior snapshot: 1 new, 1 exited, 27 increased, 1 decreased."],
 "refs": ["entity:202", "filing:0001728451-26-000004",
          "portfolio:overlap", "status:F01"]}
```

## 7. From your assistant

The same tools are exposed read-only over MCP (17 tools, e.g. `search_filing_evidence`,
`get_manager_trend`, `resolve_instrument`, `search_leads`, `get_fund_exposure`,
`get_evidence_opinion`). Connect any MCP client via **stdio**
(`scripts/mcp-stdio.sh` / `.ps1`) or **loopback HTTP** (`make mcp-http` →
`http://127.0.0.1:8811/mcp`). See [operations](operations.md).

## Honest limits

- A 13F is a quarterly, long-only snapshot filed up to 45 days later — not a trade.
- N-PORT look-through is a period-end snapshot and only as complete as the fund's
  own filing; US-registered funds only.
- A community/news lead is a pointer for verification, never a fact.
- There is no price or return model and no performance claim; the MCP cannot
  collect data, place orders, or reach a brokerage.
