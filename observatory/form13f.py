"""Single-filing SEC Form 13F evidence capture for a manual pilot."""

from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from .sec import company_filings, fetch_bytes, fetch_json, recent_filings
from .storage import begin_run, connect, finish_run, store_document

PARSER_VERSION = "sec-13f-info-table-xml-0.1.0"
MAX_XML_BYTES = 5_000_000
MIN_HISTORICAL_DATE = date(2013, 7, 1)
APPROVED_13F_MANAGERS = {
    "1067983": "Berkshire Hathaway",
    "1350694": "Bridgewater Associates",
}


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _raw_element(element: ET.Element) -> dict | str | None:
    """Keep filed values as strings; never infer units or turn holdings into trades."""
    children = list(element)
    if not children:
        value = (element.text or "").strip()
        return value or None
    result: dict[str, object] = {}
    for child in children:
        key = _local_name(child.tag)
        value = _raw_element(child)
        if key in result:
            prior = result[key]
            result[key] = prior + [value] if isinstance(prior, list) else [prior, value]
        else:
            result[key] = value
    if element.attrib:
        result["_attributes"] = dict(element.attrib)
    return result


def parse_information_table(content: bytes) -> list[dict]:
    """Extract rows while retaining each XML row and all filed strings."""
    if len(content) > MAX_XML_BYTES:
        raise ValueError("SEC information table exceeds configured size limit")
    if b"<!ENTITY" in content.upper():
        raise ValueError("SEC information table contains a forbidden entity declaration")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError("SEC information table XML is malformed") from exc
    if _local_name(root.tag) != "informationTable":
        raise ValueError("SEC XML document is not an informationTable")

    rows = [node for node in root if _local_name(node.tag) == "infoTable"]
    observations = []
    for index, row in enumerate(rows, start=1):
        observations.append({
            "source_location": f"/informationTable/infoTable[{index}]",
            "field_name": "holding_record",
            "literal_value": ET.tostring(row, encoding="unicode"),
            "parsed_value": _raw_element(row),
        })
    return observations


def _day_at_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.combine(date.fromisoformat(value), time.min, tzinfo=timezone.utc)


def _availability_proxy(filing_date: str) -> datetime:
    """Use SEC/R03's conservative end-of-filing-day New York proxy."""
    day = date.fromisoformat(filing_date)
    end_local = datetime.combine(
        day, time(23, 59, 59, 999000), tzinfo=ZoneInfo("America/New_York")
    )
    return end_local.astimezone(timezone.utc)


def _find_information_table(cik: int, accession: str) -> tuple[str, bytes]:
    digits = accession.replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{digits}/"
    index = fetch_json(base + "index.json")
    items = index.get("directory", {}).get("item", [])
    xml_names = sorted({
        item.get("name", "") for item in items
        if isinstance(item, dict)
        and re.fullmatch(r"[A-Za-z0-9_.-]+\.xml", item.get("name", ""), re.I)
    })
    matches: list[tuple[str, bytes]] = []
    for name in xml_names:
        content = fetch_bytes(base + name, "application/xml, text/xml")
        if len(content) > MAX_XML_BYTES:
            continue
        try:
            root = ET.fromstring(content)
        except ET.ParseError:
            continue
        if _local_name(root.tag) == "informationTable":
            matches.append((base + name, content))
    if len(matches) != 1:
        raise ValueError(f"Expected one SEC informationTable XML document; found {len(matches)}")
    return matches[0]


