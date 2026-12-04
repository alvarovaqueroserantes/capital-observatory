"""Promote human-approved review decisions into economic events.

This is the explicit, separate step that ``review`` deliberately does not do.
It only promotes observations whose document version already carries an
**approved** human review decision, and it never turns a 13F holding snapshot
into a transaction: ``transaction_record`` becomes an ``insider_transaction``
event and ``holding_record`` becomes a labeled ``holding_snapshot`` event.
Promotion is idempotent (keyed on source row) and preserves full provenance.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timezone

from .storage import connect

SOURCE_IDS = {"F01", "F02"}
FIELD_TO_KIND = {
    "transaction_record": "insider_transaction",
    "holding_record": "holding_snapshot",
}
PROMOTION_REASON = "promotion from approved human review decision"


class PromotionError(ValueError):
    """Raised when a promotion request is malformed or not approved."""


def _check(source_id: str, accession: str) -> tuple[str, str]:
    if source_id not in SOURCE_IDS:
        raise PromotionError("source_id must be F01 or F02")
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise PromotionError("accession must use the SEC format 0000000000-00-000000")
    return source_id, accession


def _parse_date(value) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    try:
        day = date.fromisoformat(text[:10])
    except ValueError:
        return None
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def _date_for_keys(obj, keys: frozenset) -> datetime | None:
    """Find the first date-valued entry whose key matches ``keys``."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in keys:
                candidate = value.get("value") if isinstance(value, dict) and "value" in value else value
                parsed = _parse_date(candidate)
                if parsed is not None:
                    return parsed
        for value in obj.values():
            found = _date_for_keys(value, keys)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _date_for_keys(item, keys)
            if found is not None:
                return found
    return None


def economic_date(obj) -> datetime | None:
    """Choose the transaction date, never a later expiration/exercise date.

    A derivative row carries ``expirationDate`` before ``transactionDate`` in
    filing order, so the economic date must be selected by key priority, not by
    whichever ``*Date`` field appears first.
    """
    for keys in (
        frozenset({"transactiondate"}),
        frozenset({"periodofreport", "periodofreportdate"}),
        frozenset({"deemedexecutiondate"}),
    ):
        found = _date_for_keys(obj, keys)
        if found is not None:
            return found
    return _first_iso_date(obj)


def _first_iso_date(obj) -> datetime | None:
    """Fallback: the first date-looking value under a ``*Date`` key, depth-first."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower().endswith("date"):
                candidate = value.get("value") if isinstance(value, dict) and "value" in value else value
                parsed = _parse_date(candidate)
                if parsed is not None:
                    return parsed
        for value in obj.values():
            found = _first_iso_date(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _first_iso_date(item)
            if found is not None:
                return found
    return None


def _plan_query(source_id: str, accession: str) -> tuple[str, tuple]:
    query = """
        SELECT d.native_id, d.canonical_url, dv.document_version_id, dv.sha256,
               dv.public_at, dv.period_end_at, o.observation_id, o.source_location,
               o.field_name, o.parsed_value, o.parser_version
        FROM document d
        JOIN document_version dv USING(document_id)
        JOIN observation o USING(document_version_id)
        WHERE d.source_id = %s
          AND (d.native_id = %s OR d.native_id LIKE %s)
          AND o.field_name = ANY(%s)
          AND dv.public_at IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM review_decision rd
              WHERE rd.document_version_id = dv.document_version_id
                AND rd.review_status = 'approved'
          )
          AND NOT EXISTS (
              SELECT 1 FROM economic_event ee
              WHERE ee.source_key = %s || ':' || d.native_id || ':'
                    || o.source_location || ':' || o.field_name
          )
        ORDER BY dv.document_version_id, o.observation_id
    """
    params = (source_id, accession, accession + ":%", list(FIELD_TO_KIND), source_id)
    return query, params


def _decode(parsed):
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, str):
        try:
            value = json.loads(parsed)
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None
    return None


def _planned_items(rows) -> list[dict]:
    items = []
    for row in rows:
        (native_id, url, document_version_id, sha256, public_at, period_end_at,
         observation_id, source_location, field_name, parsed_value, parser_version) = row
        parsed = _decode(parsed_value) or {}
        items.append({
            "native_id": native_id,
            "canonical_url": url,
            "document_version_id": document_version_id,
            "sha256": sha256,
            "public_at": public_at,
            "period_end_at": period_end_at,
            "observation_id": observation_id,
            "source_location": source_location,
            "field_name": field_name,
            "event_kind": FIELD_TO_KIND[field_name],
            "economic_at": economic_date(parsed),
            "parsed_value": parsed,
            "parser_version": parser_version,
        })
    return items


def _source_key(source_id: str, item: dict) -> str:
    return f"{source_id}:{item['native_id']}:{item['source_location']}:{item['field_name']}"


def promotion_plan(source_id: str, accession: str) -> dict:
    """Read-only: what would be promoted for this accession, and why."""
    source_id, accession = _check(source_id, accession)
    query, params = _plan_query(source_id, accession)
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    items = _planned_items(rows)
    counts: dict[str, int] = {}
    for item in items:
        counts[item["event_kind"]] = counts.get(item["event_kind"], 0) + 1
    return {
        "source_id": source_id,
        "accession": accession,
        "total": len(items),
        "counts_by_kind": counts,
        "items": [
            {key: item[key] for key in (
                "observation_id", "field_name", "event_kind", "economic_at",
                "source_location", "parser_version")}
            for item in items
        ],
        "note": (
            "only observations on a document version with an approved review "
            "decision are promotable; reruns are idempotent"
        ),
    }


def _promote_one(conn, source_id: str, item: dict, reviewer: str) -> dict | None:
    key = _source_key(source_id, item)
    facts = dict(item["parsed_value"])
    facts["_provenance"] = {
        "source_id": source_id,
        "accession": item["native_id"],
        "source_location": item["source_location"],
        "sha256": item["sha256"],
        "canonical_url": item["canonical_url"],
        "parser_version": item["parser_version"],
        "reviewer": reviewer,
        "availability_precision": "stored public_at",
    }
    event_row = conn.execute(
        """INSERT INTO economic_event(source_key, event_kind, economic_at, period_end_at)
           VALUES (%s, %s, %s, %s) ON CONFLICT (source_key) DO NOTHING
           RETURNING event_id""",
        (key, item["event_kind"], item["economic_at"], item["period_end_at"]),
    ).fetchone()
    if event_row is None:
        return None
    event_id = event_row[0]
    event_version_id = conn.execute(
        """INSERT INTO event_version(event_id, version_number, reason, facts,
                                     available_at, review_status)
           VALUES (%s, 1, %s, %s, %s, 'approved') RETURNING event_version_id""",
        (event_id, PROMOTION_REASON, json.dumps(facts), item["public_at"]),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO event_evidence(event_version_id, observation_id, role)
           VALUES (%s, %s, 'source_row') ON CONFLICT DO NOTHING""",
        (event_version_id, item["observation_id"]),
    )
    return {"event_id": event_id, "event_kind": item["event_kind"],
            "observation_id": item["observation_id"]}


