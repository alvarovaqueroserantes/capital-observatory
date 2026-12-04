"""Read-only search over captured discovery leads (news/community).

A lead is a pointer to a public item for human verification, never a filing
fact. This module returns cited leads (source, URL, language, region, time) so a
connected assistant can surface what the multilingual feeds and community
collectors captured, with BM25, semantic (cross-lingual when the multilingual
embedder is configured) or hybrid ranking. It reads only the local store and
writes nothing.
"""

from __future__ import annotations

from datetime import datetime

from . import embeddings
from .retrieval import build_index, search as bm25_search
from .storage import connect

MODES = {"bm25", "semantic", "hybrid"}
MAX_CANDIDATES = 2000
_RRF_K = 60


class LeadSearchError(ValueError):
    """Raised when a lead-search request is malformed."""


def _check_instant(value, name: str) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        instant = value
    else:
        try:
            instant = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            raise LeadSearchError(f"{name} must be an ISO-8601 instant with a timezone") from None
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise LeadSearchError(f"{name} must be an ISO-8601 instant with a timezone")
    return instant


def _load_candidates(conn, language, region, published_from, published_through) -> list[tuple]:
    return conn.execute(
        """SELECT lead_id, source_id, url, title, snippet, language, region, occurred_at
           FROM discovery_lead
           WHERE (%s::text IS NULL OR language = %s)
             AND (%s::text IS NULL OR region = %s)
             AND (%s::timestamptz IS NULL OR occurred_at >= %s)
             AND (%s::timestamptz IS NULL OR occurred_at <= %s)
           ORDER BY occurred_at DESC NULLS LAST, lead_id
           LIMIT %s""",
        (language, language, region, region,
         published_from, published_from, published_through, published_through, MAX_CANDIDATES),
    ).fetchall()


def _row_to_citation(row, score) -> dict:
    lead_id, source_id, url, title, snippet, language, region, occurred_at = row
    return {
        "lead_id": lead_id,
        "source_id": source_id,
        "url": url,
        "title": title,
        "language": language,
        "region": region,
        "occurred_at": occurred_at,
        "score": round(score, 6),
        "snippet": (snippet or "")[:280] or None,
    }


def _bm25_ranking(query, rows) -> list[tuple]:
    documents = [
        {"doc_id": str(row[0]), "path": row[2], "url": row[2],
         "native_id": row[1], "text": f"{row[3] or ''} {row[4] or ''}".strip()}
        for row in rows
    ]
    results = bm25_search(query, build_index(documents), limit=len(documents) or 1)
    return [(item["doc_id"], item["score"]) for item in results]


def _semantic_ranking(conn, query, rows) -> tuple[list[tuple], str | None]:
    if not rows:
        return [], None
    embedder = embeddings.get_embedder()
    by_id = {row[0]: row for row in rows}
    vectors = conn.execute(
        "SELECT lead_id, vector FROM lead_embedding WHERE model = %s AND lead_id = ANY(%s)",
        (embedder.name, list(by_id)),
    ).fetchall()
    if not vectors:
        return [], (
            "no stored embeddings for the active model; run the embed-leads task so "
            "semantic and cross-lingual search can work"
        )
    query_vector = embedder.embed([query])[0]
    scored = []
    for lead_id, vector in vectors:
        vector = list(vector)
        if len(vector) != len(query_vector):
            continue
        scored.append((str(lead_id), embeddings.cosine(query_vector, vector)))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored, None


def _rrf(*rankings) -> list[tuple]:
    scores: dict[str, float] = {}
    rows_by_id: dict[str, tuple] = {}
    for ranking in rankings:
        for rank, (doc_id, _score) in enumerate(ranking):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (_RRF_K + rank + 1)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def search_leads_evidence(
    query: str,
    *,
    language: str | None = None,
    region: str | None = None,
    mode: str = "bm25",
    published_from=None,
    published_through=None,
    limit: int = 10,
    offset: int = 0,
) -> dict:
    """Search captured discovery leads and return cited matches (a lead, not a fact)."""
    if not query or not str(query).strip():
        raise LeadSearchError("query is required")
    if len(query) > 500:
        raise LeadSearchError("query must be at most 500 characters")
    if mode not in MODES:
        raise LeadSearchError(f"mode must be one of {sorted(MODES)}")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise LeadSearchError("limit must be between 1 and 50")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise LeadSearchError("offset must be between 0 and 100000")
    published_from = _check_instant(published_from, "published_from")
    published_through = _check_instant(published_through, "published_through")
    if published_from and published_through and published_from > published_through:
        raise LeadSearchError("published_from must not be later than published_through")

    with connect() as conn:
        rows = _load_candidates(conn, language, region, published_from, published_through)
        by_id = {str(row[0]): row for row in rows}
        note = None
        bm25_ranking = _bm25_ranking(query, rows) if mode in {"bm25", "hybrid"} and rows else []
        semantic_ranking: list[tuple] = []
        if mode in {"semantic", "hybrid"}:
            semantic_ranking, semantic_note = _semantic_ranking(conn, query, rows)
            if mode == "semantic" and semantic_note:
                note = semantic_note
        if mode == "semantic":
            ranking = semantic_ranking
        elif mode == "hybrid":
            ranking = _rrf(bm25_ranking, semantic_ranking) if semantic_ranking else bm25_ranking
        else:
            ranking = bm25_ranking

    total = len(ranking)
    page = ranking[offset:offset + limit]
    results = [_row_to_citation(by_id[doc_id], score) for doc_id, score in page if doc_id in by_id]
    return {
        "query": query,
        "mode": mode,
        "language": language,
        "region": region,
        "candidates": len(rows),
        "total_matched": total,
        "returned": len(results),
        "offset": offset,
        "truncated": offset + limit < total,
        "next_offset": offset + limit if offset + limit < total else None,
        "note": note,
        "results": results,
        "scope": (
            "captured discovery leads only; a match is a lead for verification, not a "
            "filing fact, and leads are attributed to their original source"
        ),
    }
