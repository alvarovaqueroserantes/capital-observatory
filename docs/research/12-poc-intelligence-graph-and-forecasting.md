# Research 12 — Cognitive/intelligence layer: temporal graphs and forecasting

**Reviewed:** 2026-10-05. **Status:** sourced internet research, not tested integrations. No source below proves a trading edge; every "outperformance" number is backtest-only and is not independently reproduced. This document gives no investment advice.

Layer map used below: **L1** evidence/observation store · **L2** entity+relation graph · **L3** pattern/feature detection · **L4** forecasting · **L5** claims/provenance. Sections marked UNVERIFIED were not confirmable from a primary source in this session.

## 1. Temporal knowledge graphs

| Name | URL | Type | What it does | Stack | License | Freshness | Relevance to our layers | Caveats / edge? / cost |
|---|---|---|---|---|---|---|---|---|
| Graphiti (getzep/graphiti) | https://github.com/getzep/graphiti | repo | Bi-temporal "context graph": facts/edges carry valid-at/invalid-at + created-at/expired-at; LLM builds entities/edges from episodes with provenance; incremental; hybrid semantic+BM25+graph search | Python; Neo4j 5.26 / FalkorDB / Neptune / Kuzu (deprecated) | Apache-2.0 | Active; **31.4k*** (2026-10-05); v0.17+ | Direct blueprint for L2/L5: validity windows, edge invalidation, episode provenance | **No Postgres backend** - needs a second store. LLM extraction cost + structured-output fragility |
| Zep: A Temporal KG Architecture for Agent Memory | https://arxiv.org/abs/2501.13956 | paper | Graphiti engine: 4 timestamps per edge (t_valid, t_invalid, created, expired); LLM contradiction detection invalidates, never deletes | Python/Neo4j | paper | 2025-01 | Architecture reference for bi-temporal model + provenance | Vendor-authored; evals are memory/QA, not finance |
| Memgraph | https://memgraph.com/docs/fundamentals/data-types | repo/docs | In-memory property graph, Cypher; native temporal types; TTL; MAGE algorithms incl. temporal + TGN | C++/Cypher/Python | BSL 1.1 -> Apache 2.0 (change date) | Active | Graph DB alternative with temporal types | No built-in bi-temporal valid/transaction semantics; in-memory RAM cost; license |
| Apache AGE | https://github.com/apache/age | repo | PostgreSQL extension adding openCypher alongside SQL (hybrid SQL+Cypher, one storage) | C extension for PG 11-18 | Apache-2.0 | Active; **v1.8.0**, 4.9k* | Lets L2 live **inside** existing Postgres - strongest "no new DB" option | Not bitemporal out of the box (model it in properties); younger than Neo4j |
| Kuzu | https://github.com/kuzudb/kuzu | repo | Embedded columnar property-graph DB, Cypher, FTS+vector | C++ | MIT | **ARCHIVED 2025-10-10** | Former embedded-graph option | **Abandoned upstream**; Graphiti marks the Kuzu driver deprecated |
| Neo4j | https://neo4j.com/docs/ | product | Mature property-graph DB; temporal handled by data model, not native bitemporal | Java/Cypher | GPLv3 Community / commercial | Active | Mature L2 engine | Must build validity-window modeling yourself; operational + licensing cost |
| temporal_tables | https://github.com/arkhipov/temporal_tables | repo/ext | System-period (transaction-time) versioning via trigger + history table, `sys_period tstzrange` | C for PostgreSQL | BSD-2 | 1.1k*; README lists PG 9.2-15 | Postgres-native audit trail for L1/L2 | **System-period only** (not application/valid time); version-support lag |
| PostgreSQL range types | https://www.postgresql.org/docs/current/rangetypes.html | docs | `tsrange`/`tstzrange`, `&&`/`@>` algebra, GiST indexes, `EXCLUDE USING GIST` non-overlap | SQL | PostgreSQL license | Current (PG 18) | Core primitive: valid-time intervals + non-overlap for entity/relation edges | No graph traversal; you write recursive CTEs for paths |
| T-FinKB / K-Quant (HiDy) | https://github.com/K-Quant/K-Quant | repo/paper | Temporal financial KB construction: evolved extraction, temporal record linkage + conflict resolution, dynamic update; downstream stock-trend prediction with backtesting. HiDy: 34 rel types, 505k+ relations | Python (academic) | HiDy metadata CC BY-NC 4.0 | ICDE 2023 | Domain-specific temporal KB + backtesting pattern | Academic prototype; **NC data license**; no production ops |
| FinDKG (ICKG + KGTransformer) | https://arxiv.org/abs/2407.10909 · https://github.com/xiaohui-victor-li/FinDKG | paper/repo | Fine-tuned 7B LLM extracts temporal quintuples from ~400k WSJ articles (1999-2023); attn-GNN for temporal link prediction; thematic-investing backtest claims to beat AI ETFs | Python/PyTorch | code repo; **ICKG non-commercial** | ICAIF 2024 | Closest published financial DKG pipeline (L2+L3) | **Backtest claims, single corpus**, no PIT leakage audit |
| TKGC baselines (RE-Net, RE-GCN, CyGNet, CENET, de-simple, QDN) | https://github.com/INK-USC/RE-Net · https://github.com/Lee-zix/RE-GCN · https://github.com/CunchaoZ/CyGNet · https://github.com/xyjigsaw/CENET · https://github.com/BorealisAI/de-simple · https://github.com/jiapuwang/QDN-... | repos | Temporal KG completion/reasoning research implementations | Python | various | 87-610*, updated 2026 | Reusable model baselines for temporal link prediction | Research code; **no valid-time semantics**; benchmarks ICEWS/YAGO/WIKI |

