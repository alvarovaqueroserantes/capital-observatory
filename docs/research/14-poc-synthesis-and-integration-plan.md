# Research 14 — POC synthesis and integration plan

**Reviewed:** 2026-10-05. **Status:** synthesis of Research 10-13 and a bounded integration plan. This document proposes work; it does not activate a source, approve an event, or enable investment recommendations. Sources remain `research` / `sample_only` and all G1-G6 gates remain open until `docs/roadmap.md` says otherwise.

## What the four investigations agree on

1. **Our evidence core is already the hard part, and it is sound.** We already own a temporal, source-linked, read-only evidence model (documents, versions, observations, as-of queries, amendment-as-version). The research repeatedly points to projects that are trying to reach exactly this and are younger or less strict (`sec-ownership-disclosures`, `market-trackers`). Reuse their *patterns* and *parsers*; do not replace our record of truth.

2. **Expand breadth by jurisdiction, not by hype.** The credible next sources are official and mostly free: GLEIF + Companies House for identity, OpenDART (KR), EDINET (JP), CVM (BR) bulk, FCA NSM (UK) and AFM (NL). India, HK, Canada and Australia are official but have no verified free bulk/API and carry scraping risk. `carrotly-ai/disclosures` is the best single route map, but every route is a README claim until validated against the primary portal.

3. **Community and news are a discovery layer, never a facts layer.** The lowest-friction, lowest-legal-risk feeds are Hacker News (Algolia), Arctic Shift for Reddit history, ValuePickr (Discourse), GDELT 2.0 and offline FinBERT sentiment. Reddit's commercial-use/redistribution ban, Seeking Alpha's anti-scraping clause and X's ID-only redistribution caps are the top three legal risks.

4. **Do not add a graph database yet.** Project a bitemporal graph from Postgres with `tstzrange`/`EXCLUDE` and recursive CTEs; adopt Apache AGE only after a measured recursive-CTE-vs-Cypher bake-off. Graphiti is the best bi-temporal reference but requires a second store (no Postgres backend) and its embedded Kuzu option is archived.

5. **Any "prediction" layer must beat trivial persistence and survive PIT/overfitting gates.** 13F persistence is very strong; no cited source proves a live, cost-inclusive edge. Every candidate must clear purged/embargoed CV, Deflated Sharpe and PBO, and the claims layer must separate model output from evidence-indexed observations.

6. **A portfolio layer can be useful and stay safe if it is descriptive and deterministic.** Build the concentration/overlap math in-house, disclose method and coverage, never emit buy/sell/hold or target allocations, take no broker credentials, and keep the optimizer illustrative at most.

7. **Scheduling is a solved problem; the LLM is the front-end.** Run ingestion/computation on Windmill (already installed) or the OS scheduler, then push a finished daily summary through the OpenAI API / ChatGPT Scheduled Tasks. ChatGPT cannot reach a local/private MCP directly; the Secure MCP Tunnel is the bridge and it is already configured.

## Mapping the ideas to the existing roadmap stages

| Wish (owner) | Layer | Roadmap stage | Current state | First safe increment |
|---|---|---|---|---|
| Pure, self-updating documentation/ingestion | Extraction | 0-2 | Missing (no scheduler, no non-SEC sources) | Close G1-G6 for F01/F02; add one official free register (GLEIF or CVM) behind a disabled collector |
| Continuous re-check for new filings (13F, Form 4, F11/F13...) | Extraction | 0-2 | Manual backfill only | A Windmill *disabled-by-default* discovery flow + health canary; never auto-enable a source |
| News/blogs/forums ingestion and indexing | Discovery | 7 (extensions) | Missing | Discovery-lead store (URL/ID/timestamp/hash/minimal quote/sentiment); start with HN + GDELT + ValuePickr |
| Verified retrieval with citations | Retrieval | 1-3 | Read-only MCP over F01/F02 | Extend tests, keep citation/hash/precision discipline; add RAG only over already-captured originals |
| Trend/prediction layer using indexed docs | Cognitive | 5 | Design only | Deterministic, PIT-safe 13F concentration/breadth features with explicit `as_of` |
| Indexed cognitive graph | Cognitive | 6-7 | `entity`, `entity_link`, `economic_event` tables exist but unused | A read-only bitemporal graph **projection** (views + bounded CLI), no new DB |
| Portfolio opinion with real downloaded data | Portfolio | 6 | Design only, not implemented | Deterministic concentration + 13F overlap + coverage ratio (this branch series) |
| Periodic update / daily summary | Operations | 6 | Daily health check only | Windmill/OS scheduler runs summary; ChatGPT delivers it |

## Companion implementation increments in this branch series

These are scaffolding, reviewed against the gates, not source activation:

- **`feat/portfolio-analysis-scaffold`** — a deterministic, in-memory portfolio analysis engine (`observatory/portfolio.py`) plus a bounded CLI command. It computes concentration, effective-N, top-N, and overlap with a captured 13F holdings set (`sum min`), reports a coverage ratio, and carries explicit methodology/limitation text. It is descriptive only, takes no broker credentials, and is **not** exposed through the remote MCP.
- **`feat/entity-graph-projection`** — read-only SQL views and a bounded CLI over the existing `entity`, `entity_link` and `economic_event` tables, exposing a bitemporal edge list (`valid_from`/`valid_to`) without adding a graph database or a write path.

Neither increment activates a source, promotes an observation to an approved event, or enables investment recommendations. Any follow-up that collects new data or produces user-facing signals must first satisfy the roadmap gates and the source-rights register.

## Recommended order after these increments

1. **Close F01/F02 review gates** (stratified field/amendment review) so the evidence core is trustworthy before it feeds analysis.
2. **Add one free official register end-to-end** (GLEIF identity first, or CVM bulk) as a worked example of the source-onboarding lifecycle, still `research`.
3. **Add the discovery-lead layer** (HN + GDELT + ValuePickr, with source URL/ID/hash/sentiment) separate from facts.
4. **Then** consider deterministic trend features, and only after that experimental forecasting with PIT/overfitting gates.
5. **Continuously** measure cost, storage and parser-error rates per source (`docs/roadmap.md` G6), and keep the daily digest reporting failures, not just new facts.

## Boundaries reiterated

- A 13F is a delayed snapshot, not a transaction. Never convert it.
- Community content is a lead; the official filing is the fact.
- No source is operational because a README, an adapter count or a snapshot exists.
- No investment recommendation, no order execution, no broker credentials.
- Every "coverage" number in Research 10-13 is a claim; verify against the primary source before use.
