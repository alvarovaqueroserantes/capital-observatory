# Research 13 — User-portfolio analysis and periodic-update scheduling

**Reviewed:** 2026-10-05. **Status:** sourced internet research, not tested integrations. Licenses and terms change; re-check before shipping. This document gives no investment advice and does not authorize brokerage access. It is constrained by `AGENTS.md`: count one economic event once; never convert a snapshot into a transaction, a range into an exact amount, a provider attribution into a verified owner, or a community claim into a filing fact; treat documents/model output as untrusted; brokerage access read-only and separate.

## 1. Open-source portfolio / risk / optimization libraries

| Name | URL | Type | What it does | License | Freshness | Fit | Risks |
|---|---|---|---|---|---|---|---|
| PyPortfolioOpt | https://github.com/PyPortfolio/PyPortfolioOpt | Python lib | Mean-variance, Black-Litterman, HRP, covariance shrinkage, mean-CVaR, CLA; sklearn-like API | MIT | v1.6.0 (2026-02) | Optimizer ("prices in, weights out"); deterministic; good for frontier/scenario once objectives are set | Mean-variance highly sensitive to expected returns -> reads like a recommendation; advice risk |
| Riskfolio-Lib | https://github.com/dcajasn/Riskfolio-Lib | Python lib (cvxpy) | 24-26 convex risk measures, risk parity, HRP/HERC/NCO, worst-case mean, Black-Litterman, efficient frontier + reports | BSD-3-Clause | v7.4.0 (2026-10-04) | Strongest breadth for risk decomposition + worst-case/scenario math | Heavy solver stack; optional commercial solvers; optimizer output can read as advice |
| skfolio | https://github.com/skfolio/skfolio | Python lib | 20+ risk measures, HRP/HERC/NCO, stacking, Black-Litterman, factor models, **vine-copula synthetic-data priors for stress testing**, cross-validation | BSD-3-Clause | v1.4.11 (2026-10-03) | Best for **scenario/stress testing + validation** | Mixed-integer needs external solver; newer project; advice risk |
| ffn | https://github.com/pmorissette/ffn | Python lib | Performance/risk stats, drawdowns, rebasing, weights from a price DataFrame, rebalance backtests | MIT | v1.3.0 (2026-10-03) | Lightweight deterministic stats + weight construction | Performance stats framed as projections are claims |
| QuantStats | https://github.com/ranaroussi/quantstats | Python lib | Tear sheets (HTML), Sharpe/Sortino/Calmar, drawdown reports | Apache-2.0 | v0.0.86 (2026-09-27) | Best-in-class reporting layer over deterministic metrics | 0.0.x pre-1.0; report aesthetics can imply performance claims |
| empyrical (Quantopian) | https://github.com/quantopian/empyrical | Python lib | Core risk/return metrics | Apache-2.0 | v0.5.5 (2020) - stale | Legacy metrics only | Unmaintained; dependency rot |
| empyrical-reloaded | https://github.com/stefan-jansen/empyrical-reloaded | Python lib | Maintained fork of empyrical | Apache-2.0 | v0.5.12 (2025-06) | Drop-in deterministic metric computation | Small maintainer base |
| pyfolio | https://github.com/quantopian/pyfolio | Python lib | Portfolio/risk tear sheets | Apache-2.0 | v0.9.2 (2019) - abandoned | Superseded by QuantStats/ffn | Unmaintained |
| OpenBB (ODP) | https://github.com/OpenBB-finance/OpenBB | Python platform | Data acquisition across providers; SEC models incl. `form_13f`, institutional ownership, N-PORT | Apache-2.0 (open packages) | v5.0.0 (2026-09-29) | Best **data-acquisition + 13F/N-PORT** layer to feed a deterministic overlap engine | Provider keys/terms vary; do not conflate ODP with paid Workspace |
| Ghostfolio | https://github.com/ghostfolio/ghostfolio | Full app | Self-hosted wealth/portfolio tracker; manual/CSV import; benchmarks; X-ray UI; no broker credentials | AGPL-3.0 | pushed 2026-10-05 | User-portfolio management + UI, not 13F overlap | AGPL network copyleft; "wealth management" framing can imply advice |
| bt | https://github.com/pmorissette/bt | Python lib | Flexible backtesting with weight/rebalance algorithms | MIT | pushed 2026-10-03 | Testing rebalancing rules against target weights | Backtest performance framing |
| vectorbt | https://github.com/polakowo/vectorbt | Python lib | Vectorized backtesting | NOASSERTION (open core + paid PRO) | pushed 2026-09-26 | Signal backtesting | License split easy to misread |
| portfolio-backtest | https://github.com/10mohi6/portfolio-backtest-python | Python lib | Portfolio backtesting/optimization | MIT | low stars | Light utility | Low adoption |

