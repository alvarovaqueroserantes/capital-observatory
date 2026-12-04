"""Deterministic retrieval over captured original documents.

Dependency-free BM25 retrieval with explicit citations (document path, chunk
index, score). It is the offline baseline for the retrieval layer: it *locates*
passages and returns their provenance, and never authors or promotes a fact.
An optional embedder hook can be added later without changing the citation
contract.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from pathlib import Path

from .storage import connect

_TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")
_ORIGINALS_DIRNAME = "originals"
_MAX_DOCUMENT_BYTES = 5_000_000
_TEXT_CONTENT_TOKENS = ("text/", "xml", "json")
_BM25_K1 = 1.5
_BM25_B = 0.75


def tokenize(text: str) -> list[str]:
    return _TOKEN_PATTERN.findall(str(text).lower())


def chunk_text(text: str, size: int = 800, overlap: int = 100) -> list[str]:
    """Split text into overlapping word windows."""
    if size <= 0:
        raise ValueError("size must be positive")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be in [0, size)")
    words = str(text).split()
    chunks: list[str] = []
    start = 0
    while start < len(words):
        window = words[start:start + size]
        if not window:
            break
        chunks.append(" ".join(window))
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks


def load_documents(paths: list[str | Path]) -> list[dict]:
    """Read text originals into {doc_id, path, text} records."""
    documents = []
    for path in paths:
        source = Path(path)
        documents.append({
            "doc_id": source.name,
            "path": str(source),
            "text": source.read_text(encoding="utf-8", errors="replace"),
        })
    return documents


def build_index(
    documents: list[dict], chunk_size: int = 800, chunk_overlap: int = 100
) -> dict:
    """Build a BM25 index over the chunks of the given documents."""
    chunks: list[dict] = []
    document_frequency: Counter = Counter()
    for document in documents:
        for index, chunk in enumerate(
            chunk_text(document["text"], chunk_size, chunk_overlap)
        ):
            tokens = tokenize(chunk)
            term_frequency = Counter(tokens)
            chunks.append({
                "doc_id": document["doc_id"],
                "path": document["path"],
                "url": document.get("url"),
                "native_id": document.get("native_id") or document["doc_id"],
                "chunk_index": index,
                "text": chunk,
                "length": len(tokens),
                "tf": term_frequency,
            })
            document_frequency.update(set(tokens))
    average_length = (
        sum(chunk["length"] for chunk in chunks) / len(chunks) if chunks else 0.0
    )
    return {
        "chunks": chunks,
        "document_frequency": document_frequency,
        "n_chunks": len(chunks),
        "average_length": average_length,
    }


def search(query: str, index: dict, limit: int = 10) -> list[dict]:
    """Return up to ``limit`` scored chunks, best first, with citations."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    terms = tokenize(query)
    chunks = index.get("chunks") or []
    if not terms or not chunks:
        return []
    document_frequency = index["document_frequency"]
    n_chunks = index["n_chunks"]
    average_length = index["average_length"] or 1.0
    scored: list[tuple[float, dict]] = []
    for chunk in chunks:
        score = 0.0
        for term in terms:
            frequency = chunk["tf"].get(term, 0)
            if not frequency:
                continue
            df = document_frequency.get(term, 0)
            idf = math.log(1 + (n_chunks - df + 0.5) / (df + 0.5))
            denominator = frequency + _BM25_K1 * (
                1 - _BM25_B + _BM25_B * chunk["length"] / average_length
            )
            score += idf * frequency * (_BM25_K1 + 1) / denominator
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda item: (-item[0], item[1]["doc_id"], item[1]["chunk_index"]))
    return [
        {
            "doc_id": chunk["doc_id"],
            "native_id": chunk.get("native_id"),
            "url": chunk.get("url"),
            "path": chunk["path"],
            "chunk_index": chunk["chunk_index"],
            "score": round(score, 6),
            "snippet": chunk["text"][:280],
        }
        for score, chunk in scored[:limit]
    ]


