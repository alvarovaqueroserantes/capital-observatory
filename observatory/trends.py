"""Deterministic, point-in-time features over captured 13F evidence.

Read-only. Every figure is computed only from filings whose reported period and
public availability are on or before the requested ``as_of`` instant, so a later
correction or backfill cannot leak into an earlier cut. A 13F is a delayed
holdings snapshot, not a transaction, and these features are descriptive
building blocks for analysis, not recommendations on their own.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

from .storage import connect

TREND_SCOPE = (
    "captured F01 13F holding_record observations; unreviewed; a quarter-end "
    "holding snapshot is not a transaction and does not prove a position survived"
)

NOT_ADVICE = (
    "Descriptive analytical features only. Not investment advice; a feature or "
    "a change between snapshots is not a buy/sell signal."
)


def _to_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _normalize_name(value) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper()).strip()


def issuer_key(record: dict) -> str:
    """Stable security key: CUSIP when present, else a normalised issuer name."""
    cusip = record.get("cusip")
    if cusip is not None and str(cusip).strip():
        return f"cusip:{str(cusip).strip().upper()}"
    name = record.get("nameOfIssuer") or record.get("name")
    if name is None or not str(name).strip():
        raise ValueError("holding record has neither cusip nor issuer name")
    return f"name:{_normalize_name(name)}"


def _shares(record: dict) -> float:
    amount = record.get("shrsOrPrnAmt")
    if isinstance(amount, list):
        amount = amount[0] if amount else None
    if isinstance(amount, dict):
        value = _to_float(amount.get("sshPrnamt"))
        return value if value is not None else 0.0
    return 0.0


def _decode(parsed):
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, str):
        try:
            decoded = json.loads(parsed)
        except json.JSONDecodeError:
            return None
        return decoded if isinstance(decoded, dict) else None
    return None


def snapshot_feature(holdings: list[dict], top_n: int = 5) -> dict:
    """Concentration and size features for one snapshot of holdings.

    ``holdings`` is a list of {key, label, value, shares} with positive values.
    """
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1:
        raise ValueError("top_n must be a positive integer")
    if not holdings:
        raise ValueError("holdings must not be empty")
    total = sum(item["value"] for item in holdings)
    if total <= 0:
        raise ValueError("holdings total value must be positive")
    normalized = sorted(
        (item["value"] / total for item in holdings), reverse=True
    )
    hhi = sum(weight * weight for weight in normalized)
    top = sorted(holdings, key=lambda item: item["value"], reverse=True)[:top_n]
    return {
        "positions": len(holdings),
        "total_value": round(total, 2),
        "hhi": round(hhi, 6),
        "effective_n": round(1.0 / hhi, 4) if hhi > 0 else None,
        "top1_weight": round(normalized[0], 6),
        f"top{top_n}_weight": round(sum(normalized[:top_n]), 6),
        "top_holdings": [
            {"key": item["key"], "label": item.get("label"), "weight": round(item["value"] / total, 6)}
            for item in top
        ],
    }


def compare_snapshots(previous: list[dict], current: list[dict]) -> dict:
    """Quarter-over-quarter position changes by value (sum), keyed by security."""
    prev = {item["key"]: item for item in previous}
    curr = {item["key"]: item for item in current}
    added = sorted(set(curr) - set(prev))
    exited = sorted(set(prev) - set(curr))
    increased, decreased = [], []
    for key in sorted(set(curr) & set(prev)):
        delta = curr[key]["value"] - prev[key]["value"]
        entry = {
            "key": key,
            "label": curr[key].get("label") or prev[key].get("label"),
            "value_delta": round(delta, 2),
            "shares_delta": round(curr[key].get("shares", 0) - prev[key].get("shares", 0), 4),
        }
        if delta > 0:
            increased.append(entry)
        elif delta < 0:
            decreased.append(entry)
    increased.sort(key=lambda item: item["value_delta"], reverse=True)
    decreased.sort(key=lambda item: item["value_delta"])
    return {
        "new_positions": added,
        "exited_positions": exited,
        "increased": increased,
        "decreased": decreased,
    }


def _build_snapshot(rows_for_version: list) -> list[dict]:
    merged: dict[str, dict] = {}
    for _version_id, _period_end, _public_at, _url, parsed in rows_for_version:
        record = _decode(parsed)
        if record is None:
            continue
        value = _to_float(record.get("value"))
        if value is None or value <= 0:
            continue
        try:
            key = issuer_key(record)
        except ValueError:
            continue
        bucket = merged.setdefault(
            key, {"key": key, "label": record.get("nameOfIssuer") or key, "value": 0.0, "shares": 0.0}
        )
        bucket["value"] += value
        bucket["shares"] += _shares(record)
    return list(merged.values())


def captured_13f_series(cik: str, as_of: datetime | None = None, max_filings: int = 8) -> list[dict]:
    """Return the most recent captured 13F snapshots for a manager, oldest first.

    Only document versions demonstrably available by ``as_of`` are considered.
    """
    if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
        raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
    if isinstance(max_filings, bool) or not isinstance(max_filings, int) or not 1 <= max_filings <= 40:
        raise ValueError("max_filings must be between 1 and 40")
    if as_of is not None and (as_of.tzinfo is None or as_of.utcoffset() is None):
        raise ValueError("as_of must include a timezone")
    pattern = f"%/data/{int(cik)}/%"
    query = """
        SELECT dv.document_version_id, dv.period_end_at, dv.public_at,
               d.canonical_url, o.parsed_value
        FROM document d
        JOIN document_version dv USING(document_id)
        JOIN observation o USING(document_version_id)
        WHERE d.source_id = 'F01'
          AND d.canonical_url LIKE %s
          AND o.field_name = 'holding_record'
          AND dv.period_end_at IS NOT NULL
          AND (%s::timestamptz IS NULL OR dv.public_at <= %s)
        ORDER BY dv.period_end_at DESC, dv.ingested_at DESC, dv.document_version_id DESC
    """
    with connect() as conn:
        rows = conn.execute(query, (pattern, as_of, as_of)).fetchall()

    grouped: dict[int, list] = {}
    order: list[int] = []
    meta: dict[int, tuple] = {}
    for row in rows:
        version_id = row[0]
        if version_id not in grouped:
            grouped[version_id] = []
            order.append(version_id)
            meta[version_id] = (row[1], row[2], row[3])
        grouped[version_id].append(row)

    seen_periods: set = set()
    snapshots: list[dict] = []
    for version_id in order:  # already ordered by period_end DESC
        period_end = meta[version_id][0]
        if period_end in seen_periods:
            continue  # keep the latest ingested version per reported period
        seen_periods.add(period_end)
        snapshots.append(
            {
                "document_version_id": version_id,
                "period_end_at": period_end,
                "public_at": meta[version_id][1],
                "original_url": meta[version_id][2],
                "holdings": _build_snapshot(grouped[version_id]),
            }
        )
        if len(snapshots) >= max_filings:
            break
    snapshots.reverse()  # oldest first for chronological comparison
    return snapshots


def manager_trend(cik: str, as_of: datetime | None = None, max_filings: int = 8, top_n: int = 5) -> dict:
    """Combine captured snapshots into per-period features and QoQ changes."""
    snapshots = captured_13f_series(cik, as_of=as_of, max_filings=max_filings)
    periods = []
    previous = None
    for snapshot in snapshots:
        if not snapshot["holdings"]:
            continue
        feature = snapshot_feature(snapshot["holdings"], top_n=top_n)
        entry = {
            "period_end_at": snapshot["period_end_at"],
            "public_at": snapshot["public_at"],
            "original_url": snapshot["original_url"],
            "feature": feature,
        }
        if previous is not None:
            entry["change_vs_previous"] = compare_snapshots(previous, snapshot["holdings"])
        periods.append(entry)
        previous = snapshot["holdings"]
    return {
        "cik": str(int(cik)),
        "as_of": as_of,
        "periods": periods,
        "scope": TREND_SCOPE,
        "notice": NOT_ADVICE,
    }