## 2. Financial KG and relation extraction from filings/news

| Name | URL | Type | What it does | Stack | License | Freshness | Relevance | Caveats |
|---|---|---|---|---|---|---|---|---|
| sec-ownership-graph | https://github.com/alexwoolford/sec-ownership-graph | repo | Neo4j graph of all SEC ownership filings keyed on CIK: 13D/13G, Forms 3/4/5, 13F; edges `CONTROLS`, `SAME_ENTITY_AS`, `CO_TARGETS`, `SHARES_DIRECTOR`; MCP tools that **cite an accession or abstain** | Neo4j/Cypher/Python/MCP | UNVERIFIED | Recent, active | Nearly exact person->role->vehicle->issuer + abstention/citation pattern (L2/L5) | Small scale (~1,100 derived edges); board/officer edges are keep-latest; CIK-keyed (deliberately conservative); author notes recursive CTEs answer the same queries in single-digit ms |
| EntitySpine | https://github.com/ryansmccoy/entity-spine | repo | Zero-dependency entity resolution for EDGAR: canonical `Entity` + `IdentifierClaim` (CIK/ticker/CUSIP with source+confidence) + KG nodes/edges incl. `RoleAssignment`; tiered JSON->SQLite->DuckDB->Postgres | Python stdlib | UNVERIFIED | v0.3.x (2026) | Entity resolution + identifier provenance model | **Temporal queries and Postgres tier are roadmap, not shipped** |
| KGLite SEC loader | https://github.com/kkollsga/kglite | repo | Built-in EDGAR loader: nodes Company/Filing/Person/Transaction/InstitutionalManager/Security; edges FILED_BY, HAS_INSIDER, INVOLVES_ISSUER, REPORTED_IN_FILING, HOLDS | Python | UNVERIFIED | Recent | Maps 1:1 onto filing->person/manager->security holdings | Library, not service; verify license/maintenance |
| Financial KG from SEC 10-K (agentic) | https://arxiv.org/html/2508.17906v2 | paper | Open S&P 100 10-K KG; docling parsing, table-aware chunking, schema-guided multi-pass extraction; eval by rules+stats+LLM judge | LLM pipeline | n/a | 2025 | Extraction schema + evaluation methodology | Small; best mode only **64.8% compliance** -> graphs are lossy |
| ACCREDITEX (Enterprise) | https://www.accreditex.com/product/enterprise | commercial | Source-linked ownership/control/beneficial-interest graph from 25y EDGAR/SEDAR/SEDI prose, footnotes, exhibits, amendments; point-in-time graph queries; evidence per edge | proprietary | commercial | Active | Mature product shape for L2/L5 | Closed, paid; accuracy claims unverifiable |
| GLEIF LEI | https://www.gleif.org/en/lei-data | standard/data | ISO 17442 entity ID; Level 1 who-is-who, Level 2 who-owns-whom; free bulk/delta/API; ISIN/BIC/MIC/OpenCorporates->LEI | open data | free | Active | Canonical org identity + ownership records | Not a security/position ID; coverage uneven |

