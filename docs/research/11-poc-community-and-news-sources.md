# Research 11 — Community, forum and news sources for discovery

**Reviewed:** 2026-10-05. **Status:** sourced internet research, not tested integrations. Community material enters only as a **discovery lead**: it must never be promoted to a filing fact, and it must keep its source URL, timestamp, minimal quote and sentiment separate from the official-facts layer. Anything not confirmed against a primary source is marked UNVERIFIED.

## 1. Forums, communities and social sources

| Source | URL / route | Access | Free? | Rate limits | Historical depth | ToS / copyright risk | Fit |
|---|---|---|---|---|---|---|---|
| Reddit (r/investing, r/wallstreetbets, r/stocks, r/SecurityAnalysis, r/ValueInvesting...) | `oauth.reddit.com` official Data API | OAuth2 app; JSON | Free tier yes | **100 QPM per OAuth client id**, averaged over ~10 min; unauthenticated blocked | Live only; old data via archives | **High.** Data API Terms forbid commercial use, selling, sublicensing, monetizing, redistributing content/data without a separate agreement | Medium (live), High via archives |
| Arctic Shift (Pushshift successor) | https://arctic-shift.photon-reddit.com; dumps via `ArthurHeitmann/arctic_shift`; MCP `brayanguinand/arctic-shift-mcp` | REST + monthly dumps | Yes | Dynamic, load-based; 429 with `X-RateLimit-Reset`; dumps for bulk | **Excellent** - Reddit archive (coverage reported to ~Feb 2026 per MCP repo) | Inherits Reddit terms; no uptime guarantee | High for discovery |
| PullPush (2nd Pushshift successor) | https://pullpush.io | REST | Yes | UNVERIFIED | Reddit historical | UNVERIFIED; Cloudflare-gated | Medium (unreliable) |
| Bogleheads forum (phpBB) | https://www.bogleheads.org/forum/feed | RSS | Yes | Cloudflare-protected; bots blocked | Live only | phpBB terms: posts (c) authors, personal use; CF makes scraping fragile | Medium |
| Wall Street Oasis | wallstreetoasis.com/forums | HTML only | Yes to read | none published | Live | ToS page 404s - treat as unlicensed - UNVERIFIED | Low |
| StockTwits | `api.stocktwits.com/developers` | REST (closed) | **No** - not accepting new registrations | n/a | 16 years, partner feed only | Enterprise/partner license; scraping violates ToS | Enterprise only |
| Seeking Alpha | seekingalpha.com (internal `api/v3`) | HTML/internal JSON | No official API | n/a | Articles to ~2009 | **High.** ToS 5-6 forbid scraping, indexing, data mining, republishing, derivative works | Avoid / license |
| Hacker News | Firebase API; Algolia `https://hn.algolia.com/api/v1/search`; RSS | Public REST | Yes | No key; soft limits UNVERIFIED | **Full archive** 35M+ comments since 2006 | Low - public API intended for this | **Very high** |
| Substack / newsletters | `/<pub>/feed` RSS; unofficial clients | RSS + undocumented JSON | Yes | Polite use | Varies by pub | Content (c) writers; Substack ToS restricts scraping - UNVERIFIED | Medium-high via RSS |
| X / Twitter finance | `developer.x.com` | REST | Free tier only | Free ~1,500 posts/mo, no historical search; Basic $200/mo; Pro $5,000/mo | Full-archive = Enterprise | **High.** Redistribution limited to IDs, <=1.5M IDs/30 days, <=500 objects/user/day | Low (free) |
| ValuePickr (India) | https://forum.valuepickr.com/latest.json | Public JSON (Discourse) | Yes | Standard Discourse | ~588,395 posts, 53k users, since 2016 (verified) | Discourse public data; text (c) authors | **Very high** |
| Xueqiu / Snowball (China) | xueqiu.com; unofficial `uname-yang/pysnowball` | Unofficial/login+cookies | No official API | n/a | Articles/comments | **High/UNVERIFIED**; PRC data rules; scraper legal risk | Low-medium |
| Discourse forums generally | `/<instance>/latest.json` | Public JSON | Usually | standard | instance-dependent | depends on instance terms | High (pattern reuse) |

Notes: Reddit free tier confirmed at 100 QPM/OAuth client id averaged over a 10-min window. Pushshift was cut off in 2023; Arctic Shift is the practical archival route and recommends monthly dumps over the API for bulk. Seeking Alpha has no first-party public API.

## 2. Open-source tools and datasets

