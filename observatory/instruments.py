"""Deterministic resolution of user-supplied instruments to captured entities.

Read-only. Given an identifier a holder wrote down (ISIN, CUSIP, FIGI, ticker,
CIK, LEI, CNPJ or a plain name) the resolver links it to a canonical entity in
the local graph and reports **what captured evidence exists for that entity**.
It never invents an identity: an identifier that does not match stays explicitly
``unmatched``, a match is a link to captured records, and a matched entity is not
a filing fact, an ownership statement or an investment view.

The resolver reads only local tables (``entity``, ``entity_identifier``,
``document``/``document_version`` and ``discovery_lead_entity``); it makes no
network calls and writes nothing.
"""

from __future__ import annotations

import re

from . import portfolio as portfolio_engine
from .storage import connect

# Explicit scheme fields a holder may supply, mapped to the identifier scheme
# stored in ``entity_identifier``.
SCHEME_BY_FIELD = {"cik": "CIK", "lei": "LEI", "cnpj": "CNPJ"}
IDENTIFIER_FIELDS = ("cik", "lei", "cnpj", "isin", "cusip", "figi", "ticker")
NAME_FIELDS = ("name", "issuer", "identifier")
MAX_IDENTIFIERS = 50
MAX_MATCHES_PER_IDENTIFIER = 5


class InstrumentError(ValueError):
    """Raised when an instrument resolution request is malformed."""


def normalize_name(value) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper()).strip()


def _load_index(conn) -> dict:
    """Build lookup tables from ``entity`` / ``entity_identifier`` (single read)."""
    rows = conn.execute(
        """SELECT e.entity_id, e.canonical_name, e.entity_type, i.scheme, i.identifier
           FROM entity e LEFT JOIN entity_identifier i USING(entity_id)"""
    ).fetchall()
    identifiers: dict[str, dict[str, tuple]] = {}
    names: dict[str, tuple] = {}
    cik_by_entity: dict[int, str] = {}
    name_by_entity: dict[int, str] = {}
    for entity_id, canonical_name, entity_type, scheme, identifier in rows:
        if canonical_name:
            name_by_entity[entity_id] = canonical_name
        if identifier and scheme:
            scheme_key = str(scheme).strip().upper()
            value = str(identifier).strip().upper()
            variants = {value}
            if value.lstrip("0"):
                variants.add(value.lstrip("0"))
            for variant in variants:
                identifiers.setdefault(scheme_key, {}).setdefault(
                    variant, (entity_id, canonical_name, entity_type)
                )
            if scheme_key == "CIK" and str(identifier).strip().isdigit():
                cik_by_entity[entity_id] = str(int(identifier))
        if canonical_name:
            normalized = normalize_name(canonical_name)
            if len(normalized) >= 4:
                names.setdefault(normalized, (entity_id, canonical_name, entity_type))
    return {
        "identifiers": identifiers,
        "names": names,
        "cik_by_entity": cik_by_entity,
        "name_by_entity": name_by_entity,
    }


def _match_holding(holding: dict, index: dict) -> tuple[dict | None, str | None]:
    """Return (match, reason). ``match`` is None when nothing matched."""
    for field in ("cik", "lei", "cnpj"):
        value = holding.get(field)
        if value is None or not str(value).strip():
            continue
        scheme = SCHEME_BY_FIELD[field]
        key = str(value).strip().upper()
        found = index["identifiers"].get(scheme, {}).get(key)
        if found is None and key.lstrip("0"):
            found = index["identifiers"].get(scheme, {}).get(key.lstrip("0"))
        if found is not None:
            entity_id, name, entity_type = found
            return (
                {"entity_id": entity_id, "match_type": f"identifier:{scheme}",
                 "confidence": 1.0, "name": name, "entity_type": entity_type},
                None,
            )
        return None, f"{field} {value} is not among captured entities"
    for field in NAME_FIELDS:
        value = holding.get(field)
        if value is None or not str(value).strip():
            continue
        normalized = normalize_name(value)
        if len(normalized) < 4:
            continue
        found = index["names"].get(normalized)
        if found is not None:
            entity_id, name, entity_type = found
            return (
                {"entity_id": entity_id, "match_type": "name",
                 "confidence": 0.6, "name": name, "entity_type": entity_type},
                None,
            )
        return None, f"name '{value}' is not among captured entities"
    return None, "no cik, lei, cnpj, isin, cusip, figi, ticker or name was supplied"


