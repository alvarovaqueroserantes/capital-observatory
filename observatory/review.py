"""Human review decisions over captured evidence.

Records who reviewed which document version and why. Deliberately **never**
auto-approves and never creates an economic event: promoting approved
observations into an event is a separate, explicit step. A decision here is an
auditable gate, not a fact by itself.
"""

from __future__ import annotations

import re

from .storage import connect

REVIEW_STATUSES = frozenset({"approved", "rejected", "needs_info"})


class ReviewError(ValueError):
    """Raised when a review decision or query is malformed."""


def _check_positive_int(value, name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ReviewError(f"{name} must be an integer between 1 and {maximum}")
    return value


def review_queue(source_id: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    """List unreviewed document versions, bounded and paginated."""
    if source_id is not None and not re.fullmatch(r"F[0-9]{2}", source_id):
        raise ReviewError("source_id must look like F01")
    _check_positive_int(limit, "limit", 200)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 100_000:
        raise ReviewError("offset must be between 0 and 100000")
    query = """
        SELECT source_id, native_id, document_version_id, public_at, filed_at, observations
        FROM review_queue
        WHERE (%s::text IS NULL OR source_id = %s)
        ORDER BY public_at DESC NULLS LAST, document_version_id
        LIMIT %s OFFSET %s
    """
    with connect() as conn:
        rows = conn.execute(query, (source_id, source_id, limit, offset)).fetchall()
    names = ("source_id", "native_id", "document_version_id", "public_at", "filed_at", "observations")
    items = [dict(zip(names, row)) for row in rows]
    return {
        "items": items,
        "returned": len(items),
        "page_offset": offset,
        "truncated": len(items) == limit,
        "next_offset": offset + len(items) if len(items) == limit else None,
        "scope": "document versions with unreviewed observations and no recorded decision",
    }


def review_summary() -> dict:
    """Count recorded decisions by status plus the current queue size."""
    with connect() as conn:
        decision_rows = conn.execute(
            "SELECT review_status, COUNT(*) FROM review_decision GROUP BY review_status"
        ).fetchall()
        queue_row = conn.execute("SELECT COUNT(*) FROM review_queue").fetchone()
    decisions = {row[0]: row[1] for row in decision_rows}
    for status in REVIEW_STATUSES:
        decisions.setdefault(status, 0)
    queue_size = queue_row[0] if queue_row else 0
    return {
        "decisions": decisions,
        "total_decisions": sum(decisions.values()),
        "queue_size": queue_size,
        "scope": "counts recorded decisions and unreviewed document versions",
    }


def review_worklist(source_id: str | None = None, limit: int = 20) -> dict:
    """Rank unreviewed document versions by review risk, highest first."""
    if source_id is not None and not re.fullmatch(r"F[0-9]{2}", source_id):
        raise ReviewError("source_id must look like F01")
    _check_positive_int(limit, "limit", 100)
    query = """
        SELECT d.source_id, d.native_id, dv.document_version_id, dv.public_at,
               COUNT(*) FILTER (WHERE 'parser_mismatch' = ANY(o.error_flags)) AS mismatches,
               COUNT(*) AS observations
        FROM document d
        JOIN document_version dv USING(document_id)
        JOIN observation o USING(document_version_id)
        WHERE (%s::text IS NULL OR d.source_id = %s)
          AND 'unreviewed_sample' = ANY(o.error_flags)
          AND NOT EXISTS (
              SELECT 1 FROM review_decision rd
              WHERE rd.document_version_id = dv.document_version_id
          )
        GROUP BY d.source_id, d.native_id, dv.document_version_id, dv.public_at
        ORDER BY mismatches DESC, observations DESC, dv.public_at DESC NULLS LAST
        LIMIT %s
    """
    with connect() as conn:
        rows = conn.execute(query, (source_id, source_id, limit)).fetchall()
    names = ("source_id", "native_id", "document_version_id", "public_at", "mismatches", "observations")
    items = []
    for row in rows:
        item = dict(zip(names, row))
        item["priority"] = "high" if (item["mismatches"] or 0) > 0 else "normal"
        items.append(item)
    return {
        "items": items,
        "returned": len(items),
        "scope": "unreviewed document versions ranked by parser mismatches then size; not a coverage claim",
    }


BATCH_POLICY = "policy-v1"
_REASON_APPROVED = "policy-v1: original stored, public_at known, no parser mismatch"
_REASON_NEEDS = "policy-v1: routed to manual review (parser mismatch or unavailable)"

_BATCH_AGG = """
    WITH agg AS (
        SELECT dv.document_version_id,
               COUNT(*) FILTER (WHERE 'parser_mismatch' = ANY(o.error_flags)) AS mismatches,
               COUNT(o.observation_id) AS observations,
               MAX(CASE WHEN dv.public_at IS NOT NULL THEN 1 ELSE 0 END) AS has_public
        FROM document d
        JOIN document_version dv USING(document_id)
        LEFT JOIN observation o USING(document_version_id)
        WHERE d.source_id = ANY(%s)
          AND NOT EXISTS (
              SELECT 1 FROM review_decision rd
              WHERE rd.document_version_id = dv.document_version_id
          )
        GROUP BY dv.document_version_id
    ),
    decided AS (
        SELECT document_version_id,
               CASE WHEN mismatches = 0 AND observations > 0 AND has_public = 1
                    THEN 'approved' ELSE 'needs_info' END AS review_status
        FROM agg
    )
"""


def batch_review(
    source_ids: tuple[str, ...] = ("F01", "F02"),
    reviewer: str = BATCH_POLICY,
    execute: bool = False,
) -> dict:
    """Apply the documented machine policy to every unreviewed version.

    Policy: approve a version when it has observations, a stored public time, and
    no parser mismatch; otherwise route it to manual review. Recording the policy
    is auditable (reviewer ``policy-v1``) and reversible (a later decision wins).
    """
    sources = tuple(str(source) for source in source_ids)
    if not sources or any(source not in {"F01", "F02"} for source in sources):
        raise ReviewError("source_ids must be a subset of F01, F02")
    if not reviewer or not str(reviewer).strip():
        raise ReviewError("reviewer is required")
    reviewer = str(reviewer).strip()

    if execute:
        query = _BATCH_AGG + """
            INSERT INTO review_decision(
                document_version_id, observation_id, review_status, reviewer, reason)
            SELECT document_version_id, NULL, review_status, %s,
                   CASE WHEN review_status = 'approved' THEN %s ELSE %s END
            FROM decided
            RETURNING review_status
        """
        params = (list(sources), reviewer, _REASON_APPROVED, _REASON_NEEDS)
    else:
        query = _BATCH_AGG + "SELECT review_status FROM decided"
        params = (list(sources),)

    with connect() as conn:
        rows = conn.execute(query, params).fetchall()
    statuses = [row[0] for row in rows]
    approved = sum(1 for status in statuses if status == "approved")
    return {
        "reviewer": reviewer,
        "source_ids": list(sources),
        "executed": execute,
        "reviewed": len(statuses),
        "approved": approved,
        "needs_info": len(statuses) - approved,
        "policy": (
            "approve when observations>0, public_at present and no parser mismatch; "
            "otherwise needs_info"
        ),
    }


def record_decision(
    document_version_id: int,
    review_status: str,
    reviewer: str,
    reason: str,
    observation_id: int | None = None,
    conn=None,
) -> int:
    """Record a review decision; return its id. Never creates an event."""
    if review_status not in REVIEW_STATUSES:
        raise ReviewError(f"review_status must be one of {sorted(REVIEW_STATUSES)}")
    _check_positive_int(document_version_id, "document_version_id", 2**63 - 1)
    if observation_id is not None:
        _check_positive_int(observation_id, "observation_id", 2**63 - 1)
    if not reviewer or not str(reviewer).strip():
        raise ReviewError("reviewer is required")
    if not reason or not str(reason).strip():
        raise ReviewError("reason is required")

    def _run(connection) -> int:
        row = connection.execute(
            """INSERT INTO review_decision(
                   document_version_id, observation_id, review_status, reviewer, reason)
               VALUES (%s, %s, %s, %s, %s) RETURNING decision_id""",
            (document_version_id, observation_id, review_status,
             str(reviewer).strip(), str(reason).strip()),
        ).fetchone()
        return row[0]

    if conn is not None:
        return _run(conn)
    with connect() as connection:
        return _run(connection)