| Tool / dataset | URL | Route | Free? | Notes | Fit |
|---|---|---|---|---|---|
| FinBERT (ProsusAI) | https://huggingface.co/ProsusAI/finbert | HF model | Yes | ~4.5M downloads; tone classifier | High |
| finbert-tone / -esg / -pretrain | https://huggingface.co/yiyanghkust/finbert-tone | HF | Yes | Tone 1.2M dl | High |
| FinGPT | https://github.com/AI4Finance-Foundation/FinGPT | Repo + HF models | Yes | Open financial LLMs | High |
| FinNLP | https://github.com/AI4Finance-Foundation/FinNLP | Repo | Yes | Loaders for Reddit, StockTwits, Seeking Alpha, Twitter news; scraping-based -> ToS risk | Medium |
| FinRobot / FinRAG | https://github.com/AI4Finance-Foundation/FinRobot | Repo | Yes | Agent + RAG scaffolding | Medium |
| PRAW (Reddit) | https://github.com/praw-dev/praw | Python | Yes | Official-API wrapper; obey 100 QPM and terms | High |
| Arctic Shift clients | https://pypi.org/project/arcshiftwrap, `brayanguinand/arctic-shift-mcp` | Python/MCP | Yes | No API key; dumps for bulk | High |
| StockTwits clients | `hamx0r/stocktwits`, `khmurakami/pystocktwits` | Python | Yes | Legacy endpoints; registrations closed | Low |
| Substack clients | `NHagar/substack_api`, `jakub-k-slys/substack-api` | Python/TS | Yes | Unofficial | Medium |
| Xueqiu | `uname-yang/pysnowball` | Python | Yes | Unofficial | Low (legal) |
| GDELT 2.0 Doc API | https://gdeltproject.org, `alex9smith/gdelt-doc-api`, `gdeltPyR` | REST/RSS, no key | Yes | Global news 2017->, tone, 65 languages | High |
| HF: Reddit dumps | `fddemarco/pushshift-reddit-comments`, `pushshift-reddit`, `HuggingFaceGECLM/REDDIT_*` | HF datasets | Yes | Frozen Pushshift slices (2023) | Medium |
| HF: fin sentiment | `zeroshot/twitter-financial-news-sentiment`, `TimKoornstra/financial-tweets-sentiment`, `lumen-models/finbert-financial-news-sentiment-dataset` | HF | Yes | Twitter-based training data | Medium |
| NewsAPI | https://newsapi.org | REST | Dev plan only | Dev/test only, not production; no full article text | Low |
| SEC EDGAR (ground-truth disambiguator) | https://www.sec.gov/os/accessing-edgar-data | REST/JSON | Yes | <=10 req/s, declared User-Agent | High (verification, not discovery) |

## 3. Legal / ethical summary (with citations)

- **Reddit - Data API Terms and Developer Terms.** Free tier 100 QPM/OAuth client id (`support.reddithelp.com/hc/en-us/articles/16160319875092`). Commercial-use restriction: cannot access/use Reddit Services and Data "by or on behalf of a business" or in a monetized product; cannot sell, lease, sublicense, monetize, or derive revenues "including from any data derived" (`redditinc.com/policies/developer-terms` 4.1, revised 2026-03-24). Separate agreement required for commercial use, research beyond rate limits, or redistribution (`redditinc.com/policies/data-api-terms`). Pushshift access revoked 2023.
- **Seeking Alpha - Terms of Use.** Content "solely for your personal, non-commercial use"; may not "use, copy, display, sell, license, de-compile, republish... distribute, create derivative works"; explicitly bars robots/spiders/search-retrieval apps to "data mine", "scrape", "harvest" (`seekingalpha.com/page/terms-of-use` 5-6).
- **X - Developer Policy.** Redistribution restricted to IDs, <=1,500,000 Post IDs/30 days, <=500 objects/user/day, non-automated; academic/DSA-Art.40 carve-out; must honor deletions within 24 hours (`developer.x.com/en/developer-terms/agreement-and-policy`).
- **StockTwits.** "We unfortunately won't be accepting new registrations until we have finished our review"; enterprise only (`api.stocktwits.com/developers`).
- **Bogleheads / WSO / Discourse / Xueqiu.** Bogleheads is Cloudflare-protected with bot management; RSS is fragile. WSO ToS page currently 404s - unlicensed. Xueqiu reuse terms UNVERIFIED; scraping likely breaches platform rules and PRC data law.
- **Cross-cutting principles** (align with AGENTS.md): store URLs/IDs + minimal snippets rather than full copies; respect deletions/opt-outs; keep community content as discovery leads only; retain source identifiers, timestamps, hashes, parser versions; honor GDPR/DSA takedown flows.

## 4. Synthesis

### Top 5 free / low-friction sources to start with
1. **Hacker News (Algolia)** - no key, full archive (35M+ comments, 2006->), full-text search, RSS. Lowest legal friction.
2. **Arctic Shift** - the practical Reddit archive (API + bulk dumps, coverage to ~Feb 2026); ingest as leads with Reddit attribution and respect Reddit terms.
3. **ValuePickr (Discourse public JSON)** - verified ~588k posts since 2016; India's premier value-investing forum; trivially pollable.
4. **GDELT 2.0 Doc API** - free, global, multilingual news + tone since 2017; ideal news-context discovery with no key.
5. **FinBERT (ProsusAI) + HF financial-sentiment datasets** - free, offline, no legal exposure; sentiment/tone scoring over the above text.

Runner-up: Substack RSS feeds - free and clean, but per-publication and ToS-fuzzy.

### Top 3 legal risks
1. **Reddit commercial-use and redistribution ban** - the biggest exposure if the project is ever monetized or exports Reddit-derived data. Mitigate: official API within 100 QPM, store IDs/links + minimal snippets, or negotiate a separate agreement; keep archive-derived data internal and attributed.
2. **Seeking Alpha anti-scraping clause** - explicit prohibition on indexing/republishing; do not store or redistribute; seek a license if needed.
3. **X redistribution caps + deletion/Privacy duties** - only IDs (<=1.5M/30 days) redistribute without written permission, plus mandatory deletion compliance (GDPR/DSA, remove within 24 hours). The same deletion-honoring obligation applies to Reddit/StockTwits content.

**Design implication:** keep a strict discovery-lead layer (source URL/ID, timestamp, hash, minimal quote, sentiment score) separate from the official-facts layer (SEC EDGAR), with provenance, amendments and ingestion time stored per the project's rules.