def _coverage(conn, entity_id: int, index: dict) -> dict:
    """Captured evidence attached to one entity: SEC filing versions and leads."""
    cik = index["cik_by_entity"].get(entity_id)
    filings: dict = {"count": 0, "latest": None}
    if cik:
        row = conn.execute(
            """SELECT COUNT(DISTINCT dv.document_version_id),
                      (array_agg(d.native_id ORDER BY dv.public_at DESC NULLS LAST))[1],
                      (array_agg(d.canonical_url ORDER BY dv.public_at DESC NULLS LAST))[1],
                      (array_agg(dv.public_at ORDER BY dv.public_at DESC NULLS LAST))[1]
               FROM document d JOIN document_version dv USING(document_id)
               WHERE d.source_id IN ('F01','F02') AND d.canonical_url LIKE %s""",
            (f"%/data/{int(cik)}/%",),
        ).fetchone()
        if row and row[0]:
            filings = {
                "count": row[0],
                "latest": {
                    "accession": row[1],
                    "url": row[2],
                    "public_at": row[3],
                },
            }
    leads = conn.execute(
        "SELECT COUNT(*) FROM discovery_lead_entity WHERE entity_id=%s", (entity_id,)
    ).fetchone()
    return {
        "cik": cik,
        "filings": filings,
        "leads": {"count": leads[0] if leads else 0},
    }


def _resolve_items(entries: list[dict], conn) -> dict:
    """Resolve a list of ``{key,label,weight}`` entries against captured entities."""
    index = _load_index(conn)
    resolved: list[dict] = []
    unmatched: list[dict] = []
    for entry in entries:
        holding = entry["raw"]
        match, reason = _match_holding(holding, index)
        if match is None:
            unmatched.append({
                "key": entry["key"], "label": entry["label"], "weight": entry["weight"],
                "reason": reason,
            })
            continue
        coverage = _coverage(conn, match["entity_id"], index)
        resolved.append({
            "key": entry["key"],
            "label": entry["label"],
            "weight": entry["weight"],
            "matched": True,
            "entity_id": match["entity_id"],
            "entity_name": match["name"],
            "entity_type": match["entity_type"],
            "match_type": match["match_type"],
            "confidence": match["confidence"],
            "coverage": coverage,
        })
    total = len(entries)
    return {
        "resolved": resolved,
        "unmatched": unmatched,
        "counts": {
            "identifiers": total,
            "resolved": len(resolved),
            "unmatched": len(unmatched),
        },
        "scope": (
            "identifier match against locally captured entities only; a match is a "
            "link to captured records, not a filing fact or an ownership statement, "
            "and fund categories (for example UCITS funds) have no captured SEC look-through"
        ),
    }


def _entries_with_weights(holdings) -> list[dict]:
    positions = portfolio_engine.normalize_holdings(holdings)
    by_key = {}
    for holding in holdings:
        by_key[portfolio_engine.holding_key(holding)] = holding
    return [
        {"key": pos["key"], "label": pos["label"], "weight": pos["weight"],
         "raw": by_key.get(pos["key"], {})}
        for pos in positions
    ]


def resolve_holdings(holdings) -> dict:
    """Resolve a user's holdings (with weights) to captured entities and coverage."""
    entries = _entries_with_weights(holdings)
    with connect() as conn:
        return _resolve_items(entries, conn)


def _identifiers_to_holdings(identifiers) -> list[dict]:
    if isinstance(identifiers, (str, dict)):
        identifiers = [identifiers]
    if not isinstance(identifiers, list) or not identifiers:
        raise InstrumentError("identifiers must be a non-empty list")
    if len(identifiers) > MAX_IDENTIFIERS:
        raise InstrumentError(f"at most {MAX_IDENTIFIERS} identifiers are allowed")
    holdings = []
    for index, item in enumerate(identifiers):
        if isinstance(item, str):
            text = item.strip()
            if not text:
                raise InstrumentError(f"identifier {index} must not be blank")
            if ":" in text:
                scheme, _, value = text.partition(":")
                scheme = scheme.strip().lower()
                if scheme in SCHEME_BY_FIELD and value.strip():
                    holdings.append({scheme: value.strip(), "_synthetic": index})
                    continue
            if re.fullmatch(r"[0-9]{1,10}", text):
                holdings.append({"cik": text.lstrip("0") or text, "_synthetic": index})
                continue
            holdings.append({"name": text, "_synthetic": index})
        elif isinstance(item, dict):
            holdings.append({**item, "_synthetic": index})
        else:
            raise InstrumentError(f"identifier {index} must be a string or object")
    return holdings


def resolve_identifiers(identifiers) -> dict:
    """Resolve bare identifiers (strings or objects) to captured entities."""
    holdings = _identifiers_to_holdings(identifiers)
    for holding in holdings:
        if not any(holding.get(field) is not None for field in
                   ("cik", "lei", "cnpj", "isin", "cusip", "figi", "ticker", "name", "issuer", "identifier")):
            raise InstrumentError("each identifier needs a value or a named field")
    entries = []
    for offset, holding in enumerate(holdings):
        clean = {key: value for key, value in holding.items() if key != "_synthetic"}
        key = portfolio_engine.holding_key({**clean, "weight": 1})
        label = str(clean.get("name") or clean.get("identifier") or
                    next((clean[f] for f in IDENTIFIER_FIELDS if clean.get(f)), key)).strip()
        entries.append({"key": key, "label": label, "weight": 1.0 / len(holdings), "raw": clean})
    with connect() as conn:
        return _resolve_items(entries, conn)
