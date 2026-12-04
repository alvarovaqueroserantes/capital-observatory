"""Map instrument identifiers to a provider price symbol (research source F34).

Reported holdings carry an ISIN/CUSIP/ticker, but a price provider wants its own
symbol. This module stores those mappings locally (preview by default) and can
propose a ticker from the OpenFIGI mapping API. It fetches no prices, places no
order and redistributes nothing; a symbol is a provider key, not an identity or
a filing fact.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from ..storage import connect

SOURCE_USER = "user"
SCHEMES = {"ISIN", "CUSIP", "TICKER", "NAME"}
DEFAULT_PROVIDER = "yahoo"
OPENFIGI_URL = "https://api.openfigi.com/v3/mapping"
OPENFIGI_ENV_KEY = "OPENFIGI_API_KEY"
ID_TYPE_BY_SCHEME = {"ISIN": "ID_ISIN", "CUSIP": "ID_CUSIP"}
YAHOO_SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
USER_AGENT = "capital-observatory-symbols/0.1 (manual research)"
YAHOO_USER_AGENT = "Mozilla/5.0 capital-observatory-symbols/0.1 (manual research)"
REQUEST_TIMEOUT_SECONDS = 20
SEARCH_TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 2_000_000


class SymbolError(ValueError):
    """Raised when a symbol mapping request or response is malformed."""


def _check(scheme: str, identifier: str) -> tuple[str, str]:
    if not scheme or not str(scheme).strip():
        raise SymbolError("scheme is required")
    scheme = str(scheme).strip().upper()
    if scheme not in SCHEMES:
        raise SymbolError(f"scheme must be one of {sorted(SCHEMES)}")
    if not identifier or not str(identifier).strip():
        raise SymbolError("identifier is required")
    text = str(identifier).strip()
    if scheme in {"ISIN", "CUSIP", "TICKER"}:
        text = text.upper()
    return scheme, text


def _row_to_dict(row) -> dict:
    return {
        "scheme": row[0], "identifier": row[1], "symbol": row[2],
        "provider": row[3], "source": row[4], "updated_at": row[5],
    }


def map_symbol(scheme: str, identifier: str, symbol: str, *, provider: str = DEFAULT_PROVIDER,
               source: str = SOURCE_USER, execute: bool = False) -> dict:
    """Preview (default) or store one identifier-to-symbol mapping."""
    scheme, identifier = _check(scheme, identifier)
    if not symbol or not str(symbol).strip():
        raise SymbolError("symbol is required")
    symbol = str(symbol).strip()
    if not provider or not str(provider).strip():
        raise SymbolError("provider is required")
    provider = str(provider).strip().lower()
    if not source or not str(source).strip():
        raise SymbolError("source is required")
    source = str(source).strip()
    result = {
        "source": "F34", "state": "research", "scheme": scheme,
        "identifier": identifier, "symbol": symbol, "provider": provider,
    }
    if not execute:
        return {**result, "status": "preview"}
    with connect() as conn:
        conn.execute(
            """INSERT INTO instrument_symbol(scheme, identifier, symbol, provider,
                                             source, updated_at)
               VALUES (%s, %s, %s, %s, %s, now())
               ON CONFLICT (scheme, identifier, provider) DO UPDATE
                 SET symbol = EXCLUDED.symbol, source = EXCLUDED.source,
                     updated_at = now()""",
            (scheme, identifier, symbol, provider, source),
        )
    return {**result, "status": "stored"}


def resolve_symbol(identifier: str, *, scheme: str | None = None,
                   provider: str | None = None) -> dict | None:
    """Return the first stored mapping for an identifier, or ``None``."""
    if not identifier or not str(identifier).strip():
        raise SymbolError("identifier is required")
    value = str(identifier).strip().upper()
    scheme_value = None
    if scheme is not None and str(scheme).strip():
        scheme_value = str(scheme).strip().upper()
        if scheme_value not in SCHEMES:
            raise SymbolError(f"scheme must be one of {sorted(SCHEMES)}")
    provider_value = str(provider).strip().lower() if provider is not None and str(provider).strip() else None
    with connect() as conn:
        row = conn.execute(
            """SELECT scheme, identifier, symbol, provider, source, updated_at
               FROM instrument_symbol
               WHERE identifier = %s
                 AND (%s::text IS NULL OR scheme = %s)
                 AND (%s::text IS NULL OR provider = %s)
               ORDER BY updated_at DESC, scheme, provider
               LIMIT 1""",
            (value, scheme_value, scheme_value, provider_value, provider_value),
        ).fetchone()
    return None if row is None else _row_to_dict(row)


def list_symbols(scheme: str | None = None) -> list[dict]:
    """Return stored mappings, optionally restricted to one scheme."""
    scheme_value = None
    if scheme is not None and str(scheme).strip():
        scheme_value = str(scheme).strip().upper()
        if scheme_value not in SCHEMES:
            raise SymbolError(f"scheme must be one of {sorted(SCHEMES)}")
    with connect() as conn:
        rows = conn.execute(
            """SELECT scheme, identifier, symbol, provider, source, updated_at
               FROM instrument_symbol
               WHERE (%s::text IS NULL OR scheme = %s)
               ORDER BY scheme, identifier, provider""",
            (scheme_value, scheme_value),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def _post_json(url: str, payload, api_key: str | None = None):
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": USER_AGENT}
    if api_key:
        headers["X-OPENFIGI-APIKEY"] = api_key
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise SymbolError("OpenFIGI response exceeded the size limit")
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SymbolError("OpenFIGI returned invalid JSON") from None


def parse_openfigi_response(payload) -> list[dict]:
    """Reduce an OpenFIGI mapping response to ticker candidates."""
    if not isinstance(payload, list) or not payload:
        return []
    first = payload[0]
    if not isinstance(first, dict):
        return []
    rows = first.get("data") or []
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        candidates.append({
            "ticker": row.get("ticker"),
            "exch_code": row.get("exchCode"),
            "name": row.get("name"),
            "figi": row.get("figi"),
            "security_type": row.get("securityType2"),
        })
    return candidates


def lookup_openfigi(identifier: str, *, scheme: str = "ISIN", api_key: str | None = None,
                    fetch_json=None) -> list[dict]:
    """Look up ticker candidates for an ISIN/CUSIP via the OpenFIGI mapping API."""
    scheme, identifier = _check(scheme, identifier)
    if scheme not in ID_TYPE_BY_SCHEME:
        raise SymbolError("OpenFIGI lookup supports ISIN or CUSIP only")
    payload = [{"idType": ID_TYPE_BY_SCHEME[scheme], "idValue": identifier}]
    try:
        if fetch_json is not None:
            response = fetch_json(OPENFIGI_URL, payload)
        else:
            key = api_key if api_key is not None else os.environ.get(OPENFIGI_ENV_KEY)
            response = _post_json(OPENFIGI_URL, payload, key)
    except urllib.error.HTTPError as exc:
        raise SymbolError(f"OpenFIGI returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError):
        raise SymbolError("OpenFIGI is unreachable") from None
    return parse_openfigi_response(response)


def parse_yahoo_search(payload) -> list[dict]:
    """Reduce a Yahoo Finance search response to provider symbol candidates."""
    if not isinstance(payload, dict):
        return []
    quotes = payload.get("quotes")
    if not isinstance(quotes, list):
        return []
    candidates = []
    for quote in quotes:
        if not isinstance(quote, dict):
            continue
        symbol = quote.get("symbol")
        if not symbol:
            continue
        candidates.append({
            "symbol": str(symbol),
            "quote_type": quote.get("quoteType"),
            "name": quote.get("shortname") or quote.get("longname"),
            "exchange": quote.get("exchange") or quote.get("exchDisp"),
        })
    return candidates


def _get_json_url(url: str):
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": YAHOO_USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT_SECONDS) as response:  # noqa: S310
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise SymbolError("Yahoo search response exceeded the size limit")
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SymbolError("Yahoo search returned invalid JSON") from None


def lookup_yahoo_symbol(identifier: str, *, fetch_json=None) -> list[dict]:
    """Search the price provider (Yahoo) for a symbol by ISIN/CUSIP/ticker/name.

    Read-only: it returns symbol candidates only and fetches no price series.
    """
    if not identifier or not str(identifier).strip():
        raise SymbolError("identifier is required")
    query = urllib.parse.quote(str(identifier).strip())
    url = f"{YAHOO_SEARCH_URL}?q={query}&quotesCount=6&newsCount=0"
    try:
        if fetch_json is not None:
            response = fetch_json(url)
        else:
            response = _get_json_url(url)
    except urllib.error.HTTPError as exc:
        raise SymbolError(f"Yahoo search returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError):
        raise SymbolError("Yahoo search is unreachable") from None
    return parse_yahoo_search(response)


def resolve_or_store(identifier: str, *, scheme: str | None = None,
                     provider: str = DEFAULT_PROVIDER, execute: bool = False) -> dict:
    """Use a stored mapping first, otherwise the top OpenFIGI ticker."""
    if not identifier or not str(identifier).strip():
        raise SymbolError("identifier is required")
    stored = resolve_symbol(identifier, scheme=scheme, provider=provider)
    if stored is not None:
        return {
            "source": "F34", "state": "research", "status": "stored",
            "scheme": stored["scheme"], "identifier": stored["identifier"],
            "symbol": stored["symbol"], "provider": stored["provider"],
        }
    lookup_scheme = str(scheme).strip().upper() if scheme is not None and str(scheme).strip() else "ISIN"
    candidates = lookup_openfigi(identifier, scheme=lookup_scheme)
    if not candidates or not candidates[0].get("ticker"):
        raise SymbolError(f"no OpenFIGI mapping for {lookup_scheme}:{identifier}")
    top = candidates[0]
    if not execute:
        return {
            "source": "F34", "state": "research", "status": "preview",
            "scheme": lookup_scheme, "identifier": str(identifier).strip().upper(),
            "symbol": top["ticker"], "provider": provider,
        }
    return map_symbol(lookup_scheme, identifier, top["ticker"], provider=provider, execute=True)
