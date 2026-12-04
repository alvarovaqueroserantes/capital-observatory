<p align="center"><img src="assets/icon-256.png" width="96" height="96" alt="Capital Observatory icon"></p>

# Capital Observatory

**An evidence-first observatory for publicly disclosed capital.** It ingests
official filings (SEC 13F, insider forms, N-PORT fund holdings), links global
news and community discussion as *leads*, and answers questions **with citations**
— separating the economic date from the date the public could have known, and
saying "not covered" instead of guessing.

![tests]()
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

> Not investment advice and not a trading system. Read-only: it never places
> orders and never connects to a brokerage.

## Why this exists

Most "market data" tools give you a number without provenance. This project is
built the other way around: every claim links back to an **original document**
with its SHA-256, its filing and availability times, its corrections, and the
review state of the evidence behind it. It is designed to be honest — a source
that failed is shown as failed, a 13F holding is a **snapshot, not a trade**, and
a fund with no SEC filing is reported as **not covered**.

## Features

- **Temporal evidence core** (PostgreSQL): documents, versions, observations,
  entities, events and claims, with `as-of` queries and no future leakage.
- **SEC collection**: 13F holdings and Forms 3/4/5 insiders (daily refresh),
  plus **N-PORT / N-PORT-P** fund schedules for **fund look-through**.
- **Global multilingual knowledge**: ~70 curated feeds + topic-based Google News
  across 15 languages, de-duplicated by origin, entity-linked (CIK/LEI/CNPJ) and
  searchable by keyword and cross-lingual semantics.
- **Analysis**: point-in-time 13F trends, concentration and overlap, an entity
  graph, an **evidence-bound opinion**, **instrument resolution**, **portfolio
  overlap** against disclosed managers and **fund exposure** look-through.
- **Read-only MCP**: 17 bounded tools any MCP-capable assistant can call.
- **Governance by design**: six per-source gates (access/rights, field quality,
  temporal replay, identity, output, cost), a human review queue, and no
  state-changing or order-executing tool.

## Sources

| ID | Source | State |
|----|--------|-------|
| F01 | SEC Form 13F holdings | enabled (research pilot) |
| F02 | SEC Forms 3/4/5 (insiders) | enabled (research pilot) |
| F33 | SEC N-PORT / N-PORT-P fund holdings | enabled (research) |
| F34 | Open market prices (daily close; Stooq/user CSV) | research |
| F35 | European / UCITS fund holdings (user-supplied) | research |
| F32 | Community & global news discovery | enabled |
| F18/F19/F28 | Korea OpenDART / Brazil CVM / GLEIF identity | research |
| F05/F06/F07 | US political disclosures | local/metadata only (never served via MCP) |

## Quick start

Prerequisites: **Docker Desktop** (or Podman with Compose v2) and, for the helper
scripts, **PowerShell 7+**. Python 3.11+ is only needed for local development.

```bash
# 1. Get the code
git clone 
cd capital-observatory

# 2. Create a private .env with generated secrets (PowerShell 7)
pwsh -File scripts/Initialize-Local.ps1 -Start
```

`Initialize-Local.ps1` writes a private `.env` (Postgres password + collector
token), restricts it to your user, and starts the stack. On **macOS/Linux** use
the shell bootstrap instead (or `make init`):

```bash
./scripts/initialize-local.sh -s
```

You can also do it by hand:

```bash
printf 'POSTGRES_PASSWORD=%s\nCOLLECTOR_TOKEN=%s\nSEC_USER_AGENT=\n' \
  "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > .env
docker compose --env-file .env -f infra/compose.yaml up -d --build
```

Set a real `SEC_USER_AGENT` (your name and contact email) in `.env` before SEC
collection — the SEC requires an identifiable client.

Check it is running:

```bash
docker compose --env-file .env -f infra/compose.yaml ps
docker compose --env-file .env -f infra/compose.yaml exec -T collector \
  python -m observatory.cli status
```

The database migrates automatically when the collector starts.

## Install options

- **From source (default)** — the Quick start above (`make init`).
- **Prebuilt container image** — published to
  `ghcr.io/alvarovaqueroserantes/capital-observatory` on every push to `main` and on version
  tags (`vX.Y.Z`; also `sha-…`). The image is the collector/MCP application;
  PostgreSQL and the Compose file still provide the rest of the stack.
- **Python package** — `pip install capital-observatory` (built and published on
  release; see the `publish python package` workflow) installs the
  `capital-observatory` CLI for use against a running database.

## Use it

- **CLI** (inside the collector container):
  ```bash
  docker compose --env-file .env -f infra/compose.yaml exec -T collector \
    python -m observatory.cli --help
  ```
  Examples: `refresh --since-days 7`, `manager-trend 1067983`,
  `fund-search Vanguard`, `nport-fund --cik 1100663 --latest`,
  `fund-exposure --cik 1100663`, `resolve-instruments CIK:1067983`.
- **MCP**: the `observatory_mcp` service exposes the read-only tools. Two generic
  ways to connect an assistant (no tunnel required):

  - **stdio** — any client that spawns a command (for example Claude Desktop):
    point it at `./scripts/mcp-stdio.sh` (macOS/Linux) or
    `scripts\mcp-stdio.ps1` (Windows), with the stack running.
  - **HTTP (loopback)** — run `make mcp-http` to publish the MCP at
    `http://127.0.0.1:8811/mcp` (streamable HTTP, **loopback only**); close it
    with `make mcp-http-down`.

  For the hosted ChatGPT app, see the OpenAI Secure MCP Tunnel setup in
  [docs/operations.md](docs/operations.md).

## Architecture

```
SEC / EDGAR, feeds, community APIs
        │  (collectors, gated per source)
        ▼
PostgreSQL evidence core  ←→  original-document store (SHA-256)
        │
        ▼
collector HTTP API (internal)  ──►  observatory_mcp (read-only MCP)  ──►  assistant
        ▲
Windmill / scheduled tasks (refresh, embeddings, identity, N-PORT)
```

## Tests

```bash
pip install -e ".[test]"
pytest -q
```

## Documentation

- [A five-minute tour](docs/demo.md) — what a session actually looks like
- [Results presentation (HTML)](presentation.html) — open in a browser (self-contained)
- [Project context and boundaries](docs/project-context.md)
- [Proposed architecture](docs/research/04-proposed-architecture.md)
- [Global source families](docs/research/02-global-capital-sources.md)
- [Roadmap and acceptance gates](docs/roadmap.md)
- [Local operations](docs/operations.md)
- [Data and source licensing](docs/data-and-licensing.md)

## Scope and limitations (honest)

- **Evidence, not signals.** Forecasting is bounded and a learned model does
  **not** beat persistence on the pilot (and says so). There is no return model.
- **US-registered funds only** for N-PORT look-through; **UCITS** funds are not
  covered by EDGAR and are reported as uncovered.
- Political-disclosure contents are local-only by design and are never returned
  through the MCP.
- Data licensing and source terms are **per source** and must be reviewed before
  redistribution. This repository contains **no third-party code**; research
  links do not incorporate upstream code or data.

## Contributing

Issues and pull requests are welcome. Keep changes source-linked, add tests, and
never paste credentials or personal data into the repository.

## License

[MIT](LICENSE) for this project's code. Upstream projects and original-source
data keep their own terms.
