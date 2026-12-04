"""Semantic / cross-lingual retrieval over discovery leads.

A pluggable embedder is used: by default a dependency-free hashing embedder
(deterministic, same-language), or a real multilingual model when
``OBSERVATORY_EMBEDDING_MODEL`` is set and the optional ``embeddings`` extra
(``fastembed``) is installed — then a query in one language can retrieve leads in
another. Vectors are stored in ``lead_embedding``; search is cosine similarity.
A match remains a lead, never a filing fact.
"""

from __future__ import annotations

import hashlib
import math
import os
import re

from .storage import connect

_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
DEFAULT_DIM = 256


class EmbeddingError(RuntimeError):
    """Raised when the embedder or an embedding request is malformed."""


def _tokens(text: str) -> list[str]:
    return _NON_WORD.sub(" ", str(text).lower()).split()


def cosine(first: list[float], second: list[float]) -> float:
    if len(first) != len(second):
        raise EmbeddingError("vectors must have the same dimension")
    dot = sum(a * b for a, b in zip(first, second))
    norm_a = math.sqrt(sum(a * a for a in first))
    norm_b = math.sqrt(sum(b * b for b in second))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class HashingEmbedder:
    """Deterministic, dependency-free bag-of-tokens embedder (same-language)."""

    def __init__(self, dim: int = DEFAULT_DIM):
        self.dim = dim
        self.name = f"hashing-{dim}"

    def embed(self, texts) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dim
            for token in _tokens(text):
                digest = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
                index = digest % self.dim
                vector[index] += 1.0 if (digest >> 7) & 1 else -1.0
            vectors.append(vector)
        return vectors


def fastembed_embedder(model: str):
    try:
        from fastembed import TextEmbedding  # type: ignore
    except ImportError:
        raise EmbeddingError(
            "fastembed is not installed; install the 'embeddings' extra or unset "
            "OBSERVATORY_EMBEDDING_MODEL"
        ) from None
    engine = TextEmbedding(model_name=model)

    class _FastEmbed:
        name = f"fastembed:{model}"

        def embed(self, texts) -> list[list[float]]:
            return [list(vector) for vector in engine.embed(list(texts))]

    return _FastEmbed()


def get_embedder(model: str | None = None):
    """Return a multilingual embedder when configured, else the hashing fallback."""
    chosen = model or os.environ.get("OBSERVATORY_EMBEDDING_MODEL")
    if chosen:
        return fastembed_embedder(chosen)
    return HashingEmbedder()


def _lead_text(title, snippet) -> str:
    return f"{title or ''} {snippet or ''}".strip()


def embed_leads(limit: int | None = None, model: str | None = None, execute: bool = False) -> dict:
    """Embed leads that have no vector for the chosen model yet."""
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
        raise EmbeddingError("limit must be a positive integer")
    embedder = get_embedder(model)
    query = """
        SELECT lead_id, title, snippet
        FROM discovery_lead
        WHERE lead_id NOT IN (SELECT lead_id FROM lead_embedding WHERE model = %s)
        ORDER BY lead_id
    """
    params: list = [embedder.name]
    if limit is not None:
        query += " LIMIT %s"
        params.append(limit)
    with connect() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()
        texts = [_lead_text(row[1], row[2]) for row in rows]
        vectors = embedder.embed(texts) if texts else []
        written = 0
        if execute:
            for (lead_id, _title, _snippet), vector in zip(rows, vectors):
                result = conn.execute(
                    """INSERT INTO lead_embedding(lead_id, model, dim, vector)
                       VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (lead_id, embedder.name, len(vector), vector),
                )
                if getattr(result, "rowcount", 0):
                    written += 1
    return {
        "model": embedder.name,
        "leads_embedded": len(rows),
        "written": written,
        "dim": getattr(embedder, "dim", None),
        "executed": execute,
        "scope": "embedding store over discovery leads; not a filing fact",
    }


def semantic_search(
    query: str,
    language: str | None = None,
    region: str | None = None,
    top_k: int = 10,
    model: str | None = None,
) -> dict:
    """Cosine-similarity search over stored lead embeddings."""
    if not query or not str(query).strip():
        raise EmbeddingError("query is required")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 50:
        raise EmbeddingError("top_k must be between 1 and 50")
    embedder = get_embedder(model)
    query_vector = embedder.embed([query])[0]
    sql = """
        SELECT le.lead_id, le.vector, dl.source_id, dl.url, dl.title, dl.language, dl.region
        FROM lead_embedding le
        JOIN discovery_lead dl USING(lead_id)
        WHERE le.model = %s
          AND (%s::text IS NULL OR dl.language = %s)
          AND (%s::text IS NULL OR dl.region = %s)
    """
    with connect() as conn:
        rows = conn.execute(
            sql, (embedder.name, language, language, region, region)
        ).fetchall()
    scored = []
    for lead_id, vector, source_id, url, title, lang, reg in rows:
        vector = list(vector) if not isinstance(vector, list) else vector
        if len(vector) != len(query_vector):
            continue
        scored.append((cosine(query_vector, vector), lead_id, source_id, url, title, lang, reg))
    scored.sort(key=lambda item: item[0], reverse=True)
    results = [
        {"lead_id": lead_id, "source_id": source_id, "url": url, "title": title,
         "language": lang, "region": reg, "score": round(score, 6)}
        for score, lead_id, source_id, url, title, lang, reg in scored[:top_k]
    ]
    return {
        "query": query,
        "model": embedder.name,
        "candidates": len(scored),
        "results": results,
        "scope": "semantic search over captured leads; a match is a lead, not a filing fact",
    }