def _promote(conn, source_id: str, items: list[dict], reviewer: str) -> dict:
    promoted = 0
    skipped = 0
    events = []
    for item in items:
        result = _promote_one(conn, source_id, item, reviewer)
        if result is None:
            skipped += 1
            continue
        promoted += 1
        events.append(result)
    return {"promoted": promoted, "skipped_existing": skipped, "events": events}


_BATCH_PLAN = """
    SELECT d.source_id, d.native_id, d.canonical_url, dv.document_version_id, dv.sha256,
           dv.public_at, dv.period_end_at, o.observation_id, o.source_location,
           o.field_name, o.parsed_value, o.parser_version
    FROM document d
    JOIN document_version dv USING(document_id)
    JOIN observation o USING(document_version_id)
    WHERE d.source_id = ANY(%s)
      AND o.field_name = ANY(%s)
      AND dv.public_at IS NOT NULL
      AND EXISTS (
          SELECT 1 FROM review_decision rd
          WHERE rd.document_version_id = dv.document_version_id
            AND rd.review_status = 'approved'
      )
      AND NOT EXISTS (
          SELECT 1 FROM economic_event ee
          WHERE ee.source_key = d.source_id || ':' || d.native_id || ':'
                || o.source_location || ':' || o.field_name
      )
    ORDER BY d.source_id, dv.document_version_id, o.observation_id
"""


def batch_promote(source_ids: tuple[str, ...] = ("F01", "F02"), reviewer: str = "policy-v1") -> dict:
    """Promote every approved, not-yet-promoted observation in scope."""
    sources = tuple(str(source) for source in source_ids)
    if not sources or any(source not in SOURCE_IDS for source in sources):
        raise PromotionError("source_ids must be a subset of F01, F02")
    if not reviewer or not str(reviewer).strip():
        raise PromotionError("reviewer is required")
    reviewer = str(reviewer).strip()
    with connect() as conn:
        rows = conn.execute(_BATCH_PLAN, (list(sources), list(FIELD_TO_KIND))).fetchall()
        items = []
        for row in rows:
            (source_id, native_id, url, _dv_id, sha256, public_at, period_end,
             observation_id, source_location, field_name, parsed_value, parser_version) = row
            parsed = _decode(parsed_value) or {}
            items.append({
                "source_id": source_id,
                "native_id": native_id,
                "canonical_url": url,
                "sha256": sha256,
                "public_at": public_at,
                "period_end_at": period_end,
                "observation_id": observation_id,
                "source_location": source_location,
                "field_name": field_name,
                "event_kind": FIELD_TO_KIND[field_name],
                "economic_at": economic_date(parsed),
                "parsed_value": parsed,
                "parser_version": parser_version,
            })
        promoted = 0
        skipped = 0
        by_kind: dict[str, int] = {}
        for item in items:
            result = _promote_one(conn, item["source_id"], item, reviewer)
            if result is None:
                skipped += 1
                continue
            promoted += 1
            by_kind[item["event_kind"]] = by_kind.get(item["event_kind"], 0) + 1
    return {
        "reviewer": reviewer,
        "source_ids": list(sources),
        "planned": len(items),
        "promoted": promoted,
        "skipped_existing": skipped,
        "by_kind": by_kind,
        "note": "idempotent; holdings stay labeled snapshots",
    }


def promote(source_id: str, accession: str, reviewer: str) -> dict:
    """Promote an accession's approved observations into economic events."""
    source_id, accession = _check(source_id, accession)
    if not reviewer or not str(reviewer).strip():
        raise PromotionError("reviewer is required")
    query, params = _plan_query(source_id, accession)
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
        result = _promote(conn, source_id, _planned_items(rows), str(reviewer).strip())
    return {
        "source_id": source_id,
        "accession": accession,
        "reviewer": reviewer,
        **result,
        "note": "events are approved and available at the filing's stored public time; holdings stay snapshots",
    }