def search_leads(
    query: str,
    language: str | None = None,
    region: str | None = None,
    limit: int = 10,
) -> dict:
    """BM25 search over capture-agnostic discovery leads (title + snippet)."""
    if not query or not str(query).strip():
        raise ValueError("query is required")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    with connect() as conn:
        rows = conn.execute(
            """SELECT lead_id, source_id, url, title, snippet, language, region
               FROM discovery_lead
               WHERE (%s::text IS NULL OR language = %s)
                 AND (%s::text IS NULL OR region = %s)
               ORDER BY occurred_at DESC NULLS LAST, lead_id
               LIMIT 2000""",
            (language, language, region, region),
        ).fetchall()
    documents = [
        {
            "doc_id": str(row[0]),
            "path": row[2],
            "url": row[2],
            "native_id": row[1],
            "text": f"{row[3] or ''} {row[4] or ''}".strip(),
            "language": row[5],
            "region": row[6],
        }
        for row in rows
    ]
    results = search(query, build_index(documents), limit=limit)
    meta = {str(row[0]): row for row in rows}
    enriched = []
    for item in results:
        row = meta.get(item["doc_id"])
        enriched.append({
            "lead_id": int(item["doc_id"]),
            "source_id": row[1] if row else None,
            "url": item.get("url"),
            "language": row[5] if row else None,
            "region": row[6] if row else None,
            "score": item["score"],
            "snippet": item["snippet"],
        })
    return {
        "query": query,
        "language": language,
        "region": region,
        "leads_indexed": len(documents),
        "results": enriched,
        "scope": "captured discovery leads only; a match is a lead, not a filing fact",
    }


def _originals_root() -> Path:
    return Path(os.environ["OBSERVATORY_DATA_DIR"]) / _ORIGINALS_DIRNAME


def _read_original(object_path: str) -> str | None:
    root = _originals_root().resolve()
    target = (root / object_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("original path escapes the originals store")
    if not target.is_file() or target.stat().st_size > _MAX_DOCUMENT_BYTES:
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def load_captured_documents(
    source_id: str | None = None,
    cik: str | None = None,
    accession: str | None = None,
    max_docs: int = 50,
) -> list[dict]:
    """Read captured text originals for a bounded scope into index documents."""
    if not any((source_id, cik, accession)):
        raise ValueError("at least one of source_id, cik or accession is required")
    if isinstance(max_docs, bool) or not isinstance(max_docs, int) or not 1 <= max_docs <= 200:
        raise ValueError("max_docs must be between 1 and 200")
    cik_pattern = None
    if cik is not None:
        if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
            raise ValueError("cik must be a positive SEC CIK with 1 to 10 digits")
        cik_pattern = f"%/data/{int(cik)}/%"
    accession_pattern = f"{accession}:%" if accession else None
    query = """
        SELECT d.native_id, d.canonical_url, dv.object_path, dv.content_type
        FROM document d
        JOIN document_version dv USING(document_id)
        WHERE (%s::text IS NULL OR d.source_id = %s)
          AND (%s::text IS NULL OR d.canonical_url LIKE %s)
          AND (%s::text IS NULL OR d.native_id = %s OR d.native_id LIKE %s)
        ORDER BY dv.public_at DESC NULLS LAST, dv.document_version_id DESC
        LIMIT %s
    """
    with connect() as conn:
        rows = conn.execute(
            query,
            (source_id, source_id, cik_pattern, cik_pattern,
             accession, accession, accession_pattern, max_docs),
        ).fetchall()
    documents: list[dict] = []
    for native_id, url, object_path, content_type in rows:
        if not any(token in (content_type or "").lower() for token in _TEXT_CONTENT_TOKENS):
            continue
        try:
            text = _read_original(object_path)
        except ValueError:
            continue
        if not text:
            continue
        documents.append({
            "doc_id": native_id,
            "native_id": native_id,
            "path": object_path,
            "url": url,
            "text": text,
        })
    return documents


def search_captured_originals(
    query: str,
    source_id: str | None = None,
    cik: str | None = None,
    accession: str | None = None,
    limit: int = 10,
    max_docs: int = 50,
) -> dict:
    """Search captured text originals and return cited passages (not facts)."""
    documents = load_captured_documents(source_id, cik, accession, max_docs)
    results = search(query, build_index(documents), limit=limit)
    return {
        "results": results,
        "documents_indexed": len(documents),
        "scope": (
            "captured original documents only; passages are located and cited, "
            "not endorsed as facts, and unreviewed evidence stays unreviewed"
        ),
    }
