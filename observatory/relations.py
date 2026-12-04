"""Extract entity relationships from captured filings into the graph.

Reads the structured ``filing_metadata`` observations (Forms 3/4/5) and records
``person -> role -> issuer`` links in ``entity`` / ``entity_identifier`` /
``entity_link`` with the filing as evidence and the report period as
``valid_from``. Read-only planning by default; extraction is idempotent. It never
asserts ownership or intent beyond what the filer declared.
"""

from __future__ import annotations

import json
import re

from .storage import connect

SOURCE_IDS = {"F01", "F02"}
_ROLE_KEYS = (
    ("isdirector", "director"),
    ("isofficer", "officer"),
    ("istenpercentowner", "ten_percent_owner"),
    ("isother", "other"),
)


class RelationError(ValueError):
    """Raised when a relation-extraction request is malformed."""


def _truthy(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "y", "yes"}


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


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


def extract_relations_from_metadata(parsed: dict | None) -> dict | None:
    """Return the issuer, persons and roles declared in one Form 3/4/5 metadata."""
    if not isinstance(parsed, dict):
        return None
    issuer = parsed.get("issuer") or {}
    issuer_name = _clean(issuer.get("issuerName"))
    issuer_cik = _clean(issuer.get("issuerCik"))
    if not issuer_name and not issuer_cik:
        return None
    persons = []
    for owner in parsed.get("reportingOwners") or []:
        owner_id = (owner or {}).get("reportingOwnerId") or {}
        name = _clean(owner_id.get("rptOwnerName"))
        cik = _clean(owner_id.get("rptOwnerCik"))
        if not name and not cik:
            continue
        relationship = {
            str(key).lower(): value
            for key, value in ((owner or {}).get("reportingOwnerRelationship") or {}).items()
        }
        roles = [role for key, role in _ROLE_KEYS if _truthy(relationship.get(key))]
        if not roles:
            roles = ["reported_owner"]
        persons.append({"name": name, "cik": cik, "roles": roles,
                        "officer_title": _clean(relationship.get("officertitle"))})
    if not persons:
        return None
    return {
        "issuer": {"name": issuer_name, "cik": issuer_cik},
        "persons": persons,
    }


def _plan_query(source_id: str, limit: int | None) -> tuple[str, tuple]:
    query = """
        SELECT o.parsed_value, dv.document_version_id, dv.period_end_at,
               d.native_id, d.canonical_url
        FROM document d
        JOIN document_version dv USING(document_id)
        JOIN observation o USING(document_version_id)
        WHERE d.source_id = %s AND o.field_name = 'filing_metadata'
        ORDER BY dv.document_version_id
    """
    if limit is not None:
        query += " LIMIT %s"
        return query, (source_id, limit)
    return query, (source_id,)


def plan_relations(source_id: str = "F02", limit: int | None = None) -> dict:
    """Read-only: the person -> issuer relations that would be recorded."""
    if source_id not in SOURCE_IDS:
        raise RelationError("source_id must be F01 or F02")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
        raise RelationError("limit must be a positive integer")
    query, params = _plan_query(source_id, limit)
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    items = []
    for parsed_value, document_version_id, period_end_at, accession, url in rows:
        extracted = extract_relations_from_metadata(_decode(parsed_value))
        if not extracted:
            continue
        items.append({
            "accession": accession,
            "document_version_id": document_version_id,
            "valid_from": period_end_at,
            "issuer": extracted["issuer"],
            "persons": extracted["persons"],
        })
    return {
        "source_id": source_id,
        "filings_with_relations": len(items),
        "persons_total": sum(len(item["persons"]) for item in items),
        "items": items,
        "scope": "declared filer relationships only; not verified ownership or intent",
    }


def _entity_id(conn, entity_type: str, name: str | None, scheme: str, identifier: str) -> int:
    row = conn.execute(
        "SELECT entity_id FROM entity_identifier WHERE scheme=%s AND identifier=%s",
        (scheme, identifier),
    ).fetchone()
    if row is not None:
        return row[0]
    entity_id = conn.execute(
        "INSERT INTO entity(canonical_name, entity_type) VALUES (%s, %s) RETURNING entity_id",
        (name, entity_type),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO entity_identifier(entity_id, scheme, identifier) VALUES (%s, %s, %s) "
        "ON CONFLICT DO NOTHING",
        (entity_id, scheme, identifier),
    )
    return entity_id


def _extract(conn, source_id: str, items: list[dict]) -> dict:
    import datetime as _dt

    persons = 0
    links = 0
    issuers = 0
    for item in items:
        issuer = item["issuer"]
        issuer_key = issuer.get("cik") or issuer.get("name")
        issuer_entity = _entity_id(
            conn, "legal_entity", issuer.get("name"), "CIK" if issuer.get("cik") else "NAME",
            str(issuer_key),
        )
        issuers += 1
        valid_from = item["valid_from"]
        if isinstance(valid_from, _dt.datetime):
            valid_from = valid_from.date()
        for person in item["persons"]:
            person_key = person.get("cik") or re.sub(r"[^A-Z0-9]+", " ", (person.get("name") or "").upper()).strip()
            person_entity = _entity_id(
                conn, "natural_person", person.get("name"),
                "CIK" if person.get("cik") else "NAME", str(person_key),
            )
            persons += 1
            for role in person["roles"]:
                result = conn.execute(
                    """INSERT INTO entity_link(subject_entity_id, object_entity_id, relation_type,
                                               valid_from, evidence_version_id, review_status)
                       VALUES (%s, %s, %s, %s, %s, 'pending')
                       ON CONFLICT (subject_entity_id, object_entity_id, relation_type, evidence_version_id)
                       DO NOTHING""",
                    (person_entity, issuer_entity, role, valid_from, item["document_version_id"]),
                )
                if getattr(result, "rowcount", 0):
                    links += 1
    return {"issuers": issuers, "persons": persons, "links": links}


def extract_relations(source_id: str = "F02", limit: int | None = None, execute: bool = False) -> dict:
    """Plan or record person -> issuer relations; idempotent on reruns."""
    plan = plan_relations(source_id, limit)
    if not execute:
        return {**plan, "executed": False}
    with connect() as conn:
        result = _extract(conn, source_id, plan["items"])
    return {
        "source_id": source_id,
        "executed": True,
        **result,
        "scope": plan["scope"],
    }