**Takeaway:** the actual concentration/overlap math (weight overlap `sum min`, HHI, top-N, effective-N, sector/factor aggregation) is trivial and must be an internal, versioned, deterministic engine - not delegated to an optimizer. Use ffn/QuantStats for descriptive reporting, Riskfolio-Lib or skfolio for scenario decomposition, and treat any "optimal weights" as illustrative math, never an instruction.

## 2. 13F overlap (user portfolio <-> institutional holdings) and data rights

| Name | URL | Type | What it does | Fit | Risks / data rights |
|---|---|---|---|---|---|
| edgartools | https://github.com/dgunning/edgartools | Python lib | Parse EDGAR 13F/13D/13G/Forms 3/4/5, XBRL; 13F holdings -> DataFrame; QoQ compare; free, no key | **Best building block** to pull authoritative 13F and compute overlap | EDGAR etiquette; CUSIP->ticker needs OpenFIGI; 13F inherent limits |
| 13flow / SmartMoney | https://github.com/bluetouff/13flow | app + API | Reconstructs superinvestor 13F portfolios; QoQ diffs; **cross-fund overlap matrix**; 13F x Form 4 confluence | Closest ready-made overlap-matrix reference | Authors state scoring uncalibrated; 13F limits; license UNVERIFIED |
| rensider | https://github.com/MarketMakerLite/rensider | app | 13F + 13D/G + insider tracking; CUSIP->ticker | Reference architecture | License UNVERIFIED |
| 13f-dashboard-hosted | https://github.com/ahwurm/13f-dashboard-hosted | pipeline + Streamlit | 13F, CUSIP mapping, net adds, consensus, % ownership | Metrics inspiration | OpenFIGI terms; license UNVERIFIED |
| SEC13F_Screener | https://github.com/Justin-yww/SEC13F_Screener | Streamlit | Live 13F QoQ top-10 buys/sells per institution | Minimal starter | License UNVERIFIED |
| hedge-fund-index | https://github.com/kaljuvee/hedge-fund-index | Streamlit | 13F analytics dashboard | Dashboard ideas | Yahoo terms; license UNVERIFIED |
| fund-overlap-lab | https://github.com/JordiCorbilla/fund-overlap-lab | Python/Streamlit | Wrapper-fund holdings; **overlap = sum min(wA,wB)**, bucket overlap, look-through | **Reusable overlap math pattern** | Scrapes issuer data; license UNVERIFIED |
| ETF Overlap Tool | https://etfoverlaptool.com | web | Two-ETF weight overlap (`sum min`) from N-PORT + issuer files; shows holdings date | Methodology reference (weight vs count) | Closed; no API |
| PortLens | https://portlens.io | web | Look-through of ETF overlap from N-PORT; **no broker/bank connection, no CSV**; publishes a **coverage ratio** | Best UX/compliance model for a no-credential, deterministic scan | Closed; projected returns are advice-adjacent |
| InvestorLens | https://www.investorlens.capital | commercial | Aggregates 13F, cross-fund overlap; "educational research platform" framing | Positioning + disclaimer wording reference | Closed; advice-adjacent framing |
| WhaleWisdom | https://whalewisdom.com | commercial DB + API | 13F holdings, holders, QoQ, backtester | Data source only | **ToS forbids publish/sell/disseminate/redistribute; non-API scripting prohibited; API caps** |
| Holdings Channel | https://www.holdingschannel.com | commercial web | 13F holders/funds, share-count changes | Reference | Not advice; calls 13F "research starting point, not a real-time signal" |
| SEC EDGAR (primary) | https://www.sec.gov/edgar | government | Raw 13F-HR filings, XML info tables | **Authoritative source for our own ingestion** | Etiquette/rate limits; attribute filing+accession+date |

