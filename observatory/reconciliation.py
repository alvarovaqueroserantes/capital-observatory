"""Reproducible field reconciliation for one captured filing accession.

Turns the scattered observations, versions, flags and review decisions of a
single accession into one documented report with a checklist, so the roadmap
stage-2 manual/field review can be performed and evidenced. Read-only: it does
not approve anything or promote an event.
"""

from __future__ import annotations

import re

from .storage import connect

SOURCE_IDS = {"F01", "F02"}
KNOWN_FLAG = "parser_mismatch"
UNREVIEWED_FLAG = "unreviewed_sample"


def _check(source_id: str, accession: str) -> tuple[str, str]:
    if source_id not in SOURCE_IDS:
        raise ValueError("source_id must be F01 or F02")
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("accession must use the SEC format 0000000000-00-000000")
    return source_id, accession


def reconcile(source_id: str, accession: str) -> dict:
    """Build the reconciliation report for one accession. Read-only."""
    source_id, accession = _check(source_id, accession)
    accession_like = accession + ":%"

    with connect() as conn:
        version_rows = conn.execute(
            """SELECT dv.document_version_id, d.native_id, d.canonical_url, dv.sha256,
                      dv.content_type, dv.filed_at, dv.filed_time_precision, dv.public_at,
                      dv.public_time_precision, dv.period_end_at, dv.parser_version,
                      dv.supersedes_version_id
               FROM document d JOIN document_version dv USING(document_id)
               WHERE d.source_id=%s AND (d.native_id=%s OR d.native_id LIKE %s)
               ORDER BY dv.document_version_id""",
            (source_id, accession, accession_like),
        ).fetchall()
        count_rows = conn.execute(
            """SELECT o.field_name, o.parser_version, COUNT(*),
                      COUNT(*) FILTER (WHERE o.error_flags <> '{}')
               FROM observation o
               JOIN document_version dv USING(document_version_id)
               JOIN document d USING(document_id)
               WHERE d.source_id=%s AND (d.native_id=%s OR d.native_id LIKE %s)
               GROUP BY o.field_name, o.parser_version
               ORDER BY o.field_name, o.parser_version""",
            (source_id, accession, accession_like),
        ).fetchall()
        flag_rows = conn.execute(
            """SELECT flag, COUNT(*)
               FROM observation o
               JOIN document_version dv USING(document_version_id)
               JOIN document d USING(document_id),
               LATERAL unnest(o.error_flags) AS flag
               WHERE d.source_id=%s AND (d.native_id=%s OR d.native_id LIKE %s)
               GROUP BY flag ORDER BY COUNT(*) DESC""",
            (source_id, accession, accession_like),
        ).fetchall()
        decision_rows = conn.execute(
            """SELECT rd.review_status, rd.reviewer, rd.reason, rd.decided_at
               FROM review_decision rd
               JOIN document_version dv USING(document_version_id)
               JOIN document d USING(document_id)
               WHERE d.source_id=%s AND (d.native_id=%s OR d.native_id LIKE %s)
               ORDER BY rd.decided_at""",
            (source_id, accession, accession_like),
        ).fetchall()

    version_names = (
        "document_version_id", "native_id", "canonical_url", "sha256", "content_type",
        "filed_at", "filed_time_precision", "public_at", "public_time_precision",
        "period_end_at", "parser_version", "supersedes_version_id",
    )
    versions = [dict(zip(version_names, row)) for row in version_rows]
    counts = [
        {"field_name": row[0], "parser_version": row[1], "observations": row[2], "flagged": row[3]}
        for row in count_rows
    ]
    flags = {row[0]: row[1] for row in flag_rows}
    decisions = [
        {"review_status": row[0], "reviewer": row[1], "reason": row[2], "decided_at": row[3]}
        for row in decision_rows
    ]

    total_observations = sum(item["observations"] for item in counts)
    transaction_rows = sum(
        item["observations"] for item in counts if item["field_name"] == "transaction_record"
    )
    holding_rows = sum(
        item["observations"] for item in counts if item["field_name"] == "holding_record"
    )
    has_original = bool(versions)
    times_ok = bool(versions) and all(
        version["filed_at"] and version["public_at"]
        and version["public_time_precision"] != "unknown"
        for version in versions
    )
    reviewed = any(decision["review_status"] == "approved" for decision in decisions)
    unreviewed = flags.get(UNREVIEWED_FLAG, 0)
    mismatches = flags.get(KNOWN_FLAG, 0)
    has_amendment = any(version["supersedes_version_id"] for version in versions)

    checklist = [
        {"item": "original stored with SHA-256", "state": "pass" if has_original else "pending"},
        {"item": "filing and public times recorded", "state": "pass" if times_ok else "pending"},
        {"item": "approved review decision recorded",
         "state": "pass" if reviewed else "pending"},
        {"item": "no parser mismatches",
         "state": "attention" if mismatches else "pass"},
        {"item": "amendment lineage recorded",
         "state": "pass" if has_amendment else "not_applicable"},
        {"item": "no unreviewed observations",
         "state": "pass" if unreviewed == 0 else "pending"},
    ]

    return {
        "source_id": source_id,
        "accession": accession,
        "versions": versions,
        "observations": {
            "total": total_observations,
            "transaction_rows": transaction_rows,
            "holding_rows": holding_rows,
            "by_field_and_parser": counts,
        },
        "flags": flags,
        "decisions": decisions,
        "amendment_lineage_present": has_amendment,
        "checklist": checklist,
        "scope": (
            "read-only reconciliation of the captured accession; it records the "
            "state of review evidence and does not approve anything"
        ),
    }
