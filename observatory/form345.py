"""Bounded, resumable SEC Form 3/4/5 history capture for approved issuers."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from .form4 import parse_form345_submission
from .sec import company_filings, fetch_bytes, fetch_json
from .storage import begin_run, connect, finish_run, store_document

PARSER_VERSION = "sec-form345-xml-0.1.0"
MIN_HISTORICAL_DATE = date(2006, 1, 1)
MAX_BATCH_SIZE = 2_000
APPROVED_F02_ISSUERS = {
    "1067983": "Berkshire Hathaway",
    "1318605": "Tesla",
}
F02_FORMS = {"3", "3/A", "4", "4/A", "5", "5/A"}


def _day_at_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.combine(date.fromisoformat(value), time.min, tzinfo=timezone.utc)


def _scope_excluded_f02_accessions() -> set[str]:
    with connect() as conn:
        exclusion_rows = conn.execute(
            """SELECT error_text FROM ingestion_run
               WHERE source_id='F02' AND status='skipped'
                 AND LEFT(error_text,15)='scope_excluded:'"""
        ).fetchall()
    return {
        match.group(1)
        for (message,) in exclusion_rows
        if (match := re.match(r"scope_excluded: accession=(\d{10}-\d{2}-\d{6});", message or ""))
    }


def _captured_f02_accessions() -> set[str]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT d.native_id
               FROM document d
               WHERE d.source_id='F02'
                 AND d.native_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'
                 AND EXISTS (
                     SELECT 1 FROM document_version dv
                     JOIN observation o USING(document_version_id)
                     WHERE dv.document_id=d.document_id
                 )"""
        ).fetchall()
    return {row[0] for row in rows} | _scope_excluded_f02_accessions()


def _set_f02_batch_status(captured_count: int, excluded_count: int) -> None:
    incident = (
        f"F02 research batch completed: {captured_count} approved-issuer filing originals captured; "
        f"{excluded_count} issuer-CIK mismatches durably excluded; all observations remain unreviewed"
    )
    with connect() as conn:
        conn.execute(
            """UPDATE source_status SET last_checked_at=now(),status='sample_only',incident=%s
               WHERE source_id='F02'""",
            (incident,),
        )


def _capture_form345_filing(cik_num: int, filing: dict) -> dict:
    form = filing["form"]
    accession = filing["accession"]
    if form not in F02_FORMS:
        raise ValueError("Unsupported SEC Form 3/4/5 type")
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")

    digits = accession.replace("-", "")
    original_url = (
        f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{digits}/{accession}.txt"
    )
    run_id = begin_run("F02", PARSER_VERSION)
    stored = 0
    try:
        original = fetch_bytes(original_url, "text/plain, application/xml")
        observations = parse_form345_submission(original)
        metadata = next(
            (row["parsed_value"] for row in observations
             if row["field_name"] == "filing_metadata"),
            {},
        )
        document_type = str(metadata.get("documentType") or "").strip().upper()
        if document_type not in {form.upper(), form.split("/")[0].upper()}:
            raise ValueError(
                f"SEC filing index type {form} does not match XML document type {document_type or 'missing'}"
            )
        issuer = metadata.get("issuer") or {}
        issuer_cik = issuer.get("issuerCik") if isinstance(issuer, dict) else None
        if not isinstance(issuer_cik, (str, int)) or not re.fullmatch(r"\d{1,10}", str(issuer_cik)):
            raise ValueError("SEC XML issuer CIK is missing or invalid")
        if int(issuer_cik) != cik_num:
            reason = (
                f"scope_excluded: accession={accession}; index_cik={cik_num:010d}; "
                f"xml_issuer_cik={issuer_cik}; not in approved F02 issuer scope"
            )
            with connect() as conn:
                conn.execute(
                    """UPDATE ingestion_run SET finished_at=now(),status='skipped',
                       discovered_count=1,stored_count=0,error_text=%s,watermark=%s
                       WHERE run_id=%s""",
                    (reason, filing.get("accepted"), run_id),
                )
                conn.execute(
                    """UPDATE source_status SET last_checked_at=now(),status='sample_only',
                       incident='A candidate Form 3/4/5 was excluded after its SEC XML issuer CIK fell outside the approved F02 scope'
                       WHERE source_id='F02'"""
                )
            return {
                "status": "scope_excluded", "cik": f"{cik_num:010d}",
                "form": form, "accession": accession,
                "filing_date": filing["filing_date"],
                "xml_issuer_cik": issuer_cik,
                "reason": "SEC XML issuer CIK is outside the approved F02 scope",
            }

        filed_at = _day_at_utc(filing["filing_date"])
        period_end_at = _day_at_utc(metadata.get("periodOfReport") or filing.get("report_date"))
        accepted = filing.get("accepted")
        available_at = None
        availability_precision = "unknown"
        if accepted:
            accepted_at = datetime.fromisoformat(accepted.replace("Z", "+00:00"))
            if accepted_at.tzinfo is None or accepted_at.utcoffset() is None:
                raise ValueError("SEC acceptance timestamp has no timezone")
            available_at = accepted_at.astimezone(timezone.utc) + timedelta(minutes=1)
            availability_precision = "acceptance_plus_one_minute_proxy"

        version_id, is_new = store_document(
            source_id="F02", native_id=accession, url=original_url, content=original,
            content_type="text/plain; SEC complete submission", filed_at=filed_at,
            public_at=available_at, precision=availability_precision,
            parser_version=PARSER_VERSION, filed_time_precision="filing_date_only",
            period_end_at=period_end_at,
            period_end_precision="report_date_only" if period_end_at else "unknown",
        )
        with connect() as conn:
            for item in observations:
                conn.execute(
                    """INSERT INTO observation(document_version_id,source_location,field_name,
                       literal_value,parsed_value,parser_version,error_flags)
                       VALUES (%s,%s,%s,%s,%s,%s,ARRAY['unreviewed_sample'])
                       ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                       DO NOTHING""",
                    (version_id, item["source_location"], item["field_name"],
                     item["literal_value"], json.dumps(item["parsed_value"]), PARSER_VERSION),
                )
        stored = int(is_new)
        finish_run(run_id, "F02", discovered=1, stored=stored, watermark=accepted)
        with connect() as conn:
            conn.execute(
                """UPDATE source_status SET status='sample_only',
                   incident='Approved-issuer F02 history captured for research; all observations remain unreviewed'
                   WHERE source_id='F02'"""
            )
        return {
            "status": "captured", "cik": f"{cik_num:010d}",
            "form": form, "accession": accession,
            "filing_date": filing["filing_date"],
            "available_at_proxy": available_at.isoformat() if available_at else None,
            "availability_precision": availability_precision,
            "sha256": hashlib.sha256(original).hexdigest(),
            "observations": len(observations), "stored_new_document": is_new,
        }
    except Exception as exc:
        finish_run(run_id, "F02", discovered=1, stored=stored,
                   error=f"{type(exc).__name__}: {exc}", watermark=filing.get("accepted"))
        raise


