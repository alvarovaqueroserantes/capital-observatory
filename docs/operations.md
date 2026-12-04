# Local operations

This is a private prototype. The repository has no credentials. The `.env`, originals, backups, private reports, and encryption key stay outside Git. Do not expose port 8000 beyond localhost.

## Container engine (Podman or Docker)

Scripts do not call `docker` or `podman` directly. They share `scripts/Compose.ps1`, which prefers **Podman when its host CLI is actually connected** (`podman info` succeeds) and otherwise falls back to **Docker**. Force a choice with `$env:CAPITAL_OBSERVATORY_ENGINE = 'podman'` or `'docker'`.

```powershell
pwsh -File scripts/Test-ComposeEngine.ps1   # prints the selected engine without starting the stack
```

On Windows, `podman machine` must be started and its host connection reachable before the scripts pick Podman; otherwise they use Docker so existing workflows keep working. Podman WSL machines cannot be resized after creation (`podman machine set` rejects CPU/memory changes for WSL), so size the machine at `podman machine init` time.

## Start and inspect

On Windows with a running engine (Podman or Docker):

```powershell
pwsh -File scripts/Initialize-Local.ps1 -Start
pwsh -File scripts/Get-ObservatoryStatus.ps1
. scripts/Compose.ps1; Invoke-Compose --env-file .env -f infra/compose.yaml ps
```

Windmill is bound to `http://127.0.0.1:8000`. Its workspace is `capital-observatory`. The collector and PostgreSQL do not publish host ports. A Windmill script `check_collector` returns the two research-state source rows from PostgreSQL through the collector. Its daily schedule `check_collector_daily` runs at 08:00 Europe/Berlin; it checks local service/source state, not new SEC filings. The schedule survived a container restart. `SEC_USER_AGENT` is present only in the ignored `.env`, using the contact approved by the owner. Four bounded R03 archives were downloaded and inspected: one 13F window and Form345 windows for 2025 Q1, 2026 Q1, and 2026 Q2. Only selected filing accessions were imported; no archive-wide history was loaded. Results and limitations are in `docs/research/05-local-upstream-audit.md`. This does not enable F01/F02 or start recurring SEC ingestion. The SEC asks clients to limit automated requests to 10 per second across machines, use efficient requests, and download only what they need.

The source query is read-only. It displays `research`, `enabled`, `paused`, or `blocked_by_terms`, plus its last run and incident. A source in `research` does not imply a healthy feed. F01 and F02 currently report `sample_only`; no source is enabled.

## Local read-only MCP test

The `observatory_mcp` service exposes exactly seventeen bounded read-only tools over the collector: source status; source profile; evidence for one captured SEC accession; evidence available by an as-of instant; locally stored history coverage for F01/F02; search of already captured filing versions by F01/F02, CIK, and availability interval; a point-in-time 13F manager trend; a bounded page of the projected entity graph; an instrument resolver that links a supplied ISIN/CUSIP/ticker/CIK/LEI/CNPJ/name to a captured entity and its captured evidence (`resolve_instrument`); a price-symbol resolver that returns a stored mapping, a price-provider candidate, or an OpenFIGI candidate for an ISIN/CUSIP/ticker/name (`resolve_symbol`); a cited search over captured news/community leads with bm25, cross-lingual semantic or hybrid ranking (`search_leads`); a descriptive overlap between supplied holdings and several captured 13F managers (`get_portfolio_overlap`); a look-through of a registered fund's latest SEC N-PORT to issuer, canonical country and asset-category exposure (`get_fund_exposure`); one combined analysis that merges look-through exposure with issuer-level overlap against chosen 13F managers — a holding that carries an `isin`/`fund_isin` is looked through from its stored F35 (UCITS) schedule and a `fund_cik` from its N-PORT — and, when price symbols are supplied or resolvable from stored ISIN/CUSIP mappings, descriptive risk metrics computed by the same path as `get_portfolio_risk` (`get_portfolio_analysis`); descriptive risk metrics over stored open prices — a holding supplied as `isin`/`cusip` is resolved through its stored F34 mapping (an unmapped one is skipped into `missing`), and any symbol whose overlapping history is insufficient is excluded and reported explicitly; the result also carries per-symbol price provenance (`providers`, `observations`), a `price_sources` list, benchmark provenance and a `method` note (close values are kept as returned; no adjustment policy is recorded) (`get_portfolio_risk`); an evidence-bound opinion (`get_evidence_opinion`); and a passage search over captured original documents (`search_documents`). The analysis tools are read-only projections over captured, unreviewed evidence; they collect nothing and change no state. `get_evidence_opinion` assembles evidence and returns an opinion for the owner's personal use with evidence ids, confidence, assumptions and limitations; any holdings passed as `holdings_json` (a JSON string or an array of holding objects) are resolved to captured entities, matched holdings cite real evidence ids, unmatched holdings are listed explicitly, everything is processed in memory only, and no order is executed. `resolve_instrument` matches an identifier only against locally captured entities: an unmatched identifier stays explicitly unmatched, a match is not a filing fact, and a registered fund such as a UCITS has no SEC look-through here. `search_documents` locates passages and returns their citations; a located passage is not an endorsed fact. Source profiles for F05/F06/F07 and the identity/register sources F19/F28 contain official route, known access/use limits, open gates, and local-record counts only; no political report contents are collected or served. History/search counts describe the local database, never complete source coverage. The service has no database credentials and no collection, sample, write, recommendation, or broker tool. It is reachable only inside Docker's `internal` network and publishes no host port. The `openai_tunnel` sidecar is the only service attached to both `internal` and `egress`; it reads its runtime key from a read-only Compose secret file and makes outbound HTTPS to OpenAI. It forwards MCP requests to the internal MCP address without opening inbound access or using Cloudflare.