### Data-rights facts
- **EDGAR filing content**: US-government works are not subject to copyright (17 U.S.C. 105), so 13F filings themselves are usable/redistributable. *(Legal premise to confirm with counsel.)*
- **CUSIP**: proprietary, licensed by CUSIP Global Services (S&P). Bulk/datafeed/redistribution needs a CGS license; display-only via an authorized vendor may be exempt; CGS waives fees for an end-user database with fewer than 500 securities. Storing/redistributing CUSIPs in a product can trigger licensing. https://www.cusip.com/services/license-fees.html
- **FIGI**: Bloomberg dedicated FIGI to the public domain; free to reproduce/redistribute; Form 13F now accepts FIGI in addition to CUSIP. OpenFIGI API is free but does not return third-party proprietary identifiers (CUSIP) and rate-limits. https://www.openfigi.com/docs/terms-of-service
- **Third-party aggregators** (WhaleWisdom, Holdings Channel, InvestorLens): their scores/indexes/mappings are proprietary; do not scrape - build from EDGAR + OpenFIGI instead.
- **13F inherent limitations** (design-disclose these): quarterly, **45-day lag**, long-only equities, omits shorts, much of the non-US book, bonds, complete derivative books, intra-quarter trading; confidential-treatment omissions; occasional 1,000x value errors and bad CUSIPs. https://www.sec.gov/divisions/investment/13ffaq

## 3. Evidence-based analysis patterns and the compliance line

| Source | URL | Relevance |
|---|---|---|
| SEC/FINRA Investor Alert: Automated Investment Tools | https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-alerts/investor-56 | Draws the spectrum: personal financial planning tools -> portfolio selection/asset optimization -> online investment management. An investment analysis tool from registered firms "must describe the criteria and methodology used, including the tool's limitations and key assumptions"; the user decides whether to rely on outputs |
| SEC Investor Bulletin: Robo-Advisers | https://www.sec.gov/oiea/investor-alerts-bulletins/ib_robo-advisers | Robo-advisers are typically registered investment advisers under the Advisers Act |
| SEC IM Guidance Update 2017-02 | https://www.sec.gov/investment/im-guidance-2017-02.pdf | Disclosures; suitability (information gathering); compliance program (algorithm development/testing/deployment) |
| SEC Division of Examinations Risk Alert (Electronic Investment Advice) | https://www.sec.gov/files/exams-eia-risk-alert.pdf | Common failures: untested algorithms, thin questionnaires, custody via aggregation, marketing/performance claims |
| Ghostfolio / PortLens / Holdings Channel disclaimers | (see above) | Tracking/educational research, "not investment advice", methodology pages, coverage-ratio disclosure |

### The compliance line, distilled

**Generally safe (informational/analytical):**
- Deterministic, reproducible, formula-documented math on the user's own supplied holdings: overlap, concentration (HHI, top-N, effective-N), sector/factor exposure, scenario deltas, expense-ratio aggregation, coverage ratio.
- Transparent methodology + limitations + key assumptions.
- Facts tied to sources: accession, holdings date, observation/ingestion time, parser version, content hash.
- "Here is what your portfolio looks like" / "here is the overlap with Berkshire's disclosed 13F as of 2025-09-30" - descriptive, dated, sourced.

**Crosses into regulated advice:**
- Telling the user what to buy/sell/hold, or producing a "target allocation for you".
- Intake of personal financial situation (income, goals, risk tolerance) then generating recommendations -> suitability obligation.
- Discretion, account management, or order execution (never; keep brokerage read-only and separate).
- Charging for, or holding out as, personalized investment advice.
- Presenting an optimizer's "optimal weights" as a recommendation rather than illustrative mathematics.

**Safe design rules:** no broker credentials; user supplies identifiers/weights (manual or CSV); deterministic engine; descriptive framing; disclaimers; no suitability determination; separate facts from analysis from opinion; version the engine and show source timestamps; expose a coverage ratio instead of claiming completeness.

## 4. Periodic-update / scheduling mechanisms