## 3. Forecasting / pattern detection that can respect point-in-time

### 3a. Holdings / 13F analysis

| Name | URL | Type | What it does | Caveats |
|---|---|---|---|---|
| 13F trading imbalances (contrarian) | https://ar5iv.labs.arxiv.org/html/2209.08825 | paper | Volume/trade imbalance across filers; contrarian signal; Sharpe ~1 at ~21 trading days, N=50; assumes data public end of quarter | No full transaction-cost model; crowding decay; **not validated live**; N=500 insignificant |
| Systematic 13F Hedge Fund Alpha | https://wp.lancs.ac.uk/fofi2020/files/2020/04/FoFI-2020-090-Farouk-Jivraj.pdf | paper | "Conviction" + "consensus" on long-term-focused managers; +3.80%/yr vs S&P, SR 0.75 (2004-2019); 47-day lag | Depends on proprietary manager classification; alpha decay |
| NAVIS - 13F holdings as temporal node affinity | https://arxiv.org/html/2607.12067 · https://github.com/e-izdfr/portfolio-holdings-prediction | paper/repo | Benchmark predicting next-quarter manager weights on a manager x security temporal bipartite graph (99 managers, S&P500, 48 quarters 2013-2025). NAVIS NDCG@10 0.9127; **EMA baseline 0.8882**, Persistent 0.8891; domain features <1.2% | Predicts allocation, **not returns**; strong persistence means sophisticated models barely beat naive |
| ML on 13F | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4352145 | paper | Feature extraction + ML portfolio construction; backtests 15.0%/19.8% vs S&P 9.5% | Small samples; **no overfitting controls**; backtest only |
| Hedge-fund best ideas (Cohen/Polk/Silli-style) | (cited in Jivraj) | paper | Best-idea overweighting from holdings | Historical; reporting lag |

### 3b. Graph neural networks for equities

| Name | URL | Type | What it does | Caveats |
|---|---|---|---|---|
| RSR - Temporal Relational Ranking | https://arxiv.org/abs/1809.09441 | paper | Temporal graph convolution over stock-relation network; ranking objective; NYSE/NASDAQ backtest | Backtest-only returns; no PIT/cost/liquidity guarantees |
| Temporal Graph Benchmark (TGB) | https://arxiv.org/abs/2307.01026 · https://tgb.complexdatalab.com/ | paper/benchmark | Standard temporal-graph datasets + protocols; finds **simple methods often beat learned models** | Generic domains, not finance; strong anti-overclaiming reference |
| T-FinKB stock-trend backtesting | (see 1) | paper | Temporal KB -> stock trend prediction with backtesting | Academic prototype |

### 3c. Time-series foundation models

