"""European / UCITS fund-holdings look-through (research source F35).

EDGAR does not cover European funds, so their look-through needs provider or
user-supplied holdings. This module normalizes a holdings schedule to the **same
shape as an N-PORT parse** (``fund`` + ``holdings`` + ``holdings_count``) so the
exposure engine can use it unchanged, and stores it locally. It fetches nothing
and redistributes nothing: user-supplied data is the operator's own.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from ..storage import connect

SOURCE_USER = "user"
SCHEMES = {"ISIN", "TICKER", "NAME"}
MAX_HOLDINGS = 20000


class UcitsError(ValueError):
    """Raised when a UCITS holdings request is malformed."""


def _to_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _first(record: dict, names: tuple[str, ...]):
    for name in names:
        if name in record and record[name] not in (None, ""):
            return record[name]
    lowered = {str(key).lower(): value for key, value in record.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value not in (None, ""):
            return value
    return None


def normalize_holding(record: dict) -> dict | None:
    """Normalize one flexible holdings record to the N-PORT holding shape."""
    if not isinstance(record, dict):
        return None
    name = _first(record, ("name", "Name", "holding", "security", "issuer"))
    isin = _first(record, ("isin", "ISIN"))
    cusip = _first(record, ("cusip", "CUSIP"))
    weight = _to_float(_first(record, ("pct_value", "pct", "weight", "percentage", "weight_pct")))
    value = _to_float(_first(record, ("value", "market_value", "valUSD", "value_usd")))
    if not name and not isin and not cusip:
        return None
    if weight is None and value is None:
        return None
    return {
        "name": str(name).strip() if name else (str(isin) if isin else str(cusip)),
        "isin": str(isin).strip() if isin else None,
        "cusip": str(cusip).strip() if cusip else None,
        "pct_value": weight,
        "value_usd": value,
        "investment_country": _first(record, ("investment_country", "country", "Country")),
        "asset_category": _first(record, ("asset_category", "category", "asset_class", "type")),
    }


def normalize_holdings(holdings: list) -> list[dict]:
    if not isinstance(holdings, list) or not holdings:
        raise UcitsError("holdings must be a non-empty list")
    if len(holdings) > MAX_HOLDINGS:
        raise UcitsError("holdings exceed the configured bound")
    normalized = []
    for record in holdings:
        item = normalize_holding(record)
        if item is not None:
            normalized.append(item)
    if not normalized:
        raise UcitsError("no holding had both an identifier/name and a weight or value")
    return normalized


CANONICAL_FIELDS = ("name", "isin", "cusip", "weight", "value", "country", "category")

_COMMON_HEADERS = {
    "name": ("name", "security name", "holding name", "issuer name"),
    "isin": ("isin", "isin code"),
    "cusip": ("cusip", "cusip number"),
    "weight": ("weight", "weight (%)", "weight pct", "% of net assets", "portfolio weight"),
    "value": ("value", "market value", "value (usd)", "market value (usd)"),
    "country": ("country", "country code", "investment country"),
    "category": ("category", "asset category", "asset class", "sector"),
}


def _header_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().lower()).strip()


_COMMON_HEADER_LOOKUP = {
    _header_key(header): field
    for field, headers in _COMMON_HEADERS.items()
    for header in headers
}


def _check_column_map(column_map) -> dict:
    if not isinstance(column_map, dict) or not column_map:
        raise UcitsError("column_map must be a non-empty object mapping source columns to canonical fields")
    cleaned = {}
    for source, field in column_map.items():
        if not isinstance(source, str) or not source.strip():
            raise UcitsError("column_map source columns must be non-empty strings")
        if field not in CANONICAL_FIELDS:
            raise UcitsError(f"column_map target must be one of {list(CANONICAL_FIELDS)}")
        cleaned[source] = field
    return cleaned


def _apply_column_map(holdings: list, column_map: dict) -> list:
    if not isinstance(holdings, list):
        return holdings
    renamed = []
    for record in holdings:
        if not isinstance(record, dict):
            renamed.append(record)
            continue
        lowered = {_header_key(key): key for key in record}
        out = {}
        for source, field in column_map.items():
            if source in record:
                out[field] = record[source]
                continue
            original = lowered.get(_header_key(source))
            if original is not None:
                out[field] = record[original]
        for key, value in record.items():
            out.setdefault(key, value)
        renamed.append(out)
    return renamed


def _detect_column_map(holdings: list) -> dict:
    for record in holdings:
        if isinstance(record, dict) and record:
            mapping = {}
            for key in record:
                field = _COMMON_HEADER_LOOKUP.get(_header_key(key))
                if field and field not in mapping.values():
                    mapping[key] = field
            return mapping
    return {}


def _generic_adapter(holdings: list, column_map=None) -> list[dict]:
    if column_map:
        return normalize_holdings(_apply_column_map(holdings, _check_column_map(column_map)))
    return normalize_holdings(holdings)


def _column_map_adapter(holdings: list, column_map=None) -> list[dict]:
    return normalize_holdings(_apply_column_map(holdings, _check_column_map(column_map)))


def _auto_adapter(holdings: list, column_map=None) -> list[dict]:
    mapping = _check_column_map(column_map) if column_map else _detect_column_map(holdings)
    if mapping:
        return normalize_holdings(_apply_column_map(holdings, mapping))
    return normalize_holdings(holdings)


ADAPTERS = {
    "generic": _generic_adapter,
    "column_map": _column_map_adapter,
    "auto": _auto_adapter,
}


def available_adapters() -> list[str]:
    """Names of the local normalization adapters, sorted."""
    return sorted(ADAPTERS)


def _resolve_adapter(adapter: str):
    if not isinstance(adapter, str) or adapter not in ADAPTERS:
        raise UcitsError(f"adapter must be one of {available_adapters()}")
    return ADAPTERS[adapter]


PROVIDER_CATALOG: dict[str, dict] = {
    "ishares_csv": {"status": "disabled", "note": "G1 rights review required; not enabled"},
    "vanguard_csv": {"status": "disabled", "note": "G1 rights review required; not enabled"},
    "morningstar": {"status": "disabled", "note": "G1 rights review required; not enabled"},
}


def import_from_provider(name: str, *args, **kwargs):
    """Refuse provider imports: no provider is enabled and nothing is fetched."""
    provider = str(name).strip().lower()
    entry = PROVIDER_CATALOG.get(provider)
    detail = entry["note"] if entry else "provider is not in the catalog"
    known = ", ".join(sorted(PROVIDER_CATALOG)) or "none"
    raise UcitsError(
        f"provider adapter '{name}' is not enabled: {detail}. No network fetch is performed. "
        f"Supply a local holdings file and normalize it with --adapter (local adapters: "
        f"{', '.join(available_adapters())}); known disabled providers: {known}."
    )


def _check(scheme: str, identifier: str) -> tuple[str, str]:
    if not scheme or not str(scheme).strip():
        raise UcitsError("scheme is required")
    scheme = str(scheme).strip().upper()
    if scheme not in SCHEMES:
        raise UcitsError(f"scheme must be one of {sorted(SCHEMES)}")
    if not identifier or not str(identifier).strip():
        raise UcitsError("identifier is required")
    text = str(identifier).strip()
    if scheme in {"ISIN", "TICKER"}:
        text = text.upper()
    return scheme, text


def import_fund_holdings(scheme: str, identifier: str, holdings: list, *,
                         source: str = SOURCE_USER, fund_name: str | None = None,
                         as_of: str | None = None, execute: bool = False,
                         adapter: str = "generic", column_map: dict | None = None) -> dict:
    """Preview (default) or store a normalized fund-holdings schedule (F35)."""
    scheme, identifier = _check(scheme, identifier)
    normalized = _resolve_adapter(adapter)(holdings, column_map=column_map)
    if as_of is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(as_of)):
        raise UcitsError("as_of must be an ISO date (YYYY-MM-DD)")
    if as_of is not None:
        try:
            date.fromisoformat(str(as_of))
        except ValueError:
            raise UcitsError("as_of must be a valid ISO date") from None
    payload = json.dumps(normalized, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    result = {
        "source": "F35", "state": "research", "scheme": scheme, "identifier": identifier,
        "fund_name": fund_name, "as_of": as_of, "holdings_count": len(normalized),
        "content_sha256": digest,
    }
    if not execute:
        return {**result, "status": "preview", "sample": normalized[:3]}
    with connect() as conn:
        conn.execute(
            """INSERT INTO fund_holdings(scheme, identifier, source, as_of, fund_name,
                                         holdings, content_sha256, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, now())
               ON CONFLICT (scheme, identifier, source) DO UPDATE
                 SET as_of = EXCLUDED.as_of, fund_name = EXCLUDED.fund_name,
                     holdings = EXCLUDED.holdings, content_sha256 = EXCLUDED.content_sha256,
                     updated_at = now()""",
            (scheme, identifier, source, as_of, fund_name, payload, digest),
        )
    return {**result, "status": "stored"}


def fund_schedule(scheme: str, identifier: str, source: str | None = None) -> dict:
    """Return a stored schedule in the N-PORT shape used by the exposure engine."""
    scheme, identifier = _check(scheme, identifier)
    with connect() as conn:
        row = conn.execute(
            """SELECT fund_name, as_of, source, holdings
               FROM fund_holdings
               WHERE scheme = %s AND identifier = %s AND (%s::text IS NULL OR source = %s)
               ORDER BY as_of DESC NULLS LAST, updated_at DESC
               LIMIT 1""",
            (scheme, identifier, source, source),
        ).fetchone()
    if row is None:
        raise UcitsError(f"no stored fund holdings for {scheme}:{identifier}")
    fund_name, as_of, source_name, holdings = row
    if isinstance(holdings, str):
        try:
            holdings = json.loads(holdings)
        except json.JSONDecodeError:
            holdings = []
    return {
        "fund": {"name": fund_name, "as_of": str(as_of) if as_of else None, "source": source_name},
        "holdings": holdings,
        "holdings_count": len(holdings),
        "scope": (
            "stored fund-holdings schedule (F35); a snapshot at a date, not a "
            "transaction; user-supplied or provider data under its own terms"
        ),
    }
