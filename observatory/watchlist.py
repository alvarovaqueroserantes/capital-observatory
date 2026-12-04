"""Local watchlist of identifiers to collect for a source.

A watchlist is a research helper: it records which identifiers (for example fund
CIKs) an operator wants to collect, but it never activates a source and collects
nothing by itself. An explicit refresh performs the bounded collection. It is a
small read/write store over the ``source_watchlist`` table.
"""

from __future__ import annotations

from .storage import connect


class WatchlistError(ValueError):
    """Raised when a watchlist request is malformed."""


def _check(source_id: str, scheme: str, identifier: str) -> tuple[str, str, str]:
    if not source_id or not str(source_id).strip():
        raise WatchlistError("source_id is required")
    if not scheme or not str(scheme).strip():
        raise WatchlistError("scheme is required")
    if not identifier or not str(identifier).strip():
        raise WatchlistError("identifier is required")
    return str(source_id).strip(), str(scheme).strip().upper(), str(identifier).strip()


def add(source_id: str, scheme: str, identifier: str, label: str | None = None) -> dict:
    source_id, scheme, identifier = _check(source_id, scheme, identifier)
    with connect() as conn:
        result = conn.execute(
            """INSERT INTO source_watchlist(source_id, scheme, identifier, label)
               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (source_id, scheme, identifier, label),
        )
    return {
        "source_id": source_id, "scheme": scheme, "identifier": identifier,
        "label": label, "added": bool(getattr(result, "rowcount", 0)),
    }


def remove(source_id: str, scheme: str, identifier: str) -> dict:
    source_id, scheme, identifier = _check(source_id, scheme, identifier)
    with connect() as conn:
        result = conn.execute(
            "DELETE FROM source_watchlist WHERE source_id=%s AND scheme=%s AND identifier=%s",
            (source_id, scheme, identifier),
        )
    return {
        "source_id": source_id, "scheme": scheme, "identifier": identifier,
        "removed": bool(getattr(result, "rowcount", 0)),
    }


def list_watchlist(source_id: str | None = None) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT source_id, scheme, identifier, label, added_at
               FROM source_watchlist
               WHERE (%s::text IS NULL OR source_id = %s)
               ORDER BY source_id, scheme, identifier""",
            (source_id, source_id),
        ).fetchall()
    return [
        {"source_id": row[0], "scheme": row[1], "identifier": row[2],
         "label": row[3], "added_at": row[4]}
        for row in rows
    ]