| Name | URL | Type | What it does | Caveats |
|---|---|---|---|---|
| Chronos | https://arxiv.org/abs/2403.07815 · https://github.com/amazon-science/chronos-forecasting | paper/repo | Tokenizes TS, trains T5 (20M-710M) for probabilistic zero-shot forecasting | **Not finance-trained; zero-shot != PIT**; pretraining corpus may include market series -> leakage risk |
| TimesFM | https://arxiv.org/abs/2310.10688 | paper | Decoder-only patched transformer FM; zero-shot near SOTA supervised | Same caveats; no finance-specific PIT handling |
| Moirai / uni2ts | https://arxiv.org/abs/2402.02592 · https://github.com/SalesforceAIResearch/uni2ts | paper/repo | Masked-encoder universal FM; LOTSA 27B observations | Weights license unclear (possibly NC) |
| GIFT-Eval | https://arxiv.org/abs/2410.10393 · https://github.com/SalesforceAIResearch/gift-eval | paper/benchmark | 23 datasets, 144k series, 7 domains, 17 baselines, non-leaking pretraining set | Generic benchmark; still enforce PIT in our splits |
| Valid prediction intervals / conformal prediction | https://arxiv.org/abs/2107.00363 | paper | Reviews Bayesian/ensemble/direct/conformal intervals; conformal for coverage | **Exchangeability violated by markets**; calibration != edge |

### 3d. Point-in-time correctness and backtest overfitting

| Name | URL | What it does | Relevance |
|---|---|---|---|
| Deflated Sharpe Ratio | https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf | Corrects Sharpe for selection bias under multiple testing + non-normality | Mandatory gate before any forecast claim |
| Probability of Backtest Overfitting (CSCV) | https://davidhbailey.com/dhbpapers/backtest-prob.pdf | Defines PBO; combinatorially symmetric cross-validation | Backtest hygiene for L3/L4 |
| Pseudo-Mathematics and Financial Charlatanism | https://www.ams.org/notices/201405/rnoti-p458.pdf | Demonstrates backtest overfitting inflates OOS claims | Canonical warning |
| Advances in Financial Machine Learning (Lopez de Prado) | (book) | Purged K-fold, embargo, CPCV, meta-labeling | The CV methodology we must implement |
| Feast - point-in-time joins | https://docs.feast.dev/getting-started/concepts/point-in-time-joins | Reproduces feature state at entity timestamp; `created_timestamp <= entity_timestamp` prevents backfill leakage | The PIT-join pattern for our feature layer |

## 4. Provenance, explainability and evaluation

| Name | URL | Type | What it does | Caveats |
|---|---|---|---|---|
| FinanceBench | https://arxiv.org/abs/2311.11944 | paper/dataset | 10,231 open-book financial QA with evidence strings; GPT-4-Turbo+retrieval **wrong or refused 81%** on a 150-case sample | Sobering grounding baseline |
| FinanceAgent Benchmark | https://arxiv.org/pdf/2508.00828v1 | paper | 537 expert questions over live SEC filings; best o3 **46.8%**, **$3.79/query** | Authors **did not evaluate citation accuracy**; expensive |
| InvestorBench | https://arxiv.org/abs/2412.18174 | paper/benchmark | LLM-agent benchmark across stocks/crypto/ETF using Yahoo Finance + EDGAR; 13 LLMs | Backtest metrics; no proof of live edge |
| FinDER | https://arxiv.org/html/2504.15800v3 | paper/dataset | 5,703 expert query-evidence-answer triplets from 10-Ks; RAG eval via RAGAS | English, retrieval-focused; small |
| FinTrust | https://exa.ai/library/publication/9hz7qc9zjyp | paper/benchmark | 15,680 finance trustworthiness items incl. abstention + certainty | Models overconfident on unanswerable items |
| KAG | https://arxiv.org/abs/2409.13731 · https://github.com/OpenSPG/KAG | paper/repo | Logical-form-guided hybrid KG+vector reasoning; schema-constrained extraction; links generated content to references; MCP-native | Complex stack; not finance-specific |
| FinGPT | https://arxiv.org/abs/2306.06031 | paper/repo | Open financial LLMs, data-centric pipeline + LoRA | Not a trust/grounding framework; no edge |

## Synthesis

### (a) Add a graph DB now, or project from Postgres?

**Recommendation: project the graph from Postgres now; do not add a graph database yet.** Reconsider Apache AGE (in-Postgres Cypher) only when traversal depth is genuinely data-decided and recursive CTEs become the bottleneck.

