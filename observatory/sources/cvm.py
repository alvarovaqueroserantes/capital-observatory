"""Brazil CVM open-data issuer registry.

Bounded, read-only access to the official CVM open-data bulk CSV and a local
writer that upserts issuer identity into ``entity`` / ``entity_identifier``
(scheme ``CNPJ``). Issuer identity only: CVM does not list every owner of every
company, and this is not position or trade evidence.
"""

from __future__ import annotations

import csv
import io
import urllib.request

from ..storage import connect

CVM_COMPANY_REGISTRY_URL = (
    "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"
)
MAX_RESPONSE_BYTES = 8_000_000
REQUEST_TIMEOUT_SECONDS = 20
USER_AGENT = "capital-observatory-cvm/0.1 (manual research)"


def _http_text(url: str) -> str:
    request = urllib.request.Request(
        url, headers={"Accept": "text/csv", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("CVM response exceeded the size limit")
    return raw.decode("latin-1", "replace")


def parse_company_rows(text: str, limit: int = 100) -> list[dict]:
    """Parse the CVM listed-company registry CSV into identity rows."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    rows: list[dict] = []
    for raw in reader:
        cnpj = (raw.get("CNPJ_CIA") or "").strip()
        name = (raw.get("DENOM_SOCIAL") or "").strip()
        if not cnpj or not name:
            continue
        rows.append(
            {
                "cnpj": cnpj,
                "name": name,
                "commercial_name": (raw.get("DENOM_COMERCIAL") or "").strip() or None,
                "registration_date": (raw.get("DT_REG") or "").strip() or None,
                "status": (raw.get("SIT") or "").strip() or None,
            }
        )
        if len(rows) >= limit:
            break
    return rows


def fetch_companies(limit: int = 100, fetch=_http_text) -> list[dict]:
    return parse_company_rows(fetch(CVM_COMPANY_REGISTRY_URL), limit=limit)


def _store(conn, row: dict) -> int:
    existing = conn.execute(
        "SELECT entity_id FROM entity_identifier WHERE scheme='CNPJ' AND identifier=%s",
        (row["cnpj"],),
    ).fetchone()
    if existing is not None:
        entity_id = existing[0]
    else:
        entity_id = conn.execute(
            "INSERT INTO entity(canonical_name, entity_type) VALUES (%s, 'legal_entity') "
            "RETURNING entity_id",
            (row["name"],),
        ).fetchone()[0]
    conn.execute(
        "INSERT INTO entity_identifier(entity_id, scheme, identifier) "
        "VALUES (%s, 'CNPJ', %s) ON CONFLICT (scheme, identifier, entity_id) DO NOTHING",
        (entity_id, row["cnpj"]),
    )
    return entity_id


def store_companies(rows: list[dict], conn=None) -> int:
    """Upsert issuer identities; return the number of rows processed."""
    if conn is not None:
        return sum(1 for row in rows if _store(conn, row) is not None)
    with connect() as connection:
        return sum(1 for row in rows if _store(connection, row) is not None)