```powershell
docker compose --env-file .env -f infra/compose.yaml up -d observatory_mcp
pwsh -File scripts/Test-LocalMcp.ps1
```

The smoke test verifies that the MCP endpoint advertises exactly seventeen read-only tools, walks every page of a 13F accession with more than 100 observations, checks a captured Form 4, and walks every page of the before/at availability queries. Both filing and as-of responses include `next_offset` while `truncated` is true; pass that offset to the same tool until the final page. This is required as the historical archive grows. A successful local smoke test does not prove that ChatGPT has discovered or invoked every tool.

The exposed surface is a contract, not an incidental list. `observatory/mcp_server.py` defines `READ_ONLY_TOOL_NAMES`, and `tests/test_mcp_server.py` asserts that the registered tools equal that set and are all read-only. Adding or removing a tool is a deliberate, reviewed change that must update the constant, the test and this document in the same pull request. The contract must never grow a collection, write, recommendation or broker action without a separate, explicit decision.

### Private/local political-disclosure samples

House (F05), Senate (F06), and OGE (F07) reports use a separate local store. Nothing in these commands downloads or searches a portal. First select one report yourself in its official portal and save only that selected PDF locally. The importer checks the source ID, HTTPS host allowlist, PDF signature, maximum 100 MiB size, SHA-256, and duplicate content. The supplied source URL and optional filing date are kept in the encrypted local manifest; neither they nor the report filename/content are printed.

The store is %LOCALAPPDATA%\CapitalObservatory\private-disclosures. DPAPI protects report bytes and the manifest for the current Windows user, and the store ACL grants access only to that user. It is outside Git, Compose mounts, Postgres, Windmill, the current SEC backup scripts, and the remote MCP. The status command emits only per-source counts. F05/F06/F07 stay research / not_connected; an imported file is labelled unreviewed_sample, not operational coverage.

Smoke-test only synthetic data first:

~~~powershell
pwsh -NoProfile -File scripts/Test-PrivateDisclosureStore.ps1
pwsh -NoProfile -File scripts/Get-PrivateDisclosureStatus.ps1
~~~

Import one PDF after selecting it from its official portal. Run the script with no arguments so it prompts for the source, URL, and local PDF path; this keeps the URL and filename out of PowerShell command history. Keep the official report URL as supplied by that portal. An optional filing date is YYYY-MM-DD.

~~~powershell
pwsh -NoProfile -File scripts/Import-PrivateDisclosure.ps1
~~~

Use F05 with the Clerk host disclosures-clerk.house.gov, F06 with efdsearch.senate.gov, or F07 with the allowlisted OGE hosts. The importer rejects a mismatched host. Get-PrivateDisclosureStatus.ps1 reports only aggregate encrypted-document counts; it does not inspect filing contents.