Evidence:
- `sec-ownership-graph` is honest that its three graph wins run on ~1,100 derived edges with measured depth of 1-2 hops, and that **recursive CTEs answer the same questions in single-digit milliseconds** - "tractability would only become the argument at a far larger universe."
- Postgres already gives the primitives: `tstzrange` valid-time intervals, `&&`/`@>`, GiST, and `EXCLUDE USING GIST` non-overlap constraints; plus `temporal_tables` for system-period history and Feast-style PIT joins.
- The leading temporal-KG framework, **Graphiti, has no Postgres backend**, so adopting it means a second store; its embedded option **Kuzu is archived**.

Concrete near-term shape: `entity(id, type, canonical_ids~jsonb)`, `identifier_claim(entity_id, scheme, value, source, accession, confidence)`, `relation(edge_id, src, dst, type, valid tstzrange, observed_at, recorded_at, source_accession, parser_version)`, with exclusion constraints on non-overlapping valid intervals per edge key, and recursive CTEs for paths.

### (b) The 2-3 most realistic temporal-graph options
1. **Bitemporal relational graph in Postgres (lowest risk, recommended).** Native `tstzrange`, GiST + `EXCLUDE`, app-managed SCD2 or `temporal_tables`, plus Feast-style PIT joins.
2. **Apache AGE inside the existing Postgres (incremental escape hatch).** openCypher + SQL, PG 11-18, Apache-2.0. Adopt only after a recursive-CTE-vs-Cypher bake-off.
3. **Graphiti on Neo4j/FalkorDB as a separate service (only if LLM ingestion of unstructured docs is the priority).** Best-designed open bi-temporal reference, but adds a second datastore and LLM cost.

### (c) The 2-3 most credible forecasting/pattern options that respect point-in-time
1. **Deterministic, PIT-safe holdings analytics (strongest, immediately buildable).** Compute 13F consensus/conviction/imbalance and ownership-graph features using only filings as publicly available (quarter-end + 45 days), with explicit `as_of`/`created_at` gates. Baseline against **persistence/EMA**, which NAVIS shows is hard to beat.
2. **Temporal-graph node/edge prediction as a research harness judged against naive baselines.** TGB protocols with purged/embargoed splits and CPCV; report PBO and Deflated Sharpe on every candidate.
3. **Zero-shot time-series foundation models as uncertainty baselines only.** Chronos/TimesFM/Moirai under a GIFT-Eval-style non-leaking harness, with conformal calibration for intervals/abstention - never presented as an edge.

Cross-cutting must-haves: purged/embargoed CV; explicit trial counting; cost/liquidity modeling; a claims layer separating "evidence-indexed observation" from "model output."

### (d) What is explicitly NOT validated
- **No source proves a trading edge.** Every outperformance number is backtest-only, with no live, PIT-audited, cost-inclusive result.
- **Persistence dominates 13F.** NAVIS: naive EMA NDCG@10 0.8882 and persistent 0.8891 vs best model 0.9127, with domain features <1.2% - any cognitive-layer alpha claim must beat trivial persistence first.
- **Time-series foundation models are not PIT-safe by construction.** Zero-shot != point-in-time; pretraining may have seen the series.
- **LLM/agent financial analysis is not reliable.** FinanceBench 81% wrong/refused; FinanceAgent best 46.8% and citation accuracy not evaluated; FinTrust overconfidence.
- **Graph extraction is lossy.** Best SEC-10-K KG mode reached only 64.8% rule compliance.
- **Entity resolution is unresolved.** CIK-only keys understate affiliates; EntitySpine's temporal/Postgres tiers are roadmap.
- **Temporal-KG benchmarks are memory tasks, not market tasks.**
- **Graphiti does not integrate with Postgres**, and its embedded backend (Kuzu) is archived.
- **Licensing/cost traps:** HiDy metadata CC BY-NC 4.0; FinDKG ICKG non-commercial; Moirai weights unclear; Memgraph/AGE/Neo4j licenses differ; commercial ownership graphs (ACCREDITEX) are paid.
- **Overfitting under-reporting is the default failure mode.** Any result must clear Deflated Sharpe and PBO, and count trials.
