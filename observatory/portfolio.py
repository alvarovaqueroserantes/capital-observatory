"""Deterministic, descriptive portfolio analysis over user-supplied holdings.

This module is deliberately **informational only**. It computes reproducible
arithmetic (concentration and disclosed-holding overlap) on holdings a user
provides by hand or CSV. It never ingests broker credentials, never places or
suggests orders, and never produces a target allocation or a buy/sell/hold
recommendation. A 13F overlap means a security appeared in a manager's reported
snapshot; it is not a transaction and it is not a forecast.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .storage import connect

NOT_ADVICE = (
    "Informational and descriptive only. Not investment advice, not a "
    "recommendation, and no fiduciary relationship. Figures are deterministic "
    "arithmetic over supplied inputs and publicly reported snapshots; verify "
    "sources and consult a licensed adviser before acting."
)

METHOD = (
    "Weights are normalised relative values supplied by the user (or derived "
    "from quantity x price / market value). Concentration uses the "
    "Herfindahl-Hirschman Index (HHI = sum of squared weights) and its inverse "
    "effective-N. Overlap is the sum of min(user weight, fund weight) over "
    "identifiers present in both sets (CUSIP preferred, else a normalised "
    "issuer name)."
)

LIMITATIONS = (
    "A 13F is a quarterly, long-only holdings snapshot filed up to 45 days "
    "after quarter-end; it omits shorts, many non-US and non-equity positions "
    "and intra-quarter trading. Identifier matching can miss or wrongly pair "
    "securities. The coverage ratio reports unmatched user weight rather than "
    "implying completeness. Captured evidence is unreviewed until the source "
    "gates in docs/roadmap.md pass."
)


class PortfolioInputError(ValueError):
    """Raised when supplied holdings cannot be normalised deterministically."""


def _to_positive_float(value, field: str) -> float:
    if isinstance(value, bool) or value is None:
        raise PortfolioInputError(f"{field} must be a positive number")
    if isinstance(value, str):
        value = value.strip().replace(",", "")
        if not value:
            raise PortfolioInputError(f"{field} must be a positive number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise PortfolioInputError(f"{field} must be a positive number") from None
    if number <= 0 or number != number or number in (float("inf"), float("-inf")):
        raise PortfolioInputError(f"{field} must be a positive number")
    return number


def _normalize_name(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", value.upper()).strip()


def _holding_key(holding: dict) -> str:
    """Prefer a stable identifier; fall back to a normalised issuer name."""
    for field in ("cusip", "isin", "figi", "ticker", "cik", "lei", "cnpj"):
        value = holding.get(field)
        if value is not None and str(value).strip():
            return f"{field}:{str(value).strip().upper()}"
    name = holding.get("identifier") or holding.get("name") or holding.get("issuer")
    if name is None or not str(name).strip():
        raise PortfolioInputError(
            "each holding needs a cusip, isin, figi, ticker, cik, lei, cnpj, identifier or name"
        )
    return f"name:{_normalize_name(str(name))}"


def holding_key(holding: dict) -> str:
    """Public accessor for the stable per-holding key used across the engine."""
    return _holding_key(holding)


def _holding_value(holding: dict) -> float:
    if holding.get("weight") is not None:
        return _to_positive_float(holding["weight"], "weight")
    if holding.get("market_value") is not None:
        return _to_positive_float(holding["market_value"], "market_value")
    if holding.get("value") is not None:
        return _to_positive_float(holding["value"], "value")
    if holding.get("quantity") is not None and holding.get("price") is not None:
        quantity = _to_positive_float(holding["quantity"], "quantity")
        price = _to_positive_float(holding["price"], "price")
        return quantity * price
    for key, value in holding.items():
        lowered = str(key).lower()
        if (
            lowered in {"amount", "position_value", "marketvalue"}
            or lowered.startswith("value_")
            or lowered.endswith("_value")
        ):
            return _to_positive_float(value, str(key))
    raise PortfolioInputError(
        "each holding needs weight, market_value, value, value_<currency>, or quantity and price"
    )


def normalize_holdings(holdings) -> list[dict]:
    """Validate holdings and return a list of {key, label, weight} summing to 1."""
    if not isinstance(holdings, list) or not holdings:
        raise PortfolioInputError("holdings must be a non-empty list")
    keyed: dict[str, dict] = {}
    for index, holding in enumerate(holdings):
        if not isinstance(holding, dict):
            raise PortfolioInputError(f"holding {index} must be an object")
        key = _holding_key(holding)
        if key in keyed:
            raise PortfolioInputError(f"duplicate holding identifier {key}")
        label = str(
            holding.get("identifier")
            or holding.get("name")
            or holding.get("issuer")
            or key
        ).strip()
        keyed[key] = {"key": key, "label": label, "raw": _holding_value(holding)}
    total = sum(item["raw"] for item in keyed.values())
    if total <= 0:
        raise PortfolioInputError("total holding value must be positive")
    return [
        {"key": item["key"], "label": item["label"], "weight": item["raw"] / total}
        for item in keyed.values()
    ]


def concentration(weights_by_key: dict[str, float], top_n: int = 5) -> dict:
    """Descriptive concentration metrics for a set of normalised weights."""
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1:
        raise PortfolioInputError("top_n must be a positive integer")
    weights = list(weights_by_key.values())
    if not weights or any(weight <= 0 for weight in weights):
        raise PortfolioInputError("weights must be positive")
    total = sum(weights)
    normalized = sorted((weight / total for weight in weights), reverse=True)
    hhi = sum(weight * weight for weight in normalized)
    return {
        "holdings": len(normalized),
        "hhi": round(hhi, 6),
        "effective_n": round(1.0 / hhi, 4) if hhi > 0 else None,
        "top1_weight": round(normalized[0], 6),
        f"top{top_n}_weight": round(sum(normalized[:top_n]), 6),
        "top10_weight": round(sum(normalized[:10]), 6),
    }


def overlap(user_weights: dict[str, float], fund_weights: dict[str, float]) -> dict:
    """Weight overlap (sum of min) between two normalised weight maps."""
    if not user_weights or not fund_weights:
        raise PortfolioInputError("both weight maps are required")
    user_total = sum(user_weights.values())
    fund_total = sum(fund_weights.values())
    if user_total <= 0 or fund_total <= 0:
        raise PortfolioInputError("weight maps must have positive totals")
    matched = sorted(set(user_weights) & set(fund_weights))
    overlap_weight = sum(
        min(user_weights[key] / user_total, fund_weights[key] / fund_total)
        for key in matched
    )
    covered_user = sum(user_weights[key] for key in matched) / user_total
    return {
        "user_covered_weight": round(covered_user, 6),
        "coverage_ratio": round(covered_user, 6),
        "weight_overlap": round(overlap_weight, 6),
        "matched_positions": len(matched),
        "user_positions": len(user_weights),
        "fund_positions": len(fund_weights),
        "matched_keys": matched,
        "unmatched_user_keys": sorted(set(user_weights) - set(fund_weights)),
    }


def analyze_portfolio(
    holdings,
    fund_holdings=None,
    *,
    top_n: int = 5,
    fund_metadata: dict | None = None,
) -> dict:
    """Return a descriptive report; never a recommendation."""
    positions = normalize_holdings(holdings)
    weights = {item["key"]: item["weight"] for item in positions}
    report: dict = {
        "holdings": positions,
        "concentration": concentration(weights, top_n=top_n),
        "method": METHOD,
        "limitations": LIMITATIONS,
        "notice": NOT_ADVICE,
        "is_recommendation": False,
    }
    if fund_holdings is not None:
        fund_positions = normalize_holdings(fund_holdings)
        fund_weights = {item["key"]: item["weight"] for item in fund_positions}
        report["fund"] = {
            "metadata": fund_metadata or {},
            "overlap": overlap(weights, fund_weights),
        }
    return report


def multi_manager_overlap(
    holdings,
    manager_ciks,
    *,
    as_of=None,
    max_managers: int = 5,
) -> dict:
    """Overlap between user holdings and several captured 13F managers (descriptive)."""
    if isinstance(max_managers, bool) or not isinstance(max_managers, int) or not 1 <= max_managers <= 20:
        raise PortfolioInputError("max_managers must be between 1 and 20")
    if isinstance(manager_ciks, (str, bytes)):
        manager_ciks = [manager_ciks]
    if not isinstance(manager_ciks, list) or not manager_ciks:
        raise PortfolioInputError("manager_ciks must be a non-empty list")
    if len(manager_ciks) > max_managers:
        raise PortfolioInputError(f"at most {max_managers} manager_ciks are allowed")
    seen: list[str] = []
    for cik in manager_ciks:
        if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
            raise PortfolioInputError("each manager CIK must be a positive SEC CIK")
        normalized = str(int(cik))
        if normalized not in seen:
            seen.append(normalized)
    positions = normalize_holdings(holdings)
    weights = {item["key"]: item["weight"] for item in positions}
    managers = []
    for cik in seen:
        try:
            fund = fund_holdings_from_captured_13f(cik, as_of=as_of)
        except PortfolioInputError:
            managers.append({"cik": cik, "status": "no_captured_13f", "overlap": None})
            continue
        fund_weights = {item["key"]: item["weight"] for item in fund["holdings"]}
        managers.append({
            "cik": fund["cik"],
            "status": "ok",
            "overlap": overlap(weights, fund_weights),
            "fund_source": fund["holdings_source"],
        })
    return {
        "user_positions": len(positions),
        "concentration": concentration(weights),
        "managers": managers,
        "method": METHOD,
        "limitations": LIMITATIONS,
        "notice": NOT_ADVICE,
        "is_recommendation": False,
    }


def load_holdings_file(path: str | Path) -> list[dict]:
    """Read holdings from a JSON array or a CSV file (outside the repository)."""
    source = Path(path)
    if not source.is_file():
        raise PortfolioInputError("holdings file does not exist")
    text = source.read_text(encoding="utf-8")
    if source.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PortfolioInputError("holdings JSON is malformed") from exc
        if isinstance(data, dict) and isinstance(data.get("holdings"), list):
            data = data["holdings"]
        if not isinstance(data, list):
            raise PortfolioInputError("holdings JSON must be an array of objects")
        return data
    reader = csv.DictReader(text.splitlines())
    rows = []
    for row in reader:
        rows.append({key: value for key, value in row.items() if value not in ("", None)})
    return rows


def _value_to_float(value) -> float | None:
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def fund_holdings_from_captured_13f(cik: str, as_of=None) -> dict:
    """Load the latest captured 13F holdings for a manager CIK as relative weights.

    Read-only. Returns unreviewed source evidence with relative weights so that
    units recorded in the filing cancel out; it is not a transaction feed.
    """
    if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
        raise PortfolioInputError("cik must be a positive SEC CIK with 1 to 10 digits")
    cik_value = str(int(cik))
    pattern = f"%/data/{cik_value}/%"
    query = """
        WITH candidate AS (
            SELECT dv.document_version_id, dv.period_end_at, dv.public_at
            FROM document d
            JOIN document_version dv USING(document_id)
            WHERE d.source_id = 'F01'
              AND d.canonical_url LIKE %s
              AND dv.period_end_at IS NOT NULL
              AND (%s::timestamptz IS NULL OR dv.public_at <= %s)
              AND EXISTS (
                  SELECT 1 FROM observation o2
                  WHERE o2.document_version_id = dv.document_version_id
                    AND o2.field_name = 'holding_record'
              )
            ORDER BY dv.period_end_at DESC, dv.ingested_at DESC, dv.document_version_id DESC
            LIMIT 1
        )
        SELECT o.parsed_value
        FROM observation o
        JOIN candidate c USING(document_version_id)
        WHERE o.field_name = 'holding_record'
    """
    with connect() as conn:
        rows = conn.execute(query, (pattern, as_of, as_of)).fetchall()
    holdings = []
    for (parsed,) in rows:
        record = parsed
        if isinstance(record, str):
            try:
                record = json.loads(record)
            except json.JSONDecodeError:
                continue
        if not isinstance(record, dict):
            continue
        value = _value_to_float(record.get("value"))
        if value is None or value <= 0:
            continue
        holdings.append(
            {
                "cusip": record.get("cusip"),
                "name": record.get("nameOfIssuer"),
                "market_value": value,
            }
        )
    if not holdings:
        raise PortfolioInputError(
            "no captured F01 13F holdings found for the requested CIK and as-of instant"
        )
    positions = [
        {"key": _holding_key(item), "label": item.get("name") or item.get("cusip"),
         "raw": item["market_value"]}
        for item in holdings
    ]
    merged: dict[str, dict] = {}
    for item in positions:
        bucket = merged.setdefault(
            item["key"], {"key": item["key"], "label": item["label"], "raw": 0.0}
        )
        bucket["raw"] += item["raw"]
    total = sum(item["raw"] for item in merged.values())
    normalized = [
        {"key": item["key"], "label": item["label"], "weight": item["raw"] / total}
        for item in merged.values()
    ]
    return {
        "cik": cik_value,
        "as_of": as_of,
        "holdings": normalized,
        "holdings_source": (
            "captured F01 13F holding_record observations; unreviewed; a holding "
            "snapshot, not a transaction"
        ),
        "notice": NOT_ADVICE,
    }