| Name | URL | Type | What it does | License | Fit | Risks |
|---|---|---|---|---|---|---|
| Windmill | https://github.com/windmill-labs/windmill · https://www.windmill.dev/docs/core_concepts/scheduling | self-hosted platform + scheduler | Cron schedules with UI, error/recovery handlers, 20+ languages, single Postgres; fast | AGPLv3 core + proprietary enterprise | **Best all-in-one** for periodic ingestion + UI + observability (already installed) | AGPL network copyleft; edition boundaries |
| Temporal | https://github.com/temporalio/temporal · https://docs.temporal.io/schedule | durable execution | Schedules + Cron; event-sourced immutable history as audit trail; 7 SDKs | MIT core; governance in Cloud | Strongest reliability/audit; overkill for a daily summary | 4-service + DB ops; workflow determinism |
| Prefect | https://github.com/PrefectHQ/prefect | Python orchestrator | Cron/Interval/RRule schedules, retries, notifications, UI | Apache-2.0 core | Great for a Python ingestion pipeline | Server + worker ops |
| Dagster | https://github.com/dagster-io/dagster | orchestrator | Schedules + sensors, asset lineage, data-quality checks, partitions | Apache-2.0 core | Strong if we model assets/lineage/partitions | Heavier asset model |
| Apache Airflow | https://github.com/apache/airflow | DAG scheduler | Cron schedules, large provider ecosystem | Apache-2.0 | Reliable but heavy; slowest in Windmill's benchmark | Orchestration overhead |
| Kestra | https://github.com/kestra-io/kestra | orchestrator | Cron + event triggers, YAML flows | Apache-2.0 (edition-dependent) | Event-driven + cron declarative | Edition/licensing boundaries |
| cron / systemd timers | OS built-in | scheduler | Run a command on schedule | OS | **Most reliable, zero-dependency** daily job on a single Linux host | No retries/observability; host must be up |
| Windows Task Scheduler | OS built-in | scheduler | Run a PowerShell/Python job daily on Windows | OS | Reliable simple daily run (matches this host) | Machine must be on; no cloud resilience |
| GitHub Actions (scheduled) | https://github.com/features/actions | hosted CI | `on: schedule` cron in a repo | proprietary | Non-sensitive public jobs | Disabled after inactivity; minute limits; **not for private portfolio data** |
| ChatGPT Scheduled Tasks | https://help.openai.com/en/articles/10291617 | hosted SaaS | Recurring tasks server-side; push/email; can use connected apps/plugins/web search | proprietary | **Delivery/summary/notification front-end** and light web research | See caveats below |
| Custom GPT + Actions | https://platform.openai.com/docs | GPT builder | OpenAPI HTTP actions, OAuth | proprietary | Fine API surface | **Scheduled tasks do not support GPTs**; Actions need a public HTTPS endpoint |
| MCP (remote servers) | https://platform.openai.com/docs/mcp | protocol | Remote MCP servers as ChatGPT plugins/tools | open | Correct way to expose our tools | ChatGPT reaches **remote HTTPS MCP only**; local needs the Secure MCP Tunnel |
| Own scheduler + OpenAI API | https://platform.openai.com/docs | API | Cron/Windmill triggers ingestion, then calls the API to summarize/notify | proprietary | **Most reliable for private data**: computation stays ours; LLM narrates | API cost/rate limits; no PII leakage |

### ChatGPT scheduled-task caveats
- **Scheduled tasks do not support GPTs or voice**, and a task created in a project **cannot access that project's files**. https://help.openai.com/en/articles/10291617
- **Active-task limits by plan:** 3 (Free/Go), 5 (Plus), 10 (Business/Edu), 15 (Pro/Enterprise). Free = max once/day; hourly/exact times need a paid plan.
- **Event-triggered (webhook) tasks** are limited to Gmail/Slack/GitHub events and unavailable on Free/Go.
- **ChatGPT cannot reach a local/private MCP server directly** - only remote HTTPS MCP; local servers require OpenAI's **Secure MCP Tunnel** (already configured here).
- **Community reports** describe MCP access being lost after the first call or on later scheduled runs - treat as a plausible ChatGPT-side lifecycle issue. UNVERIFIED / not OpenAI-confirmed.
- Tasks do not keep a local folder/worktree between runs.

