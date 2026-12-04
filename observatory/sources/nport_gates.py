"""Gate evidence for SEC N-PORT (F33): field quality, temporal delay and identity.

This module produces the **measurements** a human needs to decide F33's gates; it
never marks a gate passed. Recording a decision stays an explicit, evidence-linked
action via the gate register (``source-gate-decide``). It reads parsed N-PORT
documents and writes nothing.

- **G2 field quality:** required fields, identifier presence, non-negative values
  and whether reported percentages are internally consistent (sum near 100).
- **G3 temporal:** the filing date must be after the reported period (a delay),
  and the report period must be present.
- **G4 identity:** the fund's series/class identifiers are present and holdings
  carry a CUSIP or ISIN at a measurable rate.
"""

from __future__ import annotations

DEFAULT_TOLERANCE = 1.0
MAX_FUNDS = 10


class GateEvidenceError(ValueError):
    """Raised when a gate-evidence request is malformed."""


def check_field_quality(parsed: dict, tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """G2 evidence for one parsed N-PORT schedule.

    Negative values and a percentage sum away from 100 are **metrics**, not
    errors: they are legitimate for funds that hold shorts, derivatives or
    leverage (gross exposure above net). ``clean`` reflects only the true
    missing-field problems (name, identifier, value).
    """
    holdings = parsed.get("holdings")
    if not isinstance(holdings, list) or not holdings:
        raise GateEvidenceError("parsed N-PORT has no holdings to check")
    problems = {"missing_name": 0, "missing_identifier": 0, "missing_value": 0}
    negatives = 0
    pct_sum = 0.0
    pct_present = 0
    for holding in holdings:
        if not holding.get("name"):
            problems["missing_name"] += 1
        if not (holding.get("cusip") or holding.get("isin")):
            problems["missing_identifier"] += 1
        value = holding.get("value_usd")
        pct = holding.get("pct_value")
        if value is None and pct is None:
            problems["missing_value"] += 1
        if (value is not None and value < 0) or (pct is not None and pct < 0):
            negatives += 1
        if pct is not None:
            pct_sum += pct
            pct_present += 1
    return {
        "holdings": len(holdings),
        "problems": problems,
        "metrics": {
            "negative_values": negatives,
            "pct_sum": round(pct_sum, 4),
            "pct_within_tolerance": pct_present == 0 or abs(pct_sum - 100.0) <= tolerance,
            "tolerance": tolerance,
        },
        "clean": not any(problems.values()),
    }


def check_temporal(filing: dict) -> dict:
    """G3 evidence: the report period exists and the filing is delayed from it."""
    report_date = filing.get("report_date")
    filing_date = filing.get("filing_date")
    return {
        "report_date": report_date,
        "filing_date": filing_date,
        "report_period_present": bool(report_date),
        "filing_after_period": bool(report_date and filing_date and filing_date > report_date),
    }


def check_identity(parsed: dict) -> dict:
    """G4 evidence: fund series/class identifiers and holding identifier rate."""
    fund = parsed.get("fund") or {}
    holdings = parsed.get("holdings") or []
    with_identifier = sum(1 for h in holdings if h.get("cusip") or h.get("isin"))
    ratio = round(with_identifier / len(holdings), 4) if holdings else 0.0
    return {
        "series_id": bool(fund.get("series_id")),
        "class_id": bool(fund.get("class_id")),
        "series_name": bool(fund.get("series_name")),
        "holdings_with_identifier_ratio": ratio,
    }


def evaluate_fund(parsed: dict, filing: dict, tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """Run the G2/G3/G4 checks for one fund schedule."""
    return {
        "series_name": (parsed.get("fund") or {}).get("series_name"),
        "accession": filing.get("accession"),
        "G2_field_quality": check_field_quality(parsed, tolerance),
        "G3_temporal": check_temporal(filing),
        "G4_identity": check_identity(parsed),
    }


def classify_fund(parsed: dict, tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """Classify a fund by its dominant asset category for stratified evidence."""
    holdings = parsed.get("holdings") or []
    weights: dict[str, float] = {}
    negatives = 0
    pct_sum = 0.0
    for holding in holdings:
        category = holding.get("asset_category") or "unknown"
        value = holding.get("value_usd")
        pct = holding.get("pct_value")
        magnitude = abs(pct) if pct is not None else (abs(value) if value is not None else 0.0)
        weights[category] = weights.get(category, 0.0) + magnitude
        if (value is not None and value < 0) or (pct is not None and pct < 0):
            negatives += 1
        if pct is not None:
            pct_sum += pct
    total = sum(weights.values()) or 1.0
    dominant = max(weights, key=weights.get) if weights else "unknown"
    return {
        "dominant_asset_category": dominant,
        "asset_categories": {
            key: round(value / total, 4)
            for key, value in sorted(weights.items(), key=lambda item: item[1], reverse=True)
        },
        "has_negatives": negatives > 0,
        "gross_pct_sum": round(pct_sum, 4),
        "uses_leverage": abs(pct_sum - 100.0) > tolerance,
    }


def stratified_summary(per_fund: list[dict]) -> dict:
    """Group per-fund checks by dominant asset category (evidence, no decision)."""
    if not per_fund:
        raise GateEvidenceError("no fund evaluations to summarize")
    groups: dict[str, dict] = {}
    for item in per_fund:
        category = (item.get("classification") or {}).get("dominant_asset_category", "unknown")
        group = groups.setdefault(
            category, {"funds": 0, "G2_clean": 0, "G3_ok": 0, "G4_ok": 0}
        )
        group["funds"] += 1
        if item["G2_field_quality"]["clean"]:
            group["G2_clean"] += 1
        temporal = item["G3_temporal"]
        if temporal["report_period_present"] and temporal["filing_after_period"]:
            group["G3_ok"] += 1
        identity = item["G4_identity"]
        if identity["series_id"] and identity["holdings_with_identifier_ratio"] >= 0.99:
            group["G4_ok"] += 1
    return {
        "categories": groups,
        "category_count": len(groups),
        "base": summarize(per_fund),
    }


def summarize(per_fund: list[dict]) -> dict:
    """Aggregate per-fund checks into a single evidence summary (no gate decision)."""
    if not per_fund:
        raise GateEvidenceError("no fund evaluations to summarize")
    field_bad = sum(
        1 for item in per_fund
        if not item["G2_field_quality"]["clean"]
    )
    temporal_bad = sum(
        1 for item in per_fund
        if not (item["G3_temporal"]["report_period_present"]
                and item["G3_temporal"]["filing_after_period"])
    )
    min_ratio = min(
        item["G4_identity"]["holdings_with_identifier_ratio"] for item in per_fund
    )
    missing_series = sum(1 for item in per_fund if not item["G4_identity"]["series_id"])
    return {
        "funds": len(per_fund),
        "G2_field_quality": {
            "funds_with_problems": field_bad,
            "ok": field_bad == 0,
        },
        "G3_temporal": {
            "funds_without_delay_or_period": temporal_bad,
            "ok": temporal_bad == 0,
        },
        "G4_identity": {
            "min_holdings_with_identifier_ratio": min_ratio,
            "funds_missing_series_id": missing_series,
            "ok": min_ratio >= 0.99 and missing_series == 0,
        },
        "note": (
            "measurements only; gate decisions are recorded separately with "
            "source-gate-decide and never inferred from this summary"
        ),
    }