def _capture_form13f_filing(cik_num: int, filing: dict) -> dict:
    """Capture one known SEC 13F-HR as raw, unreviewed evidence."""
    accession = filing["accession"]
    digits = accession.replace("-", "")
    if not re.fullmatch(r"\d{18}", digits):
        raise ValueError("Unexpected SEC accession format")
    submission_url = (
        f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{digits}/{accession}.txt"
    )
    run_id = begin_run("F01", PARSER_VERSION)
    stored = 0
    try:
        submission = fetch_bytes(submission_url, "text/plain, application/xml")
        table_url, table_bytes = _find_information_table(cik_num, accession)
        observations = parse_information_table(table_bytes)
        filed_at = _day_at_utc(filing["filing_date"])
        period_end_at = _day_at_utc(filing["report_date"])
        available_at = _availability_proxy(filing["filing_date"])
        metadata = {
            "cik": f"{cik_num:010d}", "accession": accession, "form": filing["form"],
            "filing_date": filing["filing_date"], "period_of_report": filing["report_date"],
            "accepted_at": filing["accepted"],
            "availability_source": "SEC quarterly dataset; end-of-day New York proxy",
        }
        submission_version, submission_new = store_document(
            source_id="F01", native_id=accession, url=submission_url, content=submission,
            content_type="text/plain; SEC complete submission", filed_at=filed_at,
            public_at=available_at, precision="filing_date_end_of_day_new_york_proxy",
            parser_version=PARSER_VERSION, filed_time_precision="filing_date_only",
            period_end_at=period_end_at,
            period_end_precision="report_date_only" if period_end_at else "unknown",
        )
        table_version, table_new = store_document(
            source_id="F01", native_id=f"{accession}:informationTable", url=table_url,
            content=table_bytes, content_type="application/xml; SEC informationTable",
            filed_at=filed_at, public_at=available_at,
            precision="filing_date_end_of_day_new_york_proxy",
            parser_version=PARSER_VERSION, filed_time_precision="filing_date_only",
            period_end_at=period_end_at,
            period_end_precision="report_date_only" if period_end_at else "unknown",
        )
        metadata_observation = {
            "source_location": "/sec/submission",
            "field_name": "filing_metadata",
            "literal_value": json.dumps(metadata, sort_keys=True),
            "parsed_value": metadata,
        }
        with connect() as conn:
            for document_version_id, item in (
                (submission_version, metadata_observation),
                *((table_version, row) for row in observations),
            ):
                conn.execute(
                    """INSERT INTO observation(document_version_id,source_location,field_name,
                       literal_value,parsed_value,parser_version,error_flags)
                       VALUES (%s,%s,%s,%s,%s,%s,ARRAY['unreviewed_sample'])
                       ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                       DO NOTHING""",
                    (document_version_id, item["source_location"], item["field_name"],
                     item["literal_value"], json.dumps(item["parsed_value"]), PARSER_VERSION),
                )
        stored = int(submission_new) + int(table_new)
        finish_run(run_id, "F01", discovered=1, stored=stored,
                   watermark=filing["accepted"])
        with connect() as conn:
            conn.execute(
                """UPDATE source_status SET status='sample_only',
                   incident='13F evidence captured for research; coverage is incomplete'
                   WHERE source_id='F01'"""
            )
        return {
            "source": "F01", "state": "research", "status": "sample_only",
            **metadata, "available_at_proxy": available_at.isoformat(),
            "submission_url": submission_url, "information_table_url": table_url,
            "submission_sha256": hashlib.sha256(submission).hexdigest(),
            "information_table_sha256": hashlib.sha256(table_bytes).hexdigest(),
            "stored_new_documents": stored, "holdings": len(observations),
            "parser_version": PARSER_VERSION,
        }
    except Exception as exc:
        finish_run(run_id, "F01", discovered=1, stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise


def collect_form13f(cik: str, accession: str | None = None) -> dict:
    """Capture one SEC 13F-HR as raw, unreviewed evidence; never activates F01."""
    if not re.fullmatch(r"\d{1,10}", cik):
        raise ValueError("CIK must contain 1 to 10 digits")
    if accession is not None and not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")

    cik_num = int(cik)
    submissions_url = f"https://data.sec.gov/submissions/CIK{cik_num:010d}.json"
    submissions = fetch_json(submissions_url)
    filings = recent_filings(submissions, "F01")
    filing = next((row for row in filings
                   if row["form"] in {"13F-HR", "13F-HR/A"} and
                   (accession is None or row["accession"] == accession)), None)
    if filing is None and accession is not None:
        filing = next(
            (row for row in company_filings(submissions, "F01")
             if row["accession"] == accession),
            None,
        )
    if filing is None:
        return {"source": "F01", "state": "research", "status": "filing_not_found",
                "cik": f"{cik_num:010d}", "accession": accession}
    return _capture_form13f_filing(cik_num, filing)


def _captured_13f_accessions() -> set[str]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT filing.native_id
               FROM document filing
               WHERE filing.source_id='F01'
                 AND filing.native_id ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'
                 AND EXISTS (
                     SELECT 1 FROM document information_table
                     WHERE information_table.source_id='F01'
                       AND information_table.native_id=filing.native_id || ':informationTable'
                 )
                 AND EXISTS (
                     SELECT 1 FROM document_version dv
                     JOIN observation o USING(document_version_id)
                     WHERE dv.document_id=filing.document_id
                       AND o.field_name='filing_metadata'
                 )"""
        ).fetchall()
    return {row[0] for row in rows}


def backfill_approved_13f(
    start_date: date,
    end_date: date,
    batch_size: int = 25,
    execute: bool = False,
) -> dict:
    """Dry-run or resumably capture the approved managers' available XML-era history."""
    if type(start_date) is not date or type(end_date) is not date:
        raise ValueError("start_date and end_date must be dates")
    if start_date < MIN_HISTORICAL_DATE:
        raise ValueError("13F history before 2013-07-01 requires a separate legacy-format parser")
    if end_date > datetime.now(timezone.utc).date():
        raise ValueError("end_date cannot be in the future")
    if start_date > end_date:
        raise ValueError("start_date must not be later than end_date")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")

    candidates = []
    for cik, manager in APPROVED_13F_MANAGERS.items():
        submissions = fetch_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
        for filing in company_filings(
            submissions, "F01", start_date.isoformat(), end_date.isoformat()
        ):
            candidates.append({**filing, "cik": cik, "manager": manager})
    candidates.sort(key=lambda row: (row["filing_date"], row["cik"], row["accession"]))

    captured = _captured_13f_accessions()
    pending = [row for row in candidates if row["accession"] not in captured]
    selected = pending[:batch_size]
    results = []
    if execute:
        for row in selected:
            result = _capture_form13f_filing(int(row["cik"]), row)
            if result.get("status") != "sample_only":
                raise RuntimeError(
                    f"SEC filing {row['accession']} was not captured: {result.get('status')}"
                )
            results.append({
                "cik": row["cik"], "manager": row["manager"],
                "accession": row["accession"], "filing_date": row["filing_date"],
                "period_end": row["report_date"], "holdings": result["holdings"],
                "stored_new_documents": result["stored_new_documents"],
            })

    return {
        "source": "F01", "state": "research", "status": "sample_only",
        "mode": "capture" if execute else "dry_run",
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "approved_managers": [
            {"cik": f"{int(cik):010d}", "name": manager}
            for cik, manager in APPROVED_13F_MANAGERS.items()
        ],
        "eligible_filings": len(candidates),
        "already_captured": len(candidates) - len(pending),
        "selected_filings": len(selected), "captured_filings": len(results),
        "remaining_filings": len(pending) - len(results), "resume_safe": True,
        "coverage_scope": (
            "approved CIKs and date window only; unreviewed local evidence, not complete source coverage"
        ),
        "results": results,
        "planned_accessions": [] if execute else [
            {"cik": f"{int(row['cik']):010d}", "manager": row["manager"],
             "accession": row["accession"], "filing_date": row["filing_date"],
             "period_end": row["report_date"]}
            for row in selected
        ],
    }
