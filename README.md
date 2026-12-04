# Capital Observatory

> Evidence-first observatory for publicly disclosed capital: ingests official filings and answers questions with citations and point-in-time correctness.

![domain](https://img.shields.io/badge/domain-Decision%20Intelligence-0A66C2)
![status](https://img.shields.io/badge/status-portfolio-555)
![license](https://img.shields.io/badge/license-see%20LICENSE-blue)

**Domain:** Decision Intelligence · Evidence systems  ·  **Topics:** `evidence` `sec-filings` `temporal-database` `decision-intelligence` `postgresql`

---

## 1. Problem

Market-data tools give numbers without provenance and silently mix what happened with when the public could have known it.

## 2. Approach

A temporal evidence core in PostgreSQL stores documents, versions, observations, entities and claims with as-of queries. SEC filings (13F, insider forms, N-PORT) are ingested as primary evidence; news and community posts are kept as *leads*. Answers cite originals and say 'not covered' instead of guessing.

## 3. Architecture

```mermaid
flowchart LR
  F[SEC filings 13F / Form 4 / N-PORT] --> I[Ingestion + SHA-256 hashing]
  N[News & community] --> Ld[Leads]
  I --> C[(Temporal evidence core: PostgreSQL)]
  Ld --> C
  C --> Q[As-of query layer]
  Q --> A[Cited answers / reports]
```

## 4. Key capabilities

- As-of queries with no look-ahead leakage
- Economic date vs availability date
- Corrections and evidence review states
- Explicit 'not covered' answers
- Windmill workflows for scheduled ingestion

## 5. Tech stack

Python 3.11 · PostgreSQL · Windmill · Docker

## 6. Quickstart

```bash
make up        # database and services
pip install -e .
make test
```

## 7. Project structure

| Path | Purpose |
|---|---|
| `observatory/` | Core package |
| `db/` | Schema |
| `windmill/` | Scheduled flows |
| `docs/` | Documentation |
| `tests/` | Tests |

## 8. Design decisions

- A 13F holding is a snapshot, not a trade.
- Failed sources are shown as failed, never hidden.

## 9. Status & data policy

Working prototype on public data. Not investment advice; read-only, never trades.

This repository is **data-agnostic**: it contains no client data, personal data, credentials or proprietary
datasets. Inputs are supplied by the user at runtime and are never committed.

## 10. Author & license

Built by **[Álvaro Vaquero Serantes](https://github.com/alvarovaqueroserantes)** — physicist turned AI solutions
engineer (AI FDE · AI Engineer · AI Solutions Architect).

License: see LICENSE. Detailed legacy documentation: [`docs/overview.md`](docs/overview.md).
