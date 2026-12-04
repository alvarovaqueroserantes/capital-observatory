# Data and source licensing

This project's **code** is MIT (see [LICENSE](../LICENSE)). It does **not** grant
rights to the data it collects: every source keeps its own terms, and you are
responsible for complying with them for your intended use. This page summarizes
what each source is and how it is used here.

## SEC EDGAR — F01 (13F), F02 (Forms 3/4/5), F33 (N-PORT)

US government filings, publicly available on [EDGAR](https://www.sec.gov/edgar).
The SEC asks automated clients to declare an identifying `User-Agent` (name +
contact email) and to respect its fair-access policy and rate limits. Set
`SEC_USER_AGENT` in `.env`. Store the original filings with their SHA-256 and
link back to the SEC.

## Community and news — F32 and the feed catalog

Discovery **leads** only, never treated as facts: Hacker News (Algolia API),
GDELT 2.0, ValuePickr (Discourse JSON), a curated RSS/Atom catalog and Google
News topic queries. Only the headline, link and a short snippet are stored, with
attribution, and each provider's own terms and rate limits apply. Nothing here is
redistributed.

## Identity — F28 (GLEIF, UK Companies House PSC)

Legal-entity identity under GLEIF's and Companies House's open terms. Used only
to link entities; not a natural-person ownership graph.

## Registers — F18 (Korea OpenDART), F19 (Brazil CVM)

Open-data registries used under their own terms (OpenDART requires a free API
key). Disclosed entities only; not a real-time feed.

## US political disclosures — F05/F06/F07

Covered-person regimes (House, Senate, OGE) with statutory use limits
(5 U.S.C. § 13107(c)) and delayed, range-valued reports. In this project they are
kept **private/local only** and are **never served through the MCP**.

## Open market prices — F34, and UCITS fund holdings — F35

F34 stores **daily-close bars** for descriptive risk metrics only; F35 stores a
normalized **fund-holdings schedule**. Prices are never redistributed and never
place orders. **Yahoo Finance chart JSON** and **Stooq CSV** are open endpoints
tolerated for **private/local research only**; their data must not be
redistributed, and neither is approved for scheduled or commercial collection.
**User-supplied** price and holdings files (the operator's own data) are the
rights-safe default. See the [G1 provider-terms review](research/22-provider-terms-review.md).

## Instrument symbol mapping — OpenFIGI

Mapping a holding's ISIN/CUSIP/FIGI/ticker to a priced symbol uses the
**OpenFIGI mapping API**. FIGI is a public, open standard free to reproduce; the
service's returned third-party identifiers may be restricted and are **not**
redistributed. Used as a private, local mapping aid, not a verified owner or a
filing fact. See the [G1 provider-terms review](research/22-provider-terms-review.md).

## Your data

Nothing here connects to a brokerage, holds account credentials, or places
orders. Do not put personal account exports, private communications, or
credentials in the repository. **User-supplied** prices and fund-holdings files
stay local; the operator is responsible for holding the rights to their content.
