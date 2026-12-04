"""Fund-aware exposure: look through a fund's N-PORT schedule to underlying issuers.

Read-only and research-stage. Given a parsed N-PORT (source F33) this module
aggregates the fund's holdings into issuer, country and asset-category weights,
and combines several funds with a user's direct positions into a single exposure
view. It fetches nothing and writes nothing: callers supply the parsed schedule,
so the same logic works from a live preview or a stored record once F33's gates
pass. A holding snapshot is not a transaction and look-through is only as good as
the fund's own reported schedule.
"""

from __future__ import annotations

import re

from . import countries as countries_module
from . import portfolio as portfolio_engine
from . import risk as risk_module
from .sources import nport as nport_module

MAX_FUNDS = 10


class ExposureError(ValueError):
    """Raised when an exposure request is malformed."""


def _normalize_name(value) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper()).strip()


def _issuer_key(holding: dict) -> str:
    for field in ("cusip", "isin"):
        value = holding.get(field)
        if value is not None and str(value).strip():
            return f"{field}:{str(value).strip().upper()}"
    return f"name:{_normalize_name(holding.get('name'))}"


def issuer_weights(parsed: dict) -> dict[str, dict]:
    """Relative issuer weights from a parsed N-PORT, using pct_value else value."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("holdings"), list):
        raise ExposureError("parsed N-PORT is malformed")
    buckets: dict[str, dict] = {}
    for holding in parsed["holdings"]:
        raw = holding.get("pct_value")
        if raw is None:
            raw = holding.get("value_usd")
        if raw is None or raw <= 0:
            continue
        key = _issuer_key(holding)
        entry = buckets.setdefault(key, {
            "key": key,
            "name": holding.get("name") or key,
            "weight": 0.0,
            "investment_country": holding.get("investment_country"),
            "asset_category": holding.get("asset_category"),
        })
        entry["weight"] += float(raw)
    total = sum(entry["weight"] for entry in buckets.values())
    if total <= 0:
        return {}
    for entry in buckets.values():
        entry["weight"] = round(entry["weight"] / total, 8)
    return buckets


def _aggregate(buckets: dict[str, dict], attribute: str) -> list[dict]:
    totals: dict[str, float] = {}
    for entry in buckets.values():
        if attribute == "investment_country":
            value = countries_module.canonical_country(entry.get(attribute)) or "unknown"
        else:
            value = entry.get(attribute) or "unknown"
        totals[value] = totals.get(value, 0.0) + entry["weight"]
    return [
        {attribute: name, "weight": round(weight, 8)}
        for name, weight in sorted(totals.items(), key=lambda item: item[1], reverse=True)
    ]


def look_through(parsed: dict, top_n: int = 20) -> dict:
    """Issuer, country and asset-category exposure for one fund schedule."""
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ExposureError("top_n must be between 1 and 200")
    buckets = issuer_weights(parsed)
    issuers = sorted(buckets.values(), key=lambda item: item["weight"], reverse=True)
    return {
        "fund": parsed.get("fund"),
        "holdings_count": parsed.get("holdings_count"),
        "issuers": issuers[:top_n],
        "countries": _aggregate(buckets, "investment_country"),
        "asset_categories": _aggregate(buckets, "asset_category"),
        "scope": (
            "look-through of a fund's reported N-PORT schedule; a period-end "
            "snapshot and only as complete as the fund's own filing"
        ),
        "notice": portfolio_engine.NOT_ADVICE,
        "is_recommendation": False,
    }


def _add(bucket: dict, key: str, name, weight: float) -> None:
    entry = bucket.setdefault(key, {"key": key, "name": name or key, "weight": 0.0})
    entry["weight"] += weight


def _exposure_buckets(holdings, fund_schedules: dict):
    if isinstance(fund_schedules, dict) and len(fund_schedules) > MAX_FUNDS:
        raise ExposureError(f"at most {MAX_FUNDS} fund schedules are allowed")
    positions = portfolio_engine.normalize_holdings(holdings)
    raw_by_key = {portfolio_engine.holding_key(holding): holding for holding in holdings}
    issuers: dict[str, dict] = {}
    countries: dict[str, dict] = {}
    categories: dict[str, dict] = {}
    uncovered: list[dict] = []
    looked_through = 0
    for position in positions:
        raw = raw_by_key.get(position["key"], {})
        explicit_key = str(
            raw.get("fund_cik") or raw.get("fund_isin") or raw.get("fund_id")
            or raw.get("isin") or ""
        ).strip()
        lookup_keys: list[str] = []
        for field in ("fund_cik", "fund_isin", "fund_id", "isin", "cusip"):
            value = raw.get(field)
            if value is not None and str(value).strip():
                key = str(value).strip().upper()
                if key not in lookup_keys:
                    lookup_keys.append(key)
        parsed = None
        for key in lookup_keys:
            candidate = (fund_schedules or {}).get(key)
            if candidate:
                parsed = candidate
                break
        if parsed is not None:
            buckets = issuer_weights(parsed)
            if buckets:
                looked_through += 1
                for entry in buckets.values():
                    weight = position["weight"] * entry["weight"]
                    _add(issuers, entry["key"], entry["name"], weight)
                    _add(
                        countries,
                        countries_module.canonical_country(entry.get("investment_country")) or "unknown",
                        None,
                        weight,
                    )
                    _add(categories, entry.get("asset_category") or "unknown", None, weight)
                continue
        if explicit_key:
            uncovered.append({
                "label": position["label"], "weight": position["weight"],
                "fund_key": explicit_key, "fund_cik": raw.get("fund_cik"),
                "fund_isin": raw.get("fund_isin") or raw.get("isin"),
                "reason": "no holdings schedule provided for this fund",
            })
            continue
        _add(issuers, position["key"], position["label"], position["weight"])
        _add(countries, "direct/unknown", None, position["weight"])
        _add(categories, "direct/unknown", None, position["weight"])
    return positions, looked_through, issuers, countries, categories, uncovered


def _ranked(bucket: dict, total: float, top_n: int | None = None) -> list[dict]:
    items = [
        {**entry, "weight": round(entry["weight"] / total, 8)}
        for entry in sorted(bucket.values(), key=lambda item: item["weight"], reverse=True)
    ]
    return items[:top_n] if top_n else items


def portfolio_exposure(holdings, fund_schedules: dict, top_n: int = 20) -> dict:
    """Combine direct positions and fund look-through into one exposure view.

    ``fund_schedules`` maps a fund CIK to an already parsed N-PORT (see
    ``nport.parse_nport``); positions marked with ``fund_cik`` are looked through.
    """
    positions, looked_through, issuers, countries, categories, uncovered = _exposure_buckets(
        holdings, fund_schedules
    )
    total = sum(item["weight"] for item in issuers.values()) or 1.0
    return {
        "positions": len(positions),
        "looked_through_positions": looked_through,
        "issuers": _ranked(issuers, total, top_n),
        "countries": _ranked(countries, total),
        "asset_categories": _ranked(categories, total),
        "coverage_ratio": round(1 - sum(item["weight"] for item in uncovered), 8),
        "uncovered": uncovered,
        "method": (
            "direct positions plus fund look-through; fund weight is spread over its "
            "reported issuers by their relative schedule weight"
        ),
        "notice": portfolio_engine.NOT_ADVICE,
        "is_recommendation": False,
    }


def portfolio_issuer_weights(holdings, fund_schedules: dict) -> dict[str, float]:
    """Issuer-level weights (sum 1) for a portfolio, including fund look-through."""
    _positions, _looked, issuers, _c, _cat, _u = _exposure_buckets(holdings, fund_schedules)
    total = sum(item["weight"] for item in issuers.values()) or 1.0
    return {key: entry["weight"] / total for key, entry in issuers.items()}


def manager_overlap(holdings, fund_schedules, manager_ciks, *, as_of=None,
                    max_managers: int = 5) -> dict:
    """Issuer-level overlap between the look-through portfolio and captured 13F managers."""
    if isinstance(max_managers, bool) or not isinstance(max_managers, int) or not 1 <= max_managers <= 20:
        raise ExposureError("max_managers must be between 1 and 20")
    if isinstance(manager_ciks, (str, bytes)):
        manager_ciks = [manager_ciks]
    if not isinstance(manager_ciks, list) or not manager_ciks:
        raise ExposureError("manager_ciks must be a non-empty list")
    if len(manager_ciks) > max_managers:
        raise ExposureError(f"at most {max_managers} manager_ciks are allowed")
    seen: list[str] = []
    for cik in manager_ciks:
        if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
            raise ExposureError("each manager CIK must be a positive SEC CIK")
        normalized = str(int(cik))
        if normalized not in seen:
            seen.append(normalized)
    user_weights = portfolio_issuer_weights(holdings, fund_schedules)
    managers = []
    for cik in seen:
        try:
            fund = portfolio_engine.fund_holdings_from_captured_13f(cik, as_of=as_of)
        except portfolio_engine.PortfolioInputError:
            managers.append({"cik": cik, "status": "no_captured_13f", "overlap": None})
            continue
        fund_weights = {item["key"]: item["weight"] for item in fund["holdings"]}
        managers.append({
            "cik": fund["cik"], "status": "ok",
            "overlap": portfolio_engine.overlap(user_weights, fund_weights),
            "fund_source": fund["holdings_source"],
        })
    return {
        "user_issuers": len(user_weights),
        "managers": managers,
        "method": (
            "issuer-level overlap between the look-through portfolio and each "
            "manager's reported 13F snapshot (sum of min weights)"
        ),
        "notice": portfolio_engine.NOT_ADVICE,
        "is_recommendation": False,
    }


def fund_exposure(cik, top_n: int = 20, fetch_json=None, fetch_bytes=None,
                  use_captured: bool = False) -> dict:
    """Fetch a fund's latest N-PORT schedule and return its look-through exposure.

    With ``use_captured`` the schedule is read from stored F33 evidence instead of
    a live SEC fetch.
    """
    if use_captured:
        schedule = {"filing": {"source": "captured"}, "parsed": nport_module.captured_fund_schedule(cik)}
    else:
        schedule = nport_module.latest_fund_schedule(
            cik, fetch_json=fetch_json, fetch_bytes=fetch_bytes
        )
    return {
        "source": "F33",
        "state": "research",
        "status": "preview",
        "data_source": "captured" if use_captured else "live",
        "filing": schedule["filing"],
        **look_through(schedule["parsed"], top_n=top_n),
    }


def portfolio_analysis(holdings, *, manager_ciks=None, fund_schedules=None,
                       as_of=None, top_n: int = 20, benchmark: str | None = None,
                       resolve_symbols: bool = True) -> dict:
    """One cited result: look-through exposure plus issuer-level manager overlap.

    Combines direct positions and fund look-through (positions marked with
    ``fund_cik`` and resolved through ``fund_schedules``) into concentration,
    country/category exposure and per-manager overlap, with explicit coverage and
    evidence references. Descriptive only.

    With ``resolve_symbols`` (default) holdings that carry no ``symbol``/``ticker``
    but do carry an ``isin`` or ``cusip`` may be priced through their **stored**
    F34 mapping; no network lookup is performed here.
    """
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ExposureError("top_n must be between 1 and 200")
    schedules = fund_schedules or {}
    positions, looked, issuers, countries, categories, uncovered = _exposure_buckets(
        holdings, schedules
    )
    total = sum(item["weight"] for item in issuers.values()) or 1.0
    issuer_weights = {key: entry["weight"] / total for key, entry in issuers.items()}
    gross_weights = {key: abs(weight) for key, weight in issuer_weights.items() if weight != 0}
    result: dict = {
        "method": (
            "direct positions plus fund look-through; fund weight is spread over its "
            "reported issuers by their relative schedule weight"
        ),
        "positions": len(positions),
        "looked_through_positions": looked,
        "concentration": (
            portfolio_engine.concentration(gross_weights, top_n=min(top_n, 10))
            if gross_weights else None
        ),
        "issuers": _ranked(issuers, total, top_n),
        "countries": _ranked(countries, total),
        "asset_categories": _ranked(categories, total),
        "coverage_ratio": round(1 - sum(item["weight"] for item in uncovered), 8),
        "uncovered": uncovered,
        "manager_overlap": [],
        "evidence_refs": [],
        "notice": portfolio_engine.NOT_ADVICE,
        "is_recommendation": False,
    }

    refs: list[dict] = []
    for position in positions:
        raw = next((h for h in holdings
                    if isinstance(h, dict) and portfolio_engine.holding_key(h) == position["key"]), {})
        fund_cik = str(raw.get("fund_cik") or "").strip()
        if fund_cik:
            refs.append({"id": f"fund:{fund_cik}", "kind": "nport_schedule", "source_id": "F33"})
        elif str(raw.get("fund_isin") or raw.get("fund_id") or raw.get("isin") or "").strip():
            identifier = str(
                raw.get("fund_isin") or raw.get("fund_id") or raw.get("isin")
            ).strip().upper()
            refs.append({"id": f"fund:{identifier}",
                         "kind": "fund_holdings", "source_id": "F35"})

    if manager_ciks:
        overlap = manager_overlap(holdings, schedules, manager_ciks, as_of=as_of)
        result["manager_overlap"] = overlap["managers"]
        for manager in overlap["managers"]:
            refs.append({"id": f"manager:{manager['cik']}", "kind": "13f_snapshot", "source_id": "F01"})

    # Delegate to the single risk path so the embedded result matches a direct
    # `get_portfolio_risk` call: it resolves an isin/cusip holding through its
    # stored F34 mapping, records an unresolvable one in `missing`, keeps the
    # coverage denominator honest and reports price provenance.
    if resolve_symbols:
        risk_holdings = [
            holding for holding in holdings
            if isinstance(holding, dict)
            and any(holding.get(field) for field in ("symbol", "ticker", "isin", "cusip"))
        ]
    else:
        risk_holdings = [
            holding for holding in holdings
            if isinstance(holding, dict) and (holding.get("symbol") or holding.get("ticker"))
        ]
    if risk_holdings:
        try:
            result["risk"] = risk_module.portfolio_risk(risk_holdings, benchmark=benchmark)
            refs.append({"id": "prices:F34", "kind": "prices", "source_id": "F34"})
        except risk_module.RiskError as exc:
            result["risk"] = {"status": "error", "error": str(exc)}
    else:
        result["risk"] = None

    result["evidence_refs"] = refs
    return result


def fund_exposure_identifier(scheme, identifier, top_n: int = 20) -> dict:
    """Look through a stored F35 fund-holdings schedule by identifier (e.g. ISIN)."""
    from .sources import ucits

    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 200:
        raise ExposureError("top_n must be between 1 and 200")
    try:
        schedule = ucits.fund_schedule(scheme, identifier)
    except ucits.UcitsError as exc:
        if "no stored fund holdings" not in str(exc):
            raise
        return {
            "source": "F35",
            "state": "research",
            "status": "uncovered",
            "scheme": str(scheme).strip().upper(),
            "identifier": str(identifier).strip().upper(),
            "reason": str(exc),
            "issuers": [],
            "countries": [],
            "asset_categories": [],
            "notice": portfolio_engine.NOT_ADVICE,
            "is_recommendation": False,
        }
    return {
        "source": "F35",
        "state": "research",
        "status": "preview",
        "data_source": "captured",
        "filing": {"source": schedule["fund"].get("source"), "as_of": schedule["fund"].get("as_of")},
        **look_through(schedule, top_n=top_n),
        "scope": schedule.get("scope") or "stored user-supplied fund-holdings schedule (F35)",
    }