**Net:** use ChatGPT Scheduled Tasks as an **output/notification front-end** over a pipeline we run ourselves. Do not make it the component that ingests private portfolio data or reaches a private MCP server.

## Synthesis

### (a) Recommended portfolio library - and what not to use it for
1. **Core concentration/overlap engine - build in-house (pandas/NumPy).** Weight overlap `sum min(w_user,w_fund)`, HHI, top-N, effective-N (`1/sum w_i^2`), sector/factor aggregation, coverage ratio, scenario deltas. Delegating this to an optimizer hides the formula we must be able to disclose.
2. **Descriptive reporting - `ffn` (MIT) + QuantStats (Apache-2.0).**
3. **Risk/scenario engine - `Riskfolio-Lib` (BSD-3, primary) or `skfolio` (BSD-3, scenario/stress focus).**
4. **Data layer - OpenBB ODP (Apache-2.0) + `edgartools` (MIT) against EDGAR.** Avoid WhaleWisdom/Holdings Channel redistribution; prefer **FIGI** over storing CUSIP.
5. **Do NOT make mean-variance "optimal weights" the headline.**
6. **Avoid as primary:** pyfolio (2019), empyrical original (2020), vectorbt (license ambiguity).

### (b) A safe design that stays on the right side of "not personalized advice"
- **Data boundary:** manual identifiers/weights or CSV only; no broker credentials, no account linking, no custody, no execution; brokerage (if ever) read-only and separate. Never convert a snapshot into a transaction, a range into an exact amount, an attribution into a verified owner, or a community claim into a filing fact. Ground every number in accession, holdings date, observation/ingestion time, parser version, content hash.
- **Output boundary (descriptive, not prescriptive):** state facts and deterministic math ("Top-5 = 41% of supplied weights; effective N = 12.3"; "Overlap with fund X's disclosed 13F = 18% as of the 2025-09-30 filing, reported 2025-11-14"; "Coverage ratio: 92% of supplied weight had an accessible holdings file"). Never emit buy/sell/hold, target allocations, suitability judgments, or "for your goals". Separate facts from analysis from illustration.
- **Methodology + disclosures:** criteria, methodology, limitations, key assumptions; coverage ratio and 45-day-lag/staleness notice; "Not investment advice. Educational/informational only. Not a recommendation. No fiduciary relationship. Consult a licensed adviser." Past/hypothetical-performance caveats.
- **Evidence and operations:** version the analytics engine; deterministic replay; keep every filing, row, correction and parser version; treat documents/model output as untrusted; surface failures and gaps explicitly.

### (c) Most reliable scheduling options, ranked
1. **Windmill (self-hosted, already installed)** - cron + UI + error/recovery handlers, single Postgres.
2. **Prefect or Dagster (self-hosted)** - Prefect for a Python-first pipeline, Dagster for data-asset lineage and quality gates.
3. **OS scheduler (Windows Task Scheduler here)** - simplest, most reliable single-host daily job; add logging/alerting.
4. **Temporal** - only for durable, auditable, long-running workflows.
5. **GitHub Actions scheduled workflow** - non-sensitive public jobs only.
6. **ChatGPT Scheduled Tasks** - notification/summary/research front-end only; cannot reach local/private MCP.
7. **Most reliable overall pattern:** run ingestion/computation on options 1-3, then push a finished daily summary to ChatGPT (or email/Slack) via the **OpenAI API**.

### UNVERIFIED register
- Legal premise that EDGAR 13F filing content is public domain (17 U.S.C. 105) - confirm with counsel.
- Licenses for 13flow, rensider, 13f-dashboard-hosted, SEC13F_Screener, hedge-fund-index, fund-overlap-lab, etf-holdings-analyzer, Stockify - all unconfirmed.
- Exact open vs PRO boundary for vectorbt; AGPL/enterprise boundary for Windmill; edition terms for Kestra: Dagster schedules doc URL.
- OpenBB provider key/term matrix per endpoint; whether Ghostfolio has built-in overlap/13F.
- ChatGPT Developer-mode MCP read-vs-write entitlements per plan; the "MCP disappears after first call" behavior is community-reported.
- Exact count of risk measures in Riskfolio-Lib (docs cite 24 vs 26).
