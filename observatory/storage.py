"""Durable original documents and minimal provenance records."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"])


MIGRATIONS_DIRNAME = "migrations"
SCHEMA_MIGRATION_TABLE = (
    "CREATE TABLE IF NOT EXISTS schema_migration ("
    " version text PRIMARY KEY,"
    " applied_at timestamptz NOT NULL DEFAULT now())"
)


def migration_files() -> list[Path]:
    """Return the ordered, non-empty list of SQL migration files."""
    directory = Path(__file__).with_name(MIGRATIONS_DIRNAME)
    if not directory.is_dir():
        raise RuntimeError("migrations directory is missing")
    files = sorted(path for path in directory.glob("*.sql") if path.is_file())
    if not files:
        raise RuntimeError("no SQL migrations found")
    return files


def apply_migrations(conn) -> list[str]:
    """Apply any pending SQL migrations in order; return the versions applied.

    Migrations are additive and idempotent, so a database created by an earlier
    schema form is upgraded safely and each file is recorded in
    ``schema_migration`` exactly once.
    """
    conn.execute(SCHEMA_MIGRATION_TABLE)
    applied = {
        row[0] for row in conn.execute("SELECT version FROM schema_migration").fetchall()
    }
    newly_applied: list[str] = []
    for path in migration_files():
        version = path.stem
        if version in applied:
            continue
        conn.execute(path.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migration(version) VALUES (%s)", (version,))
        newly_applied.append(version)
    return newly_applied


def migrate() -> None:
    with connect() as conn:
        apply_migrations(conn)
        for source_id, name, url in (
            ("F01", "SEC 13F", "https://www.sec.gov/edgar.shtml"),
            ("F02", "SEC Forms 3/4/5", "https://www.sec.gov/edgar.shtml"),
        ):
            conn.execute(
                """INSERT INTO source_registry(source_id,name,authority_url,jurisdiction,state)
                   VALUES (%s,%s,%s,'US','research') ON CONFLICT(source_id) DO NOTHING""",
                (source_id, name, url),
            )
            conn.execute(
                """INSERT INTO source_status(source_id,status)
                   VALUES (%s,'unverified') ON CONFLICT(source_id) DO NOTHING""",
                (source_id,),
            )

        political_sources = (
            {
                "source_id": "F05",
                "name": "U.S. House financial disclosures",
                "url": "https://disclosures-clerk.house.gov/FinancialDisclosure",
                "access_method": "Official Clerk search and annual archive links; no automated retrieval implemented.",
                "rights_storage": "Not cleared for systematic retention; intended-use review is required before collecting report contents.",
                "rights_display": "Not cleared for report excerpts or derived person-level outputs; respect statutory prohibited uses.",
                "rights_redistribution": "Not cleared. 5 U.S.C. § 13107(c) restricts commercial use except news/communications media for public dissemination, and other specified uses.",
                "cadence": "No data-collection schedule. Recheck cadence to be selected after access and rights review.",
                "rate_limit": "Automated request limits and permitted bulk method not yet verified.",
                "amendment_signal": "PTR and annual-report amendments are present in filing forms; amendment linking has not been tested.",
                "history_window": "Official archive lists year downloads from 2008 through 2026; completeness, formats, and eligible filer coverage remain unverified.",
                "scope_note": "Covered House members, candidates, officers, and employees only. PTRs are delayed disclosures with amount ranges; not all public officials or a real-time feed.",
                "cost_note": "No fee measured. Legal review, archive parsing, OCR, and manual validation costs are unknown.",
            },
            {
                "source_id": "F06",
                "name": "U.S. Senate financial disclosures",
                "url": "https://efdsearch.senate.gov/search/home/",
                "access_method": "Official Senate eFD public search; no automated retrieval implemented.",
                "rights_storage": "Not cleared for systematic retention; intended-use review is required before collecting report contents.",
                "rights_display": "Not cleared for report excerpts or derived person-level outputs; respect statutory prohibited uses.",
                "rights_redistribution": "Not cleared. Senate guidance cites 5 U.S.C. § 13107(c), including restrictions on commercial use except news/communications media for public dissemination.",
                "cadence": "No data-collection schedule. New-report latency and change detection have not been measured.",
                "rate_limit": "Automated request limits and permitted bulk method not yet verified.",
                "amendment_signal": "Senate reports can be amended; stable IDs and amendment relationships have not been tested.",
                "history_window": "Member and candidate reports are available online beginning in 2012; public inspection is generally time-limited. Completeness and historical retrieval need testing.",
                "scope_note": "Senate members, candidates, and other covered Senate/legislative filers; not all politicians. PTRs are delayed disclosures with amount ranges, not a real-time feed.",
                "cost_note": "No fee measured. Legal review, search automation, OCR, and manual validation costs are unknown.",
            },
            {
                "source_id": "F07",
                "name": "U.S. Office of Government Ethics disclosures",
                "url": "https://www.oge.gov/Web/OGE.nsf/Officials%20Individual%20Disclosures%20Search%20Collection?OpenForm",
                "access_method": "Official OGE search collection for specified filer groups; other records require a named Form 201 request to OGE or the employing agency. No automated retrieval implemented.",
                "rights_storage": "Not cleared for systematic retention; access workflow and intended-use review are required before collecting report contents.",
                "rights_display": "Not cleared for report excerpts or derived person-level outputs; respect statutory prohibited uses.",
                "rights_redistribution": "Not cleared. OGE's collection and Form 201 warn against commercial use except news/communications media for public dissemination, and other specified uses.",
                "cadence": "No data-collection schedule. Directly posted records and request-by-request records have different availability.",
                "rate_limit": "No bulk feed or automated request entitlement verified; Form 201 is an individual request process.",
                "amendment_signal": "Amendments and OGE disposition labels may appear; update behavior has not been tested.",
                "history_window": "OGE states that most reports are destroyed after 6–7 years; posted reports date from 2015. A 15-year history is not available from this collection alone.",
                "scope_note": "OGE directly serves specified senior filers and categories; many other agency employees require requests to their employing agency. Not a census of executive officials.",
                "cost_note": "No fee measured. Individual Form 201 requests, agency response time, legal review, and parsing costs are unknown.",
            },
        )
        gates = json.dumps({
            "G1": False, "G2": False, "G3": False,
            "G4": False, "G5": False, "G6": False,
            "legal_use_review_required": True,
            "automated_collection_implemented": False,
        })
        for source in political_sources:
            conn.execute(
                """INSERT INTO source_registry(
                       source_id,name,authority_url,jurisdiction,state,access_method,
                       rights_storage,rights_display,rights_redistribution,cadence,
                       rate_limit,amendment_signal,history_window,scope_note,cost_note,gates
                   ) VALUES (%s,%s,%s,'US','research',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                   ON CONFLICT(source_id) DO NOTHING""",
                (
                    source["source_id"], source["name"], source["url"],
                    source["access_method"], source["rights_storage"],
                    source["rights_display"], source["rights_redistribution"],
                    source["cadence"], source["rate_limit"], source["amendment_signal"],
                    source["history_window"], source["scope_note"], source["cost_note"],
                    gates,
                ),
            )
            conn.execute(
                """INSERT INTO source_status(source_id,status,incident)
                   VALUES (%s,'not_connected','No report data collected; G1–G6 remain open.')
                   ON CONFLICT(source_id) DO NOTHING""",
                (source["source_id"],),
            )


def begin_run(source_id: str, version: str) -> int:
    with connect() as conn:
        row = conn.execute(
            """INSERT INTO ingestion_run(source_id,status,collector_version)
               VALUES (%s,'running',%s) RETURNING run_id""",
            (source_id, version),
        ).fetchone()
        conn.execute(
            "UPDATE source_status SET last_checked_at=now(),status='running' WHERE source_id=%s",
            (source_id,),
        )
        return row[0]


def finish_run(run_id: int, source_id: str, *, discovered: int, stored: int,
               error: str | None = None, watermark: str | None = None) -> None:
    with connect() as conn:
        conn.execute(
            """UPDATE ingestion_run SET finished_at=now(),status=%s,
               discovered_count=%s,stored_count=%s,error_text=%s,watermark=%s
               WHERE run_id=%s""",
            ("failed" if error else "success", discovered, stored, error, watermark, run_id),
        )
        conn.execute(
            """UPDATE source_status SET last_checked_at=now(),
               last_success_at=CASE WHEN %s::text IS NULL THEN now() ELSE last_success_at END,
               status=%s,incident=%s WHERE source_id=%s""",
            (error, "failed" if error else "ok", error, source_id),
        )


def source_is_enabled(source_id: str) -> bool:
    with connect() as conn:
        row = conn.execute(
            "SELECT state,gates FROM source_registry WHERE source_id=%s", (source_id,)
        ).fetchone()
        return bool(row and row[0] == "enabled" and
                    all(row[1].get(f"G{i}") is True for i in range(1, 7)))


def store_document(*, source_id: str, native_id: str, url: str,
                   content: bytes, content_type: str, filed_at: datetime | None,
                   public_at: datetime | None, precision: str,
                   parser_version: str | None = None,
                   filed_time_precision: str = "unknown",
                   period_end_at: datetime | None = None,
                   period_end_precision: str = "unknown") -> tuple[int, bool]:
    """Return document version ID and whether the original bytes were new."""
    digest = hashlib.sha256(content).hexdigest()
    root = Path(os.environ["OBSERVATORY_DATA_DIR"]) / "originals"
    target = root / source_id / digest[:2] / digest
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_bytes(content)
        os.replace(temporary, target)
    now = datetime.now(timezone.utc)
    with connect() as conn:
        document_id = conn.execute(
            """INSERT INTO document(source_id,native_id,canonical_url)
               VALUES (%s,%s,%s) ON CONFLICT(source_id,native_id)
               DO UPDATE SET canonical_url=EXCLUDED.canonical_url RETURNING document_id""",
            (source_id, native_id, url),
        ).fetchone()[0]
        existing = conn.execute(
            "SELECT document_version_id FROM document_version WHERE document_id=%s AND sha256=%s",
            (document_id, digest),
        ).fetchone()
        if existing:
            return existing[0], False
        prior = conn.execute(
            """SELECT document_version_id FROM document_version
               WHERE document_id=%s ORDER BY retrieved_at DESC LIMIT 1""",
            (document_id,),
        ).fetchone()
        version_id = conn.execute(
            """INSERT INTO document_version(document_id,sha256,content_type,object_path,
               retrieved_at,first_observed_at,ingested_at,filed_at,filed_time_precision,
               public_at,public_time_precision,period_end_at,period_end_precision,
               supersedes_version_id,parser_version)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING document_version_id""",
            (document_id, digest, content_type, str(target.relative_to(root)), now, now, now,
             filed_at, filed_time_precision, public_at, precision, period_end_at,
             period_end_precision, prior[0] if prior else None, parser_version),
        ).fetchone()[0]
        return version_id, True
