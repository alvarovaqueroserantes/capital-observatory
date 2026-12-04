"""One-filing SEC Form 4 evidence capture for manual pilot review."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, time, timedelta, timezone

from .sec import fetch_bytes, fetch_json, recent_filings
from .storage import begin_run, connect, finish_run, store_document

PARSER_VERSION = "sec-form4-xml-0.3.0"


def _raw_element(element: ET.Element) -> dict | str | None:
    """Return XML text and hierarchy without converting numbers or code values."""
    children = list(element)
    if not children:
        text = (element.text or "").strip()
        if element.attrib:
            result = {"_attributes": dict(element.attrib)}
            if text:
                result["value"] = text
            return result
        return text or None
    result: dict[str, object] = {}
    for child in children:
        value = _raw_element(child)
        if child.tag in result:
            previous = result[child.tag]
            result[child.tag] = previous + [value] if isinstance(previous, list) else [previous, value]
        else:
            result[child.tag] = value
    if element.attrib:
        result["_attributes"] = dict(element.attrib)
    return result


def parse_form4_submission(content: bytes) -> list[dict]:
    """Extract Form 3/4/5 ownership blocks, retaining source XML literals."""
    text = content.decode("utf-8", errors="replace")
    match = re.search(r"<ownershipDocument\b.*?</ownershipDocument\s*>", text, re.I | re.S)
    if not match:
        raise ValueError("SEC submission has no ownershipDocument XML block")
    try:
        root = ET.fromstring(match.group(0))
    except ET.ParseError as exc:
        raise ValueError("ownershipDocument XML is malformed") from exc
    if root.tag.split("}")[-1] != "ownershipDocument":
        raise ValueError("Unexpected SEC ownership XML root")

    document_fields = ("documentType", "periodOfReport", "dateOfOriginalSubmission")
    metadata: dict[str, object] = {
        field: (root.findtext(field) or "").strip() or None for field in document_fields
    }
    issuer = root.find("issuer")
    if issuer is not None:
        metadata["issuer"] = {
            field: (issuer.findtext(field) or "").strip() or None
            for field in ("issuerCik", "issuerName", "issuerTradingSymbol")
        }
    owners: list[dict] = []
    selected_xml = [ET.tostring(root.find(field), encoding="unicode")
                    for field in document_fields if root.find(field) is not None]
    if issuer is not None:
        selected_xml.append(ET.tostring(issuer, encoding="unicode"))
    for owner in root.findall("reportingOwner"):
        owner_id = owner.find("reportingOwnerId")
        relationship = owner.find("reportingOwnerRelationship")
        owner_record = {
            "reportingOwnerId": _raw_element(owner_id) if owner_id is not None else None,
            "reportingOwnerRelationship": _raw_element(relationship) if relationship is not None else None,
        }
        owners.append(owner_record)
        if owner_id is not None:
            selected_xml.append(ET.tostring(owner_id, encoding="unicode"))
        if relationship is not None:
            selected_xml.append(ET.tostring(relationship, encoding="unicode"))
    if owners:
        metadata["reportingOwners"] = owners
    observations = [{
        "source_location": "/ownershipDocument/selectedMetadata",
        "field_name": "filing_metadata",
        "literal_value": "\n".join(selected_xml),
        "parsed_value": metadata,
    }]
    for table_name, transaction_name in (
        ("nonDerivativeTable", "nonDerivativeTransaction"),
        ("derivativeTable", "derivativeTransaction"),
    ):
        table = root.find(table_name)
        if table is None:
            continue
        for index, transaction in enumerate(table.findall(transaction_name), start=1):
            observations.append({
                "source_location": f"/ownershipDocument/{table_name}/{transaction_name}[{index}]",
                "field_name": "transaction_record",
                "literal_value": ET.tostring(transaction, encoding="unicode"),
                "parsed_value": _raw_element(transaction),
            })
    for table_name, holding_name in (
        ("nonDerivativeTable", "nonDerivativeHolding"),
        ("derivativeTable", "derivativeHolding"),
    ):
        table = root.find(table_name)
        if table is None:
            continue
        for index, holding in enumerate(table.findall(holding_name), start=1):
            observations.append({
                "source_location": f"/ownershipDocument/{table_name}/{holding_name}[{index}]",
                "field_name": "holding_record",
                "literal_value": ET.tostring(holding, encoding="unicode"),
                "parsed_value": _raw_element(holding),
            })
    return observations


# The SEC ownershipDocument format is shared across Forms 3, 4, and 5. Preserve
# the original public name for callers while exposing the broader parser scope.
parse_form345_submission = parse_form4_submission


def collect_form4(cik: str, accession: str | None = None) -> dict:
    """Capture one exact Form 4 or 4/A; this is a sample, never source activation."""
    if not re.fullmatch(r"\d{1,10}", cik):
        raise ValueError("CIK must contain 1 to 10 digits")
    if accession is not None and not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")
    cik_num = int(cik)
    submissions_url = f"https://data.sec.gov/submissions/CIK{cik_num:010d}.json"
    submissions = fetch_json(submissions_url)
    filing = next((row for row in recent_filings(submissions, "F02")
                   if row["form"] in {"4", "4/A"} and
                   (accession is None or row["accession"] == accession)), None)
    if filing is None:
        return {"source": "F02", "state": "research", "status": "filing_not_found",
                "cik": f"{cik_num:010d}", "accession": accession}

    accession = filing["accession"]
    accession_digits = accession.replace("-", "")
    if not re.fullmatch(r"\d{18}", accession_digits):
        raise ValueError("Unexpected SEC accession format")
    original_url = (
        f"https://www.sec.gov/Archives/edgar/data/{cik_num}/"
        f"{accession_digits}/{accession}.txt"
    )
    run_id = begin_run("F02", PARSER_VERSION)
    observations_count = 0
    stored = 0
    try:
        original = fetch_bytes(original_url, "text/plain, application/xml")
        observations = parse_form4_submission(original)
        filed_at = datetime.combine(
            datetime.fromisoformat(filing["filing_date"]).date(), time.min, tzinfo=timezone.utc
        )
        period_of_report = next(
            (item["parsed_value"].get("periodOfReport")
             for item in observations if item["field_name"] == "filing_metadata"),
            None,
        )
        period_end_at = (
            datetime.combine(datetime.fromisoformat(period_of_report).date(), time.min,
                             tzinfo=timezone.utc)
            if period_of_report else None
        )
        accepted = datetime.fromisoformat(filing["accepted"].replace("Z", "+00:00"))
        # A one-minute delay is a conservative availability proxy, not a filing fact.
        available_at = accepted.astimezone(timezone.utc) + timedelta(minutes=1)
        version_id, is_new = store_document(
            source_id="F02", native_id=accession, url=original_url, content=original,
            content_type="text/plain; SEC complete submission", filed_at=filed_at,
            public_at=available_at, precision="acceptance_plus_one_minute_proxy",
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
        observations_count = len(observations)
        stored = int(is_new)
        finish_run(run_id, "F02", discovered=1, stored=stored,
                   watermark=filing["accepted"])
        with connect() as conn:
            conn.execute(
                """UPDATE source_status SET status='sample_only',
                   incident='Manually requested Form 4 filing samples; source remains research'
                   WHERE source_id='F02'"""
            )
        return {
            "source": "F02", "state": "research", "status": "sample_only",
            "cik": f"{cik_num:010d}", "form": filing["form"],
            "accession": accession, "filing_date": filing["filing_date"],
            "accepted_at": filing["accepted"], "available_at_proxy": available_at.isoformat(),
            "original_url": original_url, "sha256_stored_new": is_new,
            "observations": observations_count,
        }
    except Exception as exc:
        finish_run(run_id, "F02", discovered=1, stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise


def collect_latest_form4(cik: str) -> dict:
    """Backward-compatible entry point for the latest Form 4 sample."""
    return collect_form4(cik)
