"""Link discovery leads to canonical entities (CIK/LEI/CNPJ/name).

Turns free-text news/social leads into entity-anchored signals by matching them
against the entities already in the graph. It links leads to identities; it does
**not** assert that a news item is a filing fact or that a mention implies intent.
"""

from __future__ import annotations

import re

from .storage import connect

_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
IDENTIFIER_SCHEMES = {"CIK", "LEI", "CNPJ"}


class EntityLinkError(ValueError):
    """Raised when a link request is malformed."""


def normalize(text: str) -> str:
    return _NON_WORD.sub(" ", str(text).lower()).strip()


def _compile(pattern: str):
    return re.compile(r"\b" + re.escape(pattern) + r"\b", re.IGNORECASE)


def _load_aliases(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT e.entity_id, e.canonical_name, i.scheme, i.identifier
           FROM entity e LEFT JOIN entity_identifier i USING(entity_id)"""
    ).fetchall()
    aliases: list[dict] = []
    seen: set[tuple] = set()
    for entity_id, name, scheme, identifier in rows:
        if name:
            normalized = normalize(name)
            if len(normalized) >= 4:
                key = (entity_id, "name", normalized)
                if key not in seen:
                    seen.add(key)
                    aliases.append({
                        "entity_id": entity_id, "match_type": "name",
                        "confidence": 0.6, "pattern": _compile(normalized),
                    })
        if identifier and scheme in IDENTIFIER_SCHEMES:
            for variant in {str(identifier).strip(), str(identifier).strip().lstrip("0")}:
                if not variant:
                    continue
                key = (entity_id, f"identifier:{scheme}", variant.lower())
                if key in seen:
                    continue
                seen.add(key)
                aliases.append({
                    "entity_id": entity_id, "match_type": f"identifier:{scheme}",
                    "confidence": 1.0, "pattern": _compile(normalize(variant)),
                })
    return aliases


def find_matches(text: str, aliases: list[dict]) -> list[dict]:
    normalized = " " + normalize(text) + " "
    matches: dict[tuple, dict] = {}
    for alias in aliases:
        if alias["pattern"].search(normalized):
            existing = matches.get((alias["entity_id"], alias["match_type"]))
            if existing is None or alias["confidence"] > existing["confidence"]:
                matches[(alias["entity_id"], alias["match_type"])] = {
                    "entity_id": alias["entity_id"],
                    "match_type": alias["match_type"],
                    "confidence": alias["confidence"],
                }
    return list(matches.values())


def link_leads(limit: int = 500, execute: bool = False) -> dict:
    """Match unlinked leads against entities; optionally persist the links."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000:
        raise EntityLinkError("limit must be an integer between 1 and 5000")
    with connect() as conn:
        aliases = _load_aliases(conn)
        rows = conn.execute(
            """SELECT lead_id, title, snippet
               FROM discovery_lead
               WHERE lead_id NOT IN (SELECT DISTINCT lead_id FROM discovery_lead_entity)
               ORDER BY lead_id
               LIMIT %s""",
            (limit,),
        ).fetchall()
        links = 0
        scanned = 0
        for lead_id, title, snippet in rows:
            scanned += 1
            text = f"{title or ''} {snippet or ''}"
            matches = find_matches(text, aliases)
            for match in matches:
                if not execute:
                    continue
                result = conn.execute(
                    """INSERT INTO discovery_lead_entity(lead_id, entity_id, match_type, confidence)
                       VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (lead_id, match["entity_id"], match["match_type"], match["confidence"]),
                )
                if getattr(result, "rowcount", 0):
                    links += 1
    return {
        "aliases": len(aliases),
        "leads_scanned": scanned,
        "links": links,
        "executed": execute,
        "scope": "leads linked to canonical entities; a link is not a filing fact",
    }
