"""Read-only bitemporal entity-graph projection over Postgres.

No graph database is introduced. The graph is a *projection* over the existing
`entity`, `entity_link` and `economic_event` tables (see
`migrations/0002_views.sql`, `entity_graph_edge`). Every edge keeps its validity
window and review status;
this module only reads, never writes, and never promotes an unreviewed relation
to a fact. This follows the recommendation in docs/research/12.
"""

from __future__ import annotations

import re
from datetime import date

from .storage import connect

GRAPH_SCOPE = (
    "projection over local entity_link and economic_event records; a relation "
    "may be unreviewed and is not a verified ownership or control fact"
)


class GraphQueryError(ValueError):
    """Raised when a graph query is malformed or unbounded."""


def _check_entity_id(entity_id) -> int | None:
    if entity_id is None:
        return None
    if isinstance(entity_id, bool) or not isinstance(entity_id, int) or entity_id < 1:
        raise GraphQueryError("entity_id must be a positive integer")
    return entity_id


def _check_as_of(as_of) -> date | None:
    if as_of is None:
        return None
    if isinstance(as_of, date):
        return as_of
    if isinstance(as_of, str):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", as_of):
            raise GraphQueryError("as_of must be a YYYY-MM-DD date")
        try:
            return date.fromisoformat(as_of)
        except ValueError:
            raise GraphQueryError("as_of must be a YYYY-MM-DD date") from None
    raise GraphQueryError("as_of must be a YYYY-MM-DD date or a date")


def _check_paging(limit, offset) -> tuple[int, int]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise GraphQueryError("limit must be between 1 and 200")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise GraphQueryError("offset must be between 0 and 100000")
    return limit, offset


def entity_edges(entity_id=None, as_of=None, limit: int = 100, offset: int = 0) -> dict:
    """Return a bounded page of graph edges valid at an optional date."""
    entity_id = _check_entity_id(entity_id)
    as_of = _check_as_of(as_of)
    limit, offset = _check_paging(limit, offset)
    query = """
        SELECT edge_kind, from_entity_id, to_entity_id, relation_type,
               valid_from, valid_to, review_status, evidence_version_id
        FROM entity_graph_edge
        WHERE (%s::bigint IS NULL OR from_entity_id = %s OR to_entity_id = %s)
          AND (%s::date IS NULL OR valid_from IS NULL OR valid_from <= %s)
          AND (%s::date IS NULL OR valid_to IS NULL OR valid_to > %s)
        ORDER BY edge_kind, from_entity_id, to_entity_id, relation_type, valid_from
        LIMIT %s OFFSET %s
    """
    with connect() as conn:
        rows = conn.execute(
            query,
            (entity_id, entity_id, entity_id, as_of, as_of, as_of, as_of, limit, offset),
        ).fetchall()
    names = (
        "edge_kind", "from_entity_id", "to_entity_id", "relation_type",
        "valid_from", "valid_to", "review_status", "evidence_version_id",
    )
    edges = [dict(zip(names, row)) for row in rows]
    return {
        "edges": edges,
        "returned_edges": len(edges),
        "page_offset": offset,
        "truncated": len(edges) == limit,
        "next_offset": offset + len(edges) if len(edges) == limit else None,
        "scope": GRAPH_SCOPE,
    }


def graph_summary() -> dict:
    """Count entities, links, events and projected edges without writing."""
    query = """
        SELECT (SELECT COUNT(*) FROM entity),
               (SELECT COUNT(*) FROM entity_link),
               (SELECT COUNT(*) FROM economic_event),
               (SELECT COUNT(*) FROM entity_graph_edge)
    """
    with connect() as conn:
        row = conn.execute(query).fetchone()
    counts = row or (0, 0, 0, 0)
    return {
        "entities": counts[0],
        "entity_links": counts[1],
        "economic_events": counts[2],
        "projected_edges": counts[3],
        "scope": GRAPH_SCOPE,
    }
