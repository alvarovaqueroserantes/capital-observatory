"""GLEIF LEI identity records.

Bounded, read-only access to the official GLEIF API plus a local writer that
populates the ``entity`` / ``entity_identifier`` tables (scheme ``LEI``). This is
identity plumbing, not position or trade evidence, and it never changes a
source's state or gates.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from ..storage import connect

GLEIF_API_BASE = "https://api.gleif.org/api/v1"
LEI_PATTERN = re.compile(r"^[0-9A-Z]{20}$")
MAX_RESPONSE_BYTES = 1_000_000
REQUEST_TIMEOUT_SECONDS = 10
USER_AGENT = "capital-observatory-identity/0.1 (manual research)"


def validate_lei(lei: str) -> str:
    value = str(lei).strip().upper()
    if not LEI_PATTERN.fullmatch(value):
        raise ValueError("LEI must be 20 uppercase alphanumeric characters")
    return value


def _http_json(url: str) -> dict | None:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("GLEIF response exceeded the size limit")
    payload = json.loads(raw)
    return payload if isinstance(payload, dict) else None


def parse_lei_record(payload: dict | None) -> dict | None:
    """Reduce a GLEIF ``lei-records`` response to the fields we keep."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None
    attributes = data.get("attributes") or {}
    entity = attributes.get("entity") or {}
    legal_name = (entity.get("legalName") or {}).get("name")
    lei = attributes.get("lei") or data.get("id")
    if not lei or not legal_name:
        return None
    registration = attributes.get("registration") or {}
    return {
        "lei": validate_lei(lei),
        "name": str(legal_name).strip(),
        "status": entity.get("status"),
        "legal_form": (entity.get("legalForm") or {}).get("id"),
        "jurisdiction": entity.get("jurisdiction"),
        "registration_status": registration.get("status"),
        "valid_from": entity.get("creationDate"),
    }


def fetch_lei_record(lei: str, fetch_json=_http_json) -> dict | None:
    """Fetch and parse one LEI record; return ``None`` when GLEIF has no match."""
    value = validate_lei(lei)
    try:
        payload = fetch_json(f"{GLEIF_API_BASE}/lei-records/{value}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    return parse_lei_record(payload)


def parse_search_response(payload: dict | None) -> list[dict]:
    """Reduce a GLEIF ``lei-records`` search response to identity records."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return []
    records = []
    for item in payload["data"]:
        record = parse_lei_record({"data": item})
        if record is not None:
            records.append(record)
    return records


def search_lei_records(name: str, limit: int = 5, fetch_json=_http_json) -> list[dict]:
    """Search GLEIF legal-entity records by name; returns candidate identities."""
    value = str(name).strip()
    if not value:
        raise ValueError("name is required")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20")
    url = (
        f"{GLEIF_API_BASE}/lei-records?filter[entity.legalName]="
        f"{urllib.parse.quote(value)}&page[size]={limit}"
    )
    return parse_search_response(fetch_json(url))


def _store(conn, record: dict) -> int:
    row = conn.execute(
        "SELECT entity_id FROM entity_identifier WHERE scheme='LEI' AND identifier=%s",
        (record["lei"],),
    ).fetchone()
    if row is not None:
        entity_id = row[0]
    else:
        entity_id = conn.execute(
            "INSERT INTO entity(canonical_name, entity_type) VALUES (%s, 'legal_entity') "
            "RETURNING entity_id",
            (record["name"],),
        ).fetchone()[0]
    conn.execute(
        "INSERT INTO entity_identifier(entity_id, scheme, identifier, valid_from) "
        "VALUES (%s, 'LEI', %s, %s) "
        "ON CONFLICT (scheme, identifier, entity_id) DO NOTHING",
        (entity_id, record["lei"], record.get("valid_from")),
    )
    return entity_id


def store_identity_record(record: dict, conn=None) -> int:
    """Upsert an LEI record into the local identity tables; return the entity id."""
    if not record or not record.get("lei"):
        raise ValueError("record must contain an LEI")
    if conn is not None:
        return _store(conn, record)
    with connect() as connection:
        return _store(connection, record)
