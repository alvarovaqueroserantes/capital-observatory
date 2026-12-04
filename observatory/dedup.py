"""Near-duplicate clustering of discovery leads into independent origins.

News wires are copied widely: many articles share one origin. Counting copies as
corroboration would be a validity error, so leads are clustered by a 64-bit
SimHash over their normalised text, and the earliest member is the origin. This
is dependency-free and works across languages because it only uses bag-of-tokens.
"""

from __future__ import annotations

import hashlib
import re

from .storage import connect

_TOKEN = re.compile(r"\w{2,}", re.UNICODE)
DEFAULT_THRESHOLD = 4


def simhash(text: str, bits: int = 64) -> int:
    tokens = _TOKEN.findall(str(text).lower())
    if not tokens:
        return 0
    vector = [0] * bits
    for token in tokens:
        digest = int(hashlib.md5(token.encode("utf-8")).hexdigest()[:16], 16)
        for index in range(bits):
            vector[index] += 1 if (digest >> index) & 1 else -1
    result = 0
    for index in range(bits):
        if vector[index] > 0:
            result |= 1 << index
    return result


def hamming(first: int, second: int) -> int:
    return bin(first ^ second).count("1")


def cluster(leads: list[dict], threshold: int = DEFAULT_THRESHOLD) -> list[dict]:
    """Assign each lead {lead_id, text} to a cluster; earliest member is origin."""
    if isinstance(threshold, bool) or not isinstance(threshold, int) or threshold < 0:
        raise ValueError("threshold must be a non-negative integer")
    clusters: list[dict] = []
    assignments: list[dict] = []
    for lead in leads:
        lead_id = lead["lead_id"]
        text_hash = simhash(lead.get("text") or "")
        tokens_empty = not _TOKEN.findall(str(lead.get("text") or ""))
        assigned = None
        if not tokens_empty:
            for item in clusters:
                if hamming(item["hash"], text_hash) <= threshold:
                    assigned = item["cluster_id"]
                    break
        if assigned is None:
            assigned = lead_id
            clusters.append({"cluster_id": lead_id, "hash": text_hash})
            assignments.append({"lead_id": lead_id, "cluster_id": assigned, "is_origin": True})
        else:
            assignments.append({"lead_id": lead_id, "cluster_id": assigned, "is_origin": False})
    return assignments


def _leads_query(source_id, language, region, limit):
    query = """
        SELECT lead_id, title, snippet
        FROM discovery_lead
        WHERE (%s::text IS NULL OR source_id = %s)
          AND (%s::text IS NULL OR language = %s)
          AND (%s::text IS NULL OR region = %s)
        ORDER BY occurred_at DESC NULLS LAST, lead_id
    """
    params = [source_id, source_id, language, language, region, region]
    if limit is not None:
        query += " LIMIT %s"
        params.append(limit)
    return query, tuple(params)


def cluster_leads(
    source_id: str | None = None,
    language: str | None = None,
    region: str | None = None,
    threshold: int = DEFAULT_THRESHOLD,
    limit: int | None = None,
    execute: bool = False,
) -> dict:
    """Cluster leads by near-duplicate text; optionally persist cluster ids."""
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
        raise ValueError("limit must be a positive integer")
    query, params = _leads_query(source_id, language, region, limit)
    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
        leads = [
            {"lead_id": row[0], "text": f"{row[1] or ''} {row[2] or ''}".strip()}
            for row in rows
        ]
        assignments = cluster(leads, threshold=threshold)
        origins = sum(1 for item in assignments if item["is_origin"])
        if execute:
            for item in assignments:
                conn.execute(
                    "UPDATE discovery_lead SET cluster_id=%s, is_origin=%s WHERE lead_id=%s",
                    (item["cluster_id"], item["is_origin"], item["lead_id"]),
                )
    return {
        "leads": len(assignments),
        "independent_origins": origins,
        "duplicates": len(assignments) - origins,
        "threshold": threshold,
        "executed": execute,
        "scope": "near-duplicate clustering by SimHash; counts independent origins, not article volume",
    }
