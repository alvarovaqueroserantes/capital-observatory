"""Daily digest of source health and recent capture activity.

Read-only. Reports failures and gaps explicitly: a failed check is shown as a
failure, never as "no activity". Research-state incidents (sample_only,
not_connected) are reported as notices, not failures. It does not collect data.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .storage import connect

FAILURE_STATUSES = frozenset({"failed", "blocked_by_terms"})


def _check_hours(hours: int) -> int:
    if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 168:
        raise ValueError("hours must be an integer between 1 and 168")
    return hours


def build_digest(hours: int = 24) -> dict:
    """Summarize source states, recent ingestion runs and new documents."""
    hours = _check_hours(hours)
    with connect() as conn:
        source_rows = conn.execute(
            """SELECT r.source_id, r.state, s.status, s.last_success_at, s.incident
               FROM source_registry r JOIN source_status s USING(source_id)
               ORDER BY r.source_id"""
        ).fetchall()
        run_rows = conn.execute(
            """SELECT status, COUNT(*) FROM ingestion_run
               WHERE started_at >= now() - make_interval(hours => %s)
               GROUP BY status""",
            (hours,),
        ).fetchall()
        new_docs_row = conn.execute(
            """SELECT COUNT(*) FROM document_version
               WHERE ingested_at >= now() - make_interval(hours => %s)""",
            (hours,),
        ).fetchone()

    sources = [
        {
            "source_id": row[0], "state": row[1], "status": row[2],
            "last_success_at": row[3], "incident": row[4],
        }
        for row in source_rows
    ]
    runs = {row[0]: row[1] for row in run_rows}
    failures = [
        {"source_id": item["source_id"], "status": item["status"], "incident": item["incident"]}
        for item in sources
        if item["status"] in FAILURE_STATUSES
    ]
    # Research states such as sample_only / not_connected are not failures; their
    # incident text is an informational notice, kept separately so that a status
    # of "research" is never reported as an outage.
    notices = [
        {"source_id": item["source_id"], "status": item["status"], "incident": item["incident"]}
        for item in sources
        if item["status"] not in FAILURE_STATUSES and item["incident"]
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_hours": hours,
        "sources": sources,
        "recent_runs": runs,
        "new_documents": new_docs_row[0] if new_docs_row else 0,
        "failures": failures,
        "notices": notices,
        "scope": (
            "local source health and capture counts; a failed source is a failure, "
            "never zero activity; no source is collected by this digest"
        ),
    }