def backfill_approved_f02(
    start_date: date,
    end_date: date,
    batch_size: int = 100,
    execute: bool = False,
) -> dict:
    """Dry-run or resumably capture SEC originals for the approved F02 issuers."""
    if type(start_date) is not date or type(end_date) is not date:
        raise ValueError("start_date and end_date must be dates")
    if start_date < MIN_HISTORICAL_DATE:
        raise ValueError("F02 history before 2006-01-01 is outside the researched bulk-data era")
    if end_date > datetime.now(timezone.utc).date():
        raise ValueError("end_date cannot be in the future")
    if start_date > end_date:
        raise ValueError("start_date must not be later than end_date")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(f"batch_size must be between 1 and {MAX_BATCH_SIZE}")

    candidates = []
    for cik, issuer in APPROVED_F02_ISSUERS.items():
        submissions = fetch_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
        candidates.extend(
            {**filing, "cik": cik, "issuer": issuer}
            for filing in company_filings(
                submissions, "F02", start_date.isoformat(), end_date.isoformat()
            )
        )
    candidates.sort(key=lambda row: (row["filing_date"], row["cik"], row["accession"]))

    captured = _captured_f02_accessions()
    excluded_before = _scope_excluded_f02_accessions()
    pending = [row for row in candidates if row["accession"] not in captured]
    selected = pending[:batch_size]
    results = []
    if execute:
        for row in selected:
            result = _capture_form345_filing(int(row["cik"]), row)
            results.append({**result, "issuer": row["issuer"]})

    captured = [row for row in results if row.get("status") != "scope_excluded"]
    excluded = [row for row in results if row.get("status") == "scope_excluded"]
    already_excluded = sum(row["accession"] in excluded_before for row in candidates)
    already_captured = len(candidates) - len(pending) - already_excluded
    if execute and results:
        _set_f02_batch_status(len(captured), len(excluded))
    captured_by_form = Counter(row["form"] for row in captured)
    captured_by_issuer = Counter(row["issuer"] for row in captured)
    output = {
        "source": "F02", "state": "research", "status": "sample_only",
        "mode": "capture" if execute else "dry_run",
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "approved_issuers": [
            {"cik": f"{int(cik):010d}", "name": issuer}
            for cik, issuer in APPROVED_F02_ISSUERS.items()
        ],
        "eligible_filings": len(candidates),
        "already_captured": already_captured,
        "selected_filings": len(selected),
        "captured_filings": len(captured),
        "already_scope_excluded": already_excluded,
        "scope_excluded_filings": already_excluded + len(excluded),
        "remaining_filings": len(pending) - len(results) if execute else len(pending),
        "captured_by_form": dict(sorted(captured_by_form.items())),
        "captured_by_issuer": dict(sorted(captured_by_issuer.items())),
        "captured_observations": sum(row["observations"] for row in captured),
        "first_captured": captured[0] if captured else None,
        "last_captured": captured[-1] if captured else None,
        "resume_safe": True,
        "coverage_scope": (
            "candidate filings for approved CIKs and requested filing-date window; XML issuer mismatches are durably excluded; remaining evidence is unreviewed and not source coverage"
        ),
    }
    if not execute:
        output["planned_accession_sample"] = [
            {"issuer": row["issuer"], "cik": f"{int(row['cik']):010d}",
             "form": row["form"], "accession": row["accession"],
             "filing_date": row["filing_date"]}
            for row in selected[:10]
        ]
    return output