A local text/OCR probe reads the store in-process: it prefers the PDF text layer and falls back to OCR for scanned pages via PyMuPDF + RapidOCR (optional `.[private-ocr]` extra), returning **aggregate counts only** and never persisting or printing recognized text. A second local probe (`Probe-PrivateDisclosureRows.ps1`) conservatively extracts PTR transaction rows (date, type, literal amount range) into **aggregate counts only** — never person-level content — for local-only review. This is still a capture boundary, not a review or archival system: no scheduled update, cross-document amendment discovery, off-device recovery backup, or hosted analysis interface exists. Losing/resetting the Windows user profile can make DPAPI-encrypted records unrecoverable. The existing SEC backup/upload scripts intentionally do not include this store. A local process running as this same Windows user can decrypt records, so do not expose the store or command outputs to hosted AI, remote tools, or other accounts. See [political-source capture boundary](research/06-political-source-capture.md).

### Connect any MCP client (stdio or loopback HTTP)

The MCP is read-only and needs no tunnel for local use.

- **stdio** (clients that spawn a command, e.g. Claude Desktop): use the wrapper
  `scripts/mcp-stdio.ps1` (Windows) or `scripts/mcp-stdio.sh` (macOS/Linux). It
  runs `docker compose exec -T observatory_mcp python -m observatory.mcp_server --stdio`,
  so the stack must be running.
- **loopback HTTP**: `make mcp-http` (or
  `docker compose --env-file .env -f infra/compose.yaml -f infra/compose.mcp-local.yaml up -d observatory_mcp`)
  publishes the streamable-HTTP MCP at `http://127.0.0.1:8811/mcp`, bound to the
  host loopback only; `make mcp-http-down` closes the port.

Neither path exposes a database credential; the server proxies only read routes
through the internal collector.

### Connect ChatGPT through OpenAI Secure MCP Tunnel

Complete these account steps manually in OpenAI Platform and ChatGPT; do not send credentials in this chat:

1. In [OpenAI Platform tunnel settings](https://platform.openai.com/settings/organization/tunnels), select the intended organization, create a private tunnel, and associate it with the ChatGPT workspace where the app will be used. Tunnel creation requires `Tunnels Read + Manage`; selecting/running the tunnel requires `Tunnels Read + Use`. If the tunnel is not visible in ChatGPT, ask the workspace administrator to associate it with that workspace.
2. Create a dedicated **runtime API key** for the tunnel client in the Platform runtime API keys area with `Tunnels Read + Use`. Do not use an admin key. Keep the tunnel ID and runtime key out of Git, `.env`, and chat.
3. After the local MCP smoke test above passes, on the Windows computer running Docker Desktop, run `pwsh -File scripts/Start-OpenAITunnel.ps1`. Enter the tunnel ID when prompted, then paste the runtime API key into the hidden prompt. The script stores the key outside the repository at `%LOCALAPPDATA%\CapitalObservatory\secrets\openai-runtime-api-key`, restricts the directory and file ACL to the current Windows user, mounts the file read-only into the container as a Compose secret, and supplies only the `file:` reference to `tunnel-client`. The key's value is not passed in container environment variables or command arguments. Keep this trusted Windows account and Docker Desktop installation under your control: administrators or users with Docker control can access container-mounted secrets.
4. The script waits up to 120 seconds for the tunnel client's `/readyz` endpoint to report ready. Compose validates the endpoint's successful HTTP response and does not match status text against the response body. The script reports success only after the container healthcheck passes. If it times out or reports unhealthy, verify the tunnel ID, the runtime key's `Tunnels Read + Use` permission, the tunnel's workspace association, and Docker service status. Review local logs privately; do not paste unreviewed logs or secrets into chat.
5. In ChatGPT, open the private Capital Observatory app through the configured tunnel, open its `...` menu, and select **Refresh** after rebuilding. Open a new chat and verify the seventeen tools: `get_source_status`, `get_source_profile`, `get_filing_evidence`, `get_evidence_as_of`, `get_history_coverage`, `search_filing_evidence`, `get_manager_trend`, `get_graph_edges`, `resolve_instrument`, `resolve_symbol`, `search_leads`, `get_portfolio_overlap`, `get_fund_exposure`, `get_portfolio_analysis`, `get_portfolio_risk`, `get_evidence_opinion`, and `search_documents`. OpenAI documents this refresh flow for developer-mode MCP connections because tool changes do not apply automatically ([Connect and test your plugin](https://developers.openai.com/plugins/deploy/connect-chatgpt)). For a truncated filing or as-of response, ask ChatGPT to continue from the returned `next_offset`; the tool accepts a bounded `offset` up to 100,000. Keep the computer, Docker Desktop, MCP service, and tunnel sidecar running while discovering tools or making calls. The sidecar uses outbound HTTPS; do not add Cloudflare or inbound port forwarding.

The runtime key file must remain in place for container restarts. To retire the connection, stop and remove the `openai_tunnel` container first, then delete `%LOCALAPPDATA%\CapitalObservatory\secrets\openai-runtime-api-key` and revoke the runtime key in OpenAI Platform. Compose file-backed secrets use the host file and Docker Desktop's local mount; the Windows ACL is the local protection boundary, not remote encrypted secret storage.

For an end-user test once the app has been refreshed, start a new chat and enable the Capital Observatory connector; you never need to name a tool or supply pagination tokens — the model selects the tools and should follow `next_offset` when a page is truncated. Try natural questions such as:

- “What SEC information do you hold on Berkshire Hathaway and Tesla? Since which years, what is still unreviewed, and what is sample-only? Show me one older and one recent filing, link the originals, and explain what was knowable on 2025-02-26 — and do not turn a 13F position into a trade.”
- “Find in my captured filings what they say about Apple and cite the document.”
- “What moved in the global market today across my feeds, with the evidence?”
- “Do I overlap with Bridgewater? My holdings are: …”
- “Give me an evidence-bound opinion on my portfolio: …”

Expected behaviour: answers cite original URLs/accession numbers, keep 13F entries as snapshots (not transactions), label unreviewed evidence, distinguish exact from approximate availability, and report source health and limitations.

For manual, one-filing samples, the collector can fetch an exact/latest SEC Form 4/4/A or 13F-HR/13F-HR/A, archive the official full-submission text by SHA-256, and save original XML fragments as unreviewed observations. A 13F's holding rows are positions reported for a period, not purchases or sales. Captures mark the source `sample_only`; they do not schedule requests, approve an event, or activate F01/F02.

```powershell
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli sample-form4 320193
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli filing-evidence 0001140361-26-038307
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli sample-form4 1067983 --accession 0000919574-25-001652
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli sample-form13f 1067983 --accession 0001193125-26-352200
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli import-r03-13f /var/observatory/upstream/sec13f/datasets/01jun2026-31aug2026_form13f/4db97d5652e262de51617971104e06313211de4d092e6bcb5d7bf34ee7efe054.zip 0001193125-26-352200 --window 01jun2026-31aug2026
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli import-r03-form345 /var/observatory/upstream/sec345/datasets/2025q1/37f6b4287df129b88acf0782498540640d055b1c893320877e329945b534a8c2.zip 0000919574-25-001652 --window 2025q1_form345
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli sample-form4 1318605 --accession 0001972928-26-000001
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli import-r03-form345 /var/observatory/upstream/sec345/datasets/2026q1/2026q1_form345-3dcb680593f5829bc951cb0969e858b60fc21a6835b094838218093a849592d6.zip 0001972928-26-000001 --window 2026q1_form345
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli import-r03-form345 /var/observatory/upstream/sec345/datasets/2026q2/11f1b2bbbdcbe6347a34437c02d04202fda0eca1dbb023726e4b56504b802e27.zip 0001104659-26-071970 --window 2026q2_form345
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli evidence-as-of 2026-08-15T04:00:00Z
```

`filing-evidence` shows original SEC URLs, content hashes, distinct filing/availability timestamps, literal fragments, parsed fields, and review flags. `import-r03-13f` and `import-r03-form345` require the exact official original to be captured first, import only the requested accession from the pinned SEC ZIP, retain the archive, record the R03 commit/parser version, and are idempotent. The Form345 importer currently reconciles Form 4/4-A transactions and holdings; it preserves submission, reporting-owner, footnote, signature, and holding rows as unreviewed evidence. It never guesses an amendment predecessor or promotes observations into economic events. Form 4 availability is acceptance plus one minute; 13F uses a filing-date end-of-day New York proxy. Neither is an exact SEC public-release observation. R03 prices can have lower precision than the SEC XML, and discrepancies remain visible.

The authenticated internal POST routes are `/sample/sec-form4` and `/sample/sec-form13f`; read routes include `/evidence/filings/{accession}` and `/evidence/as-of?timestamp={ISO-8601}`. The collector port is not published to the host. Windmill may call a sample route manually, but do not put it on a recurring schedule before approving a watchlist and completing G1–G6. The existing daily Windmill job checks local service/source state only; it does not ingest SEC data.

### Resumable historical 13F pilot

The historical backfill is an explicit, manual research operation. It is hard-limited to the approved F01 managers Berkshire Hathaway (CIK `0001067983`) and Bridgewater Associates (CIK `0001350694`), accepts filing dates from `2013-07-01` onward, retains original SEC submissions/XML, and records observations as unreviewed. It does not activate F01, create a scheduled SEC job, or turn reported holdings into transactions. SEC filings before May 2013 require a separate parser for the legacy ASCII format and are rejected by this command. Requests are paced at 0.2 seconds per request inside this collector process; this local limit is below the SEC's published 10 requests per second ceiling but does not coordinate other machines or processes.

Run the no-write preview first, then execute at most 100 filings per resumable batch:

```powershell
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli backfill-approved-13f --since 2013-07-01 --through 2026-10-04 --batch-size 100
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli backfill-approved-13f --since 2013-07-01 --through 2026-10-04 --batch-size 100 --execute
```

Each successful filing is committed before the next one. Re-running the same command skips already captured accessions; inspect `captured_filings`, `remaining_filings`, and `status` after every run. A result of `sample_only` means the selected originals are stored for research, not that field accuracy or source coverage passed. The 2026-10-04 run found 116 eligible filings for this approved universe, filed 2013-08-13 through 2026-08-14; two were already captured, and the remaining 114 were fetched in resumable batches. The final local F01 set has 235 document versions and 37,370 observations, all unreviewed, with reported periods from 2013-06-30 through 2026-06-30. Preserve this as a bounded historical sample and run the manual original/field review before using it for trends.

### Resumable historical Form 3/4/5 pilot

The F02 backfill is restricted in code to issuer CIKs `0001067983` (Berkshire Hathaway) and `0001318605` (Tesla). It captures each official SEC complete-submission document, SHA-256, filing date, XML report period, parsed ownership/transaction blocks, and acceptance-plus-one-minute availability proxy. Original literals and parsed strings remain unreviewed observations; no event is approved and no Form 4 code is interpreted as a trade recommendation.

The approved 15-year filing-date window was 2011-10-04 through 2026-10-04. The SEC index returned 1,190 candidate accessions. Sixty were already represented locally. The resumable run downloaded 905 additional official originals whose XML issuer CIK matched the approved issuer and durably excluded 225 index candidates whose XML named a different issuer. The local F02 source has 974 stored documents/versions and 7,729 observations because it also includes earlier samples and parser fixtures; all 974 versions remain unreviewed. The matched filing dates returned by `get_history_coverage` span 2011-10-12 through 2026-10-01. Exclusions are recorded as skipped ingestion runs and are included in `get_history_coverage.scope_excluded_filings`; no out-of-scope originals were added by the history run.

Preview or resume the same bounded run with:

```powershell
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli backfill-approved-f02 --since 2011-10-04 --through 2026-10-04 --batch-size 1200
docker compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli backfill-approved-f02 --since 2011-10-04 --through 2026-10-04 --batch-size 1200 --execute
```

The first command is a no-write preview. The second processes at most 2,000 records per run; each filing and each scope exclusion is persisted before continuing. After the completed 2026-10-04 run, the same preview reports no pending candidates. If interrupted, rerun the execute command; existing originals and durable exclusions are skipped. Requests use the collector's 0.2-second process-local pacing and must not be run concurrently from a second collector. This remains a bounded research capture, not a certified or scheduled feed. Source-use rights, parser/field review, amendment links, and G1–G6 remain open.

## Research and analysis commands

Run these in the collector container: `Invoke-Compose --env-file .env -f infra/compose.yaml exec -T collector python -m observatory.cli <command>`. Every source-touching command is preview-by-default and writes only with `--execute`; see `python -m observatory.cli --help`.

| Command | Purpose |
|---|---|
| `manager-trend <cik> [--as-of]` | Point-in-time 13F concentration and quarter-over-quarter changes |
| `forecast <cik> [--max-filings] [--top-n]` | Walk-forward baselines + naive next-quarter 13F weights (no edge claimed) |
| `portfolio-report --holdings FILE [--cik] [--as-of]` | Concentration + disclosed-holding overlap + PIT manager context |
| `opinion --question ... [--cik] [--holdings] [--as-of] [--llm]` | Evidence-bound opinion/recommendation (personal use) |
| `graph-edges [--entity-id] [--as-of] [--limit]` / `graph-summary` | Read-only entity-graph projection |
| `extract-relations [--source F02] [--limit] [--execute]` | Plan or record person→issuer relations from Forms 3/4/5 into the graph |
| `reconcile <F01|F02> <accession>` | Read-only field-reconciliation report and review checklist for one accession |
| `review-queue` / `review-worklist` / `review-summary` | Review queue, risk-ranked worklist, and decision counts |
| `review-decide ...` | Record a human review decision; never auto-approves |
| `promotion-plan <F01|F02> <accession>` | Read-only: which approved observations would become events |
| `promote <F01|F02> <accession> --reviewer NAME` | Promote approved observations into economic events (idempotent, provenance retained) |
| `source-readiness <Fxx>` / `source-gates` | Per-source and fleet-wide gate readiness (G1–G6) with rights notes |
| `source-gate-decide <Fxx> <Gx> --status --evidence --reviewer` | Record a gate decision with evidence; never activates a source |
| `source-activate <Fxx> --reviewer` | Enable a source once all six gates have a passing decision |
| `refresh [--since-days N]` | Capture new approved-universe SEC filings from a recent window (incremental, idempotent) |
| `digest [--hours]` | Source health and recent capture counts |
| `identity-lei <lei> [--execute]` | GLEIF LEI identity (preview by default) |
| `cvm-companies [--limit] [--execute]` | Brazil CVM issuer identities (preview by default) |
| `opendart-filings --corp-code --bgn-de --end-de` | List Korea OpenDART disclosures (read-only; requires `OPENDART_API_KEY`) |
| `discovery-collect --source hn\|gdelt\|valuepickr [--query] [--execute]` | Community/news leads (never facts) |
| `feeds-list [--region] [--language] [--kind]` | List the global multilingual news-feed catalog |
| `feeds-refresh [--region] [--language] [--feed ID] [--google-news Q --gn-language --gn-country] [--execute]` | Fetch worldwide RSS/Atom + Google News as leads (preview by default) |
| `cluster-leads [--language] [--region] [--execute]` | Cluster leads into independent origins (SimHash) |
| `link-leads [--limit] [--execute]` | Link leads to canonical entities (CIK/LEI/CNPJ/name) |
| `search-leads <query> [--language] [--region]` | BM25 search over captured leads with citations |
| `embed-leads [--model] [--limit] [--execute]` | Embed leads (deterministic hashing, or multilingual model via `OBSERVATORY_EMBEDDING_MODEL`) |
| `search-leads-semantic <query> [--language] [--region] [--top-k]` | Cosine / cross-lingual search over lead embeddings |

`manager-trend` and `portfolio-report` are descriptive; `opinion` is the only command that returns a recommendation, and it is bound to evidence ids and the owner's personal use (see [decision 15](research/15-opinion-layer-decision.md)).

The collector image installs the optional `embeddings` extra (fastembed). Run `pwsh -File scripts/Invoke-EmbedLeads.ps1` (default `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`) to embed leads; with `OBSERVATORY_EMBEDDING_MODEL` set, `search-leads-semantic` is **cross-lingual** (a query in one language retrieves leads in any language). The model is cached in the container (`/tmp/hf`).

### Scheduled refresh (Windows)

Once a source's six gates pass it can be enabled with `source-activate <Fxx> --reviewer NAME`. The daily incremental refresh is `scripts/Invoke-SecRefresh.ps1` (or the scheduled-task wrapper `scripts/Run-SecRefreshTask.ps1`, which forces the Docker engine and logs to `data/reports/sec-refresh-task.log`). A Windows Scheduled Task `CapitalObservatory-SecRefresh` runs it daily at 07:00; the Windmill alternative is `refresh_sec` calling the authenticated `POST /collect/refresh`. The refresh is idempotent: it captures only new SEC originals and leaves observations unreviewed.

For **F33 N-PORT fund look-through**, `scripts/Invoke-NportRefresh.ps1` (wrapper `scripts/Run-NportRefreshTask.ps1`, logging to `data/reports/nport-refresh-task.log`) collects every fund on the watchlist over a bounded window; the Windows Scheduled Task `CapitalObservatory-NportRefresh` runs it **weekly (Monday 08:15)**. Add funds with `nport-watch-add`; an **empty watchlist collects nothing**, and the watchlist never activates a source. **Collection depth is configurable without touching the task**: `nport-config --since-days N --max-filings N` stores F33 settings (`nport.since_days` / `nport.max_filings`) that `nport-refresh` uses whenever the flags are omitted, and collection is **incremental** (already-stored filings are skipped).

For **F35 European/UCITS funds**, EDGAR does not cover them, so a local fund-holdings store is used: import a schedule with `fund-holdings-import --isin <ISIN> --file <JSON|CSV> [--adapter generic|column_map|auto] [--column-map '<JSON>'] [--execute]` and look it through with `fund-exposure --isin <ISIN>` (or the MCP `get_fund_exposure(isin=…)`). `--adapter` picks a local normalization path (`generic` is the default flexible reader; `column_map` renames source columns to canonical fields `name/isin/cusip/weight/value/country/category` via a JSON object; `auto` detects common headers and otherwise falls back to `generic`). The MCP `get_fund_exposure` takes **exactly one** of `cik` (SEC N-PORT) or `isin` (stored F35 holdings). User-supplied data is stored locally; **no provider is enabled** — the provider catalog is disabled pending a per-provider G1 rights decision ([research 22](research/22-provider-terms-review.md), [research 23](research/23-ucits-provider-adapters.md)) and the six F35 gates remain open.

For **F34 price symbols**, reported holdings carry an ISIN/CUSIP/ticker while a provider wants its own symbol. `symbol-map --identifier <ID> --symbol <SYM> [--scheme ISIN --provider yahoo --execute]` previews or stores one mapping (read-only unless `--execute`); `symbol-lookup --identifier <ISIN|CUSIP> [--scheme ISIN]` lists OpenFIGI ticker candidates (optional `OPENFIGI_API_KEY`); and `symbol-resolve --identifier <ID> [--scheme ISIN]` returns the stored mapping first, otherwise the top OpenFIGI ticker. `portfolio_analysis` (and the MCP `get_portfolio_analysis`) also consults only the **stored** mappings for held ISIN/CUSIP identifiers when no symbol/ticker is given, so the descriptive risk section can price them offline; it never triggers a network lookup in analysis. No prices are fetched and no source is activated.

## Optional local LLM (GPU)

The `llm` Compose profile adds an Ollama service for local inference used by the opinion and retrieval layers. It is **off by default**, publishes no host port, and requests an NVIDIA GPU, so it starts only when a GPU runtime (`nvidia-container-toolkit`) is configured inside the Podman/Docker VM. Models live in the `llm_models` volume. On this machine (RTX 5070 Laptop, 8 GB) prefer a small quantized model.

```powershell
. scripts/Compose.ps1
Invoke-Compose --env-file .env -f infra/compose.yaml --profile llm up -d llm
Invoke-Compose --env-file .env -f infra/compose.yaml exec -T llm ollama pull llama3.2:3b
```

To draft opinions with it, set `OBSERVATORY_LLM_URL=http://llm:11434` (and optionally `OBSERVATORY_LLM_MODEL`) where you run the CLI, then call `python -m observatory.cli opinion --question ... --llm`. The collector's MCP opinion route stays deterministic and never calls the model implicitly, so private holdings are not sent to the model by default. Client code is in `observatory/llm.py` (internal-host allowlist, size limit). If the GPU runtime is unavailable, omit the profile: the rest of the stack is unaffected.

## Backups

The backup script needs the official `age` binary and creates a private key under the current Windows user's `.capital-observatory` directory. The private key is not in Git or the cloud backup. Keep an offline copy of that key outside this computer; losing both the computer and key makes encrypted backups unrecoverable.

```powershell
pwsh -File scripts/Backup-Local.ps1 -VerifyRestore
pwsh -File scripts/Upload-Backup-Offsite.ps1
pwsh -File scripts/Restore-Offsite-Verify.ps1
```

The backup dumps both `observatory` and `windmill`, archives the original-document folder, encrypts all three, and restores each database into a newly named temporary database to verify it. `Upload-Backup-Offsite.ps1` uploads only encrypted archives plus a non-secret manifest to the configured rclone remote and verifies a read-back SHA-256. `Restore-Offsite-Verify.ps1` downloads that set, checks hashes, decrypts with the local age key, restores isolated databases, and verifies original-document hashes. After the F02 historical run, backup set `20261004-143051` passed isolated local restore, upload/read-back verification, and full off-site restore; all 1,209 originals matched by SHA-256. The age recovery key remains local and still needs separate off-device custody. The configured shared rclone Google Drive client ID emitted its 2026 retirement notice; replace it with an owner-controlled client ID and reauthorize before relying on unattended backups.

At the earlier 2026-10-03 storage measurement, the observatory database was 9.5 MB, Windmill was 20.6 MB, and the original archive covered 11 files at 101.0 MB. The machine reported about 422 GiB free. The one R03 13F ZIP is 100.7 MB compressed and 402.3 MB expanded for 3.83 million rows. After the F01/F02 historical pilots on 2026-10-04, the observatory database measures 74 MB, Windmill 21 MB, and the original-document directory 1,209 files / 190,231,239 bytes. These are measured local pilot sizes, not a full-market 15-year capacity forecast. Windmill's daily health/source-state check is not an SEC collection schedule.

## Source and temporal policy

The schema retains source IDs, native IDs, original links, hashes, document versions, observations, entity links, economic events, claims, review status, and separate economic, reporting, filing, public, first-observed, and ingestion times. `events-as-of` excludes unreviewed versions and those without a demonstrated availability time. The SEC discovery code can inspect the recent submissions index after a source passes gates; it does not turn an index row into a holding or trade.

## Current limitations

- No SEC source is enabled or scheduled for recurring data collection. The F01/F02 watchlist is approved for bounded validation; source-use rights and the representative manual review remain open.
- Accession-scoped R03 imports reconcile selected Form 4/4-A transaction and holding rows. One Tesla sale has a price rounded from `402.197` to `402.2`; a Tesla derivative transaction with code `A` matches the SEC XML fields in the tested comparison; the Berkshire 4/A sample has five of seven holding rows with ownership/footnote mismatches. These are sample findings, not source certification, and all remain unreviewed.
- Resumable backfill coordinators now exist for the approved F01/F02 pilot scopes, and the shared Form 3/4/5 XML parser is implemented. This does not provide source-wide production replay or certify event-level deduplication; the SEC sources remain `research` and `sample_only`.
- Encrypted backup set `20261004-143051` includes the current databases and originals; it was restored locally and from Drive, with SHA-256 checked across 1,209 original files. The key remains on this computer pending separate escrow; the shared Drive client ID needs owner-controlled replacement for unattended backup.
- ChatGPT settings refreshed the app after adding `get_source_profile`. A fresh Spanish chat called it for F05/F06/F07 and returned the catalog periods, zero local report counts, open G1–G6 gates, and no operational-coverage claim. The tool exposes source metadata only; it does not return political report contents. The earlier detailed English/French tests exercised the prior five-tool version. To use stored evidence in a conversation, select or mention Capital Observatory. No scheduled ChatGPT analysis is verified. Windmill currently runs a daily health/source-state check, not a recurring SEC collection.
- The remote MCP's as-of and accession evidence queries are hard-limited to F01/F02. The local acceptance test fails if an as-of page contains another source ID. This protects the private/local boundary if House, Senate, or OGE documents are later stored; no political report is currently stored or exposed.
- The Python suite passes 159 tests with the optional `community-validation` dependency (`pyarrow`) installed; the core suite without it passes 153 and leaves the two community-comparison modules uncollected. This verifies the current bounded pilot implementation, not production extraction across all historical years. R03's sample-integrity report and the 89/89, 997/997, 112/112 13F comparisons are documented in `docs/research/05-local-upstream-audit.md`.
