"""Import one R03-parsed 13F filing sample with original SEC reconciliation."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import zipfile
from collections import defaultdict, deque
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo

from .form13f import PARSER_VERSION as XML_PARSER_VERSION
from .form4 import PARSER_VERSION as XML_FORM4_PARSER_VERSION
from .storage import begin_run, connect, finish_run, store_document

R03_COMMIT = "aaa6e7a8d8a00d22d221e288d9f2f3e0a6150625"
R03_PARSER_VERSION = f"r03-sec-ownership-disclosures-{R03_COMMIT[:12]}"
DATASET_BASE_URL = "https://www.sec.gov/files/structureddata/data/form-13f-data-sets"
FORM345_DATASET_BASE_URL = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets"
MAX_ARCHIVE_BYTES = 500_000_000
MAX_TABLE_BYTES = 2_000_000_000
R03_FORM345_PARSER_VERSION = f"r03-sec-form345-{R03_COMMIT[:12]}-0.4.0"

_FORM345_TABLES = {
    "SUBMISSION.tsv": ("r03_submission", "ACCESSION_NUMBER", {
        "ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "DOCUMENT_TYPE", "ISSUERCIK",
    }),
    "REPORTINGOWNER.tsv": ("r03_reporting_owner", "RPTOWNERCIK", {
        "ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME",
    }),
    "NONDERIV_TRANS.tsv": ("r03_nonderivative_transaction", "NONDERIV_TRANS_SK", {
        "ACCESSION_NUMBER", "NONDERIV_TRANS_SK", "SECURITY_TITLE", "TRANS_DATE",
        "TRANS_FORM_TYPE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE",
        "TRANS_ACQUIRED_DISP_CD",
    }),
    "DERIV_TRANS.tsv": ("r03_derivative_transaction", "DERIV_TRANS_SK", {
        "ACCESSION_NUMBER", "DERIV_TRANS_SK", "SECURITY_TITLE", "TRANS_DATE",
        "TRANS_FORM_TYPE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE",
        "TRANS_ACQUIRED_DISP_CD",
    }),
    "NONDERIV_HOLDING.tsv": ("r03_nonderivative_holding", "NONDERIV_HOLDING_SK", {
        "ACCESSION_NUMBER", "NONDERIV_HOLDING_SK", "SECURITY_TITLE", "SHRS_OWND_FOLWNG_TRANS",
    }),
    "DERIV_HOLDING.tsv": ("r03_derivative_holding", "DERIV_HOLDING_SK", {
        "ACCESSION_NUMBER", "DERIV_HOLDING_SK", "SECURITY_TITLE", "SHRS_OWND_FOLWNG_TRANS",
    }),
    "FOOTNOTES.tsv": ("r03_footnote", "FOOTNOTE_ID", {
        "ACCESSION_NUMBER", "FOOTNOTE_ID", "FOOTNOTE_TXT",
    }),
    "OWNER_SIGNATURE.tsv": ("r03_owner_signature", "", {
        "ACCESSION_NUMBER", "OWNERSIGNATURENAME", "OWNERSIGNATUREDATE",
    }),
}


def _find_member(archive: zipfile.ZipFile, filename: str) -> str:
    names = [name for name in archive.namelist() if not name.endswith("/")]
    if filename in names:
        return filename
    nested = [name for name in names if name.endswith("/" + filename)]
    if len(nested) == 1:
        return nested[0]
    raise ValueError(f"R03 archive must contain exactly one {filename}")


def _date(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"Invalid R03 date value: {value!r}")


def _number(value: str | None) -> int | float | None:
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"Invalid R03 numeric value: {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Invalid R03 numeric value: {value!r}")
    return int(number) if number.is_integer() else number


def _decimal(value: object) -> str:
    raw = "" if value is None else str(value).strip().replace(",", "")
    if not raw:
        return ""
    try:
        return format(Decimal(raw).normalize(), "f")
    except InvalidOperation:
        return raw


def _filed(row: dict) -> dict:
    accession = (row.get("ACCESSION_NUMBER") or "").strip()
    filing_date = _date(row.get("FILING_DATE"))
    form = (row.get("SUBMISSIONTYPE") or "").strip()
    if not accession or not filing_date or form not in {"13F-HR", "13F-HR/A"}:
        raise ValueError("R03 filing row has a missing accession/date or unsupported form")
    report_date = _date(row.get("PERIODOFREPORT"))
    cik = (row.get("CIK") or "").strip()
    if not re.fullmatch(r"\d{1,10}", cik):
        raise ValueError("R03 filing row has an invalid CIK")
    return {
        "accession": accession,
        "filing_date": filing_date,
        "form": form,
        "cik": f"{int(cik):010d}",
        "period_of_report": report_date,
    }


def _filing_metadata(archive: zipfile.ZipFile, member: str, accession: str) -> dict:
    with archive.open(member) as binary:
        reader = csv.DictReader(io.TextIOWrapper(binary, encoding="utf-8-sig", newline=""), delimiter="\t")
        matches = [row for row in reader if row.get("ACCESSION_NUMBER", "").strip() == accession]
    if len(matches) != 1:
        raise ValueError(f"R03 SUBMISSION.tsv must contain one {accession}; found {len(matches)}")
    return _filed(matches[0])


def _cover_metadata(archive: zipfile.ZipFile, member: str, accession: str) -> dict:
    with archive.open(member) as binary:
        reader = csv.DictReader(io.TextIOWrapper(binary, encoding="utf-8-sig", newline=""), delimiter="\t")
        for row in reader:
            if row.get("ACCESSION_NUMBER", "").strip() == accession:
                raw = (row.get("ISAMENDMENT") or "").strip().upper()
                return {
                    "isAmendment": True if raw == "Y" else False if raw == "N" else None,
                    "amendmentNo": (row.get("AMENDMENTNO") or "").strip() or None,
                    "amendmentType": (row.get("AMENDMENTTYPE") or "").strip() or None,
                    "managerName": (row.get("FILINGMANAGER_NAME") or "").strip() or None,
                }
    return {"isAmendment": None, "amendmentNo": None, "amendmentType": None,
            "managerName": None}


def _r03_holding(row: dict, accession: str, available_at: datetime,
                 archive_native_id: str, archive_sha256: str, xml_location: str | None,
                 field_match: bool | None) -> dict:
    fields = {
        "accession": accession,
        "infoTableSk": (row.get("INFOTABLE_SK") or "").strip(),
        "availableAt": available_at.isoformat(),
        "availabilitySource": "sec_13f_quarterly_dataset; end_of_day_new_york_proxy",
        "issuerName": (row.get("NAMEOFISSUER") or "").strip() or None,
        "titleOfClass": (row.get("TITLEOFCLASS") or "").strip() or None,
        "cusip": re.sub(r"\s+", "", row.get("CUSIP") or "").upper(),
        "figi": (row.get("FIGI") or "").strip() or None,
        "value": _number(row.get("VALUE")),
        "sharesAmount": _number(row.get("SSHPRNAMT")),
        "sharesType": (row.get("SSHPRNAMTTYPE") or "").strip() or None,
        "putCall": (row.get("PUTCALL") or "").strip() or None,
        "discretion": (row.get("INVESTMENTDISCRETION") or "").strip() or None,
        "otherManager": (row.get("OTHERMANAGER") or "").strip() or None,
        "votingSole": _number(row.get("VOTING_AUTH_SOLE")),
        "votingShared": _number(row.get("VOTING_AUTH_SHARED")),
        "votingNone": _number(row.get("VOTING_AUTH_NONE")),
        "resolvedTicker": None,
        "valueUnitSource": None,
        "rawArchiveKey": archive_native_id,
        "rawArchiveSha256": archive_sha256,
        "xmlSourceLocation": xml_location,
        "xmlFieldComparison": "exact_match" if field_match else "mismatch" if field_match is False else "unmatched",
    }
    if not fields["infoTableSk"] or not fields["cusip"]:
        raise ValueError("R03 position is missing its row key or CUSIP")
    literal = "\t".join(row.get(key, "") or "" for key in (
        "ACCESSION_NUMBER", "INFOTABLE_SK", "NAMEOFISSUER", "TITLEOFCLASS", "CUSIP",
        "FIGI", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL",
        "INVESTMENTDISCRETION", "OTHERMANAGER", "VOTING_AUTH_SOLE",
        "VOTING_AUTH_SHARED", "VOTING_AUTH_NONE",
    ))
    return {
        "source_location": f"/R03/{archive_native_id}/INFOTABLE.tsv/{fields['infoTableSk']}",
        "field_name": "holding_record",
        "literal_value": literal,
        "parsed_value": fields,
        "error_flags": ["unreviewed_sample"] + (["parser_mismatch"] if field_match is False else []),
    }


def _xml_key(value: dict) -> tuple[str, ...]:
    shares = value.get("shrsOrPrnAmt") or {}
    voting = value.get("votingAuthority") or {}
    return (
        (value.get("nameOfIssuer") or "").strip().upper(),
        (value.get("titleOfClass") or "").strip().upper(),
        re.sub(r"\s+", "", (value.get("cusip") or "")).upper(),
        _decimal(value.get("value")),
        _decimal(shares.get("sshPrnamt")),
        (shares.get("sshPrnamtType") or "").strip().upper(),
        (value.get("putCall") or "").strip().upper(),
        (value.get("investmentDiscretion") or "").strip().upper(),
        (value.get("otherManager") or "").strip().upper(),
        _decimal(voting.get("Sole")), _decimal(voting.get("Shared")),
        _decimal(voting.get("None")),
    )


def _r03_key(row: dict) -> tuple[str, ...]:
    return (
        (row.get("NAMEOFISSUER") or "").strip().upper(),
        (row.get("TITLEOFCLASS") or "").strip().upper(),
        re.sub(r"\s+", "", row.get("CUSIP") or "").upper(),
        _decimal(row.get("VALUE")), _decimal(row.get("SSHPRNAMT")),
        (row.get("SSHPRNAMTTYPE") or "").strip().upper(),
        (row.get("PUTCALL") or "").strip().upper(),
        (row.get("INVESTMENTDISCRETION") or "").strip().upper(),
        (row.get("OTHERMANAGER") or "").strip().upper(),
        _decimal(row.get("VOTING_AUTH_SOLE")), _decimal(row.get("VOTING_AUTH_SHARED")),
        _decimal(row.get("VOTING_AUTH_NONE")),
    )


def import_r03_13f_sample(archive_path: str, accession: str, window_label: str) -> dict:
    """Persist one R03 dataset filing and compare its rows with stored SEC XML."""
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")
    if not re.fullmatch(r"[0-9a-z-]+_form13f", window_label, re.I):
        raise ValueError("Invalid R03 SEC 13F window label")
    path = Path(archive_path)
    if not path.is_file() or path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("R03 archive is missing or exceeds the 500 MB safety limit")
    archive_bytes = path.read_bytes()
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    archive_native_id = f"R03:13F:{window_label}:{archive_sha}"
    archive_url = f"{DATASET_BASE_URL}/{window_label}.zip"
    run_id = begin_run("F01", R03_PARSER_VERSION)
    stored = 0
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            submission_member = _find_member(archive, "SUBMISSION.tsv")
            cover_member = _find_member(archive, "COVERPAGE.tsv")
            holding_member = _find_member(archive, "INFOTABLE.tsv")
            expanded_size = sum(info.file_size for info in archive.infolist())
            if expanded_size > MAX_TABLE_BYTES:
                raise ValueError("R03 archive exceeds the 2 GB expanded-size safety limit")
            filing = _filing_metadata(archive, submission_member, accession)
            cover = _cover_metadata(archive, cover_member, accession)
            with archive.open(holding_member) as binary:
                row_iter = csv.DictReader(
                    io.TextIOWrapper(binary, encoding="utf-8-sig", newline=""),
                    delimiter="\t",
                )
                required = {"ACCESSION_NUMBER", "INFOTABLE_SK", "NAMEOFISSUER", "TITLEOFCLASS",
                            "CUSIP", "FIGI", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL",
                            "INVESTMENTDISCRETION", "OTHERMANAGER", "VOTING_AUTH_SOLE",
                            "VOTING_AUTH_SHARED", "VOTING_AUTH_NONE"}
                missing = required - set(row_iter.fieldnames or [])
                if missing:
                    raise ValueError(f"R03 INFOTABLE.tsv is missing columns: {sorted(missing)}")
                raw_rows = [row for row in row_iter
                            if row.get("ACCESSION_NUMBER", "").strip() == accession]
        if not raw_rows:
            raise ValueError(f"R03 INFOTABLE.tsv has no rows for {accession}")
        row_keys = [row.get("INFOTABLE_SK", "").strip() for row in raw_rows]
        if len(set(row_keys)) != len(row_keys):
            raise ValueError("R03 filing has duplicate INFOTABLE_SK keys")

        filing_day = date.fromisoformat(filing["filing_date"])
        available_at = datetime.combine(
            filing_day, time(23, 59, 59, 999000), tzinfo=ZoneInfo("America/New_York")
        ).astimezone(timezone.utc)
        period_end_at = (
            datetime.combine(date.fromisoformat(filing["period_of_report"]), time.min,
                             tzinfo=timezone.utc)
            if filing["period_of_report"] else None
        )
        archive_version, archive_new = store_document(
            source_id="F01", native_id=archive_native_id, url=archive_url,
            content=archive_bytes, content_type="application/zip; SEC 13F dataset",
            filed_at=None, public_at=None, precision="unknown",
            parser_version=R03_PARSER_VERSION, filed_time_precision="unknown",
            period_end_at=None, period_end_precision="mixed_filing_periods",
        )
        stored = int(archive_new)
        with connect() as conn:
            table = conn.execute(
                """SELECT dv.document_version_id,dv.filed_at,dv.filed_time_precision,
                          dv.public_at,dv.period_end_at
                   FROM document d JOIN document_version dv USING(document_id)
                   WHERE d.source_id='F01' AND d.native_id=%s
                   ORDER BY dv.retrieved_at DESC LIMIT 1""",
                (accession + ":informationTable",),
            ).fetchone()
            if not table:
                raise ValueError("Capture the SEC Form 13F original before importing R03 rows")
            xml_metadata = conn.execute(
                """SELECT o.parsed_value FROM document d
                   JOIN document_version dv USING(document_id)
                   JOIN observation o USING(document_version_id)
                   WHERE d.source_id='F01' AND d.native_id=%s
                     AND o.parser_version=%s AND o.field_name='filing_metadata'
                   ORDER BY dv.retrieved_at DESC LIMIT 1""",
                (accession, XML_PARSER_VERSION),
            ).fetchone()
            if not xml_metadata:
                raise ValueError("SEC original filing metadata has not been captured")
            table_version, xml_filed_at, xml_filed_precision, xml_available_at, xml_period_end = table
            xml_metadata = xml_metadata[0]
            if (xml_filed_at is None or xml_filed_at.date().isoformat() != filing["filing_date"]
                    or xml_filed_precision != "filing_date_only"
                    or (filing["period_of_report"] and
                        (xml_period_end is None or xml_period_end.date().isoformat() != filing["period_of_report"]))
                    or xml_metadata.get("cik") != filing["cik"]):
                raise ValueError("R03 accession, CIK, filing date, or report period conflicts with the SEC original")
            if xml_available_at != available_at:
                raise ValueError("R03 availability proxy conflicts with the SEC-original evidence version")
            xml_rows = conn.execute(
                """SELECT observation_id,source_location,parsed_value FROM observation
                   WHERE document_version_id=%s AND parser_version=%s AND field_name='holding_record'
                   ORDER BY source_location""",
                (table_version, XML_PARSER_VERSION),
            ).fetchall()
            archive_observation = {
                "source_location": f"/R03/archive/{accession}",
                "field_name": "dataset_archive_metadata",
                "literal_value": json.dumps({"window": window_label, "sha256": archive_sha,
                                             "accession": accession}, sort_keys=True),
                "parsed_value": {"window": window_label, "sha256": archive_sha,
                                 "accession": accession, "row_count": len(raw_rows),
                                 "parser_version": R03_PARSER_VERSION, **cover, **filing},
            }
            metadata_result = conn.execute(
                """INSERT INTO observation(document_version_id,source_location,field_name,
                   literal_value,parsed_value,parser_version,error_flags)
                   VALUES (%s,%s,%s,%s,%s,%s,ARRAY['unreviewed_sample'])
                   ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                   DO NOTHING""",
                (archive_version, archive_observation["source_location"],
                 archive_observation["field_name"], archive_observation["literal_value"],
                 json.dumps(archive_observation["parsed_value"]), R03_PARSER_VERSION),
            )
            stored += max(metadata_result.rowcount, 0)

        xml_by_key: dict[tuple[str, ...], deque] = defaultdict(deque)
        for observation_id, source_location, parsed_value in xml_rows:
            xml_by_key[_xml_key(parsed_value)].append((observation_id, source_location))
        parsed_rows = []
        matched = 0
        mismatched = 0
        for raw in raw_rows:
            key = _r03_key(raw)
            paired = xml_by_key[key].popleft() if xml_by_key[key] else None
            if paired:
                matched += 1
            else:
                mismatched += 1
            parsed_rows.append(_r03_holding(
                raw, accession, available_at, archive_native_id, archive_sha,
                paired[1] if paired else None, paired is not None,
            ))
        unmatched_xml = sum(len(queue) for queue in xml_by_key.values())
        mismatched += unmatched_xml

        with connect() as conn:
            for item in parsed_rows:
                result = conn.execute(
                    """INSERT INTO observation(document_version_id,source_location,field_name,
                       literal_value,parsed_value,parser_version,error_flags)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                       DO NOTHING""",
                    (table_version, item["source_location"], item["field_name"],
                     item["literal_value"], json.dumps(item["parsed_value"]),
                     R03_PARSER_VERSION, item["error_flags"]),
                )
                stored += max(result.rowcount, 0)
        finish_run(run_id, "F01", discovered=1 + len(raw_rows), stored=stored,
                   watermark=filing["filing_date"])
        with connect() as conn:
            conn.execute(
                """UPDATE source_status SET status='sample_only',
                   incident='R03 rows for original SEC Form 13F samples were reconciled; source remains research'
                   WHERE source_id='F01'"""
            )
        return {
            "source": "F01", "state": "research", "status": "sample_only",
            "accession": accession, "form": filing["form"], "filing_date": filing["filing_date"],
            "period_of_report": filing["period_of_report"],
            "available_at_proxy": available_at.isoformat(), "cover_page": cover,
            "r03_commit": R03_COMMIT, "r03_parser_version": R03_PARSER_VERSION,
            "archive_url": archive_url, "archive_sha256": archive_sha,
            "archive_bytes": len(archive_bytes), "r03_rows": len(parsed_rows),
            "xml_rows": len(xml_rows), "matched_rows": matched,
            "mismatched_or_unmatched_rows": mismatched,
            "unmatched_xml_rows": unmatched_xml,
            "stored_new_archive": bool(archive_new),
            "stored_new_observations": stored - int(archive_new),
        }
    except Exception as exc:
        finish_run(run_id, "F01", discovered=1, stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise


def _form345_metadata(archive: zipfile.ZipFile, member: str, accession: str) -> dict:
    with archive.open(member) as binary:
        reader = csv.DictReader(io.TextIOWrapper(binary, encoding="utf-8-sig", newline=""),
                                delimiter="\t")
        if not reader.fieldnames or not _FORM345_TABLES["SUBMISSION.tsv"][2].issubset(reader.fieldnames):
            raise ValueError(f"R03 {member} is missing required columns")
        matches = [row for row in reader
                   if (row.get("ACCESSION_NUMBER") or "").strip() == accession]
    if len(matches) != 1:
        raise ValueError(f"R03 {member} must contain one {accession}; found {len(matches)}")
    row = matches[0]
    cik = (row.get("ISSUERCIK") or "").strip()
    form = (row.get("DOCUMENT_TYPE") or "").strip()
    if not re.fullmatch(r"\d{1,10}", cik):
        raise ValueError("R03 submission row has an invalid issuer CIK")
    if form not in {"3", "3/A", "4", "4/A", "5", "5/A"}:
        raise ValueError(f"Unsupported R03 Form 3/4/5 type: {form!r}")
    filing_date = _date(row.get("FILING_DATE"))
    if filing_date is None:
        raise ValueError("R03 submission row is missing its filing date")
    return {
        "accession": accession,
        "filing_date": filing_date,
        "period_of_report": _date(row.get("PERIOD_OF_REPORT")),
        "date_of_original_submission": _date(row.get("DATE_OF_ORIG_SUB")),
        "form": form,
        "cik": f"{int(cik):010d}",
        "issuer_name": (row.get("ISSUERNAME") or "").strip() or None,
        "issuer_trading_symbol": (row.get("ISSUERTRADINGSYMBOL") or "").strip() or None,
    }


def _form345_archive_rows(archive: zipfile.ZipFile, accession: str) -> dict:
    result = {}
    for member, (field_name, key_column, required) in _FORM345_TABLES.items():
        archive_member = _find_member(archive, member)
        selected = []
        with archive.open(archive_member) as binary:
            reader = csv.DictReader(io.TextIOWrapper(binary, encoding="utf-8-sig", newline=""),
                                    delimiter="\t")
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"R03 {member} is missing columns: {sorted(missing)}")
            for line_number, row in enumerate(reader, start=2):
                if (row.get("ACCESSION_NUMBER") or "").strip() == accession:
                    selected.append((line_number, row))
        result[member] = {
            "field_name": field_name,
            "key_column": key_column,
            "headers": list(reader.fieldnames or []),
            "rows": selected,
        }
    return result


def _xml_path(row: dict, path: str):
    value = row
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    if isinstance(value, dict):
        value = value.get("value")
    return value


def _form345_comparison(xml_row: dict, r03_row: dict, table_name: str) -> dict:
    fields = [
        ("security_title", "securityTitle.value", "SECURITY_TITLE", "text"),
        ("transaction_date", "transactionDate.value", "TRANS_DATE", "date"),
        ("deemed_execution_date", "deemedExecutionDate.value", "DEEMED_EXECUTION_DATE", "date"),
        ("transaction_form_type", "transactionCoding.transactionFormType", "TRANS_FORM_TYPE", "text"),
        ("transaction_code", "transactionCoding.transactionCode", "TRANS_CODE", "text"),
        ("equity_swap_involved", "transactionCoding.equitySwapInvolved", "EQUITY_SWAP_INVOLVED", "text"),
        ("transaction_shares", "transactionAmounts.transactionShares.value", "TRANS_SHARES", "number"),
        ("transaction_price_per_share", "transactionAmounts.transactionPricePerShare.value",
         "TRANS_PRICEPERSHARE", "rounded_number"),
        ("acquired_disposed", "transactionAmounts.transactionAcquiredDisposedCode.value",
         "TRANS_ACQUIRED_DISP_CD", "text"),
        ("shares_owned_following", "postTransactionAmounts.sharesOwnedFollowingTransaction.value",
         "SHRS_OWND_FOLWNG_TRANS", "number"),
        ("direct_indirect_ownership", "ownershipNature.directOrIndirectOwnership.value",
         "DIRECT_INDIRECT_OWNERSHIP", "text"),
    ]
    if table_name == "DERIV_TRANS.tsv":
        fields.extend([
            ("conversion_or_exercise_price", "conversionOrExercisePrice.value",
             "CONV_EXERCISE_PRICE", "rounded_number"),
            ("exercise_date", "exerciseDate.value", "EXCERCISE_DATE", "date"),
            ("expiration_date", "expirationDate.value", "EXPIRATION_DATE", "date"),
            ("underlying_security_title", "underlyingSecurity.underlyingSecurityTitle.value",
             "UNDLYNG_SEC_TITLE", "text"),
            ("underlying_security_shares", "underlyingSecurity.underlyingSecurityShares.value",
             "UNDLYNG_SEC_SHARES", "number"),
        ])
    comparisons = {}
    for name, xml_path, r03_column, kind in fields:
        xml_value = _xml_path(xml_row, xml_path)
        r03_value = r03_row.get(r03_column)
        if kind == "text":
            left = " ".join(str(xml_value or "").split()).casefold()
            right = " ".join(str(r03_value or "").split()).casefold()
        elif kind == "date":
            left = _date(xml_value)
            right = _date(r03_value)
        else:
            left = _decimal(xml_value)
            right = _decimal(r03_value)
        if left == right:
            status = "match" if left else "both_missing"
        elif kind == "rounded_number" and left and right:
            left_decimal, right_decimal = Decimal(left), Decimal(right)
            places = max(-Decimal(str(r03_value).strip().replace(",", "")).as_tuple().exponent, 0)
            quantizer = Decimal(1).scaleb(-places)
            status = ("rounded_match" if
                      left_decimal.quantize(quantizer, rounding=ROUND_HALF_UP)
                      == right_decimal else "mismatch")
        else:
            status = "mismatch"
        comparisons[name] = {"status": status, "xml": xml_value, "r03": r03_value}
    return comparisons


def _form345_holding_comparison(xml_row: dict, r03_row: dict, table_name: str) -> dict:
    fields = [
        ("security_title", "securityTitle.value", "SECURITY_TITLE", "text"),
        ("shares_owned_following", "postTransactionAmounts.sharesOwnedFollowingTransaction.value",
         "SHRS_OWND_FOLWNG_TRANS", "number"),
        ("direct_indirect_ownership", "ownershipNature.directOrIndirectOwnership.value",
         "DIRECT_INDIRECT_OWNERSHIP", "text"),
        ("nature_of_ownership", "ownershipNature.natureOfOwnership.value",
         "NATURE_OF_OWNERSHIP", "text"),
        ("security_title_footnote", "securityTitle.footnoteId._attributes.id",
         "SECURITY_TITLE_FN", "text"),
        ("shares_footnote", "postTransactionAmounts.sharesOwnedFollowingTransaction.footnoteId._attributes.id",
         "SHRS_OWND_FOLWNG_TRANS_FN", "text"),
        ("ownership_footnote", "ownershipNature.natureOfOwnership.footnoteId._attributes.id",
         "NATURE_OF_OWNERSHIP_FN", "text"),
    ]
    if table_name == "DERIV_HOLDING.tsv":
        fields.extend([
            ("conversion_or_exercise_price", "conversionOrExercisePrice.value",
             "CONV_EXERCISE_PRICE", "rounded_number"),
            ("exercise_date", "exerciseDate.value", "EXCERCISE_DATE", "date"),
            ("expiration_date", "expirationDate.value", "EXPIRATION_DATE", "date"),
            ("underlying_security_title", "underlyingSecurity.underlyingSecurityTitle.value",
             "UNDLYNG_SEC_TITLE", "text"),
            ("underlying_security_shares", "underlyingSecurity.underlyingSecurityShares.value",
             "UNDLYNG_SEC_SHARES", "number"),
        ])
    comparisons = {}
    for name, xml_path, r03_column, kind in fields:
        xml_value = _xml_path(xml_row, xml_path)
        r03_value = r03_row.get(r03_column)
        if kind == "text":
            left = " ".join(str(xml_value or "").split()).casefold()
            right = " ".join(str(r03_value or "").split()).casefold()
        elif kind == "date":
            left = _date(xml_value)
            right = _date(r03_value)
        else:
            left = _decimal(xml_value)
            right = _decimal(r03_value)
        if left == right:
            status = "match" if left else "both_missing"
        elif kind == "rounded_number" and left and right:
            left_decimal, right_decimal = Decimal(left), Decimal(right)
            places = max(-Decimal(str(r03_value).strip().replace(",", "")).as_tuple().exponent, 0)
            quantizer = Decimal(1).scaleb(-places)
            status = ("rounded_match" if
                      left_decimal.quantize(quantizer, rounding=ROUND_HALF_UP) == right_decimal
                      else "mismatch")
        else:
            status = "mismatch"
        comparisons[name] = {"status": status, "xml": xml_value, "r03": r03_value}
    return comparisons


def _form345_identity(row: dict, table_name: str, *, xml: bool) -> tuple[str, ...]:
    if xml:
        values = (
            _xml_path(row, "securityTitle.value"),
            _xml_path(row, "transactionDate.value"),
            _xml_path(row, "transactionCoding.transactionCode"),
            _xml_path(row, "transactionAmounts.transactionAcquiredDisposedCode.value"),
        )
    else:
        values = (row.get("SECURITY_TITLE"), row.get("TRANS_DATE"), row.get("TRANS_CODE"),
                  row.get("TRANS_ACQUIRED_DISP_CD"))
    return tuple(((_date(value) or "") if index == 1 else
                  " ".join(str(value or "").split()).casefold())
                 for index, value in enumerate(values))


def _form345_holding_identity(row: dict, table_name: str, *, xml: bool) -> tuple[str, ...]:
    """Pair holdings on stable core fields; leave nature and footnotes for comparison."""
    if xml:
        paths = ["securityTitle.value",
                 "postTransactionAmounts.sharesOwnedFollowingTransaction.value",
                 "ownershipNature.directOrIndirectOwnership.value"]
        values = [_xml_path(row, path) for path in paths]
    else:
        values = [row.get(key) for key in (
            "SECURITY_TITLE", "SHRS_OWND_FOLWNG_TRANS", "DIRECT_INDIRECT_OWNERSHIP",
        )]
    return tuple(_decimal(value) if index == 1 else
                 " ".join(str(value or "").split()).casefold()
                 for index, value in enumerate(values))


def import_r03_form345_sample(archive_path: str, accession: str, window_label: str) -> dict:
    """Attach one R03 Form 4/4-A filing's rows to its captured SEC original."""
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        raise ValueError("Invalid SEC accession format")
    if not re.fullmatch(r"20\d{2}q[1-4]_form345", window_label, re.I):
        raise ValueError("Invalid R03 SEC Form 3/4/5 window label")
    path = Path(archive_path)
    if not path.is_file() or path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("R03 archive is missing or exceeds the 500 MB safety limit")
    archive_bytes = path.read_bytes()
    archive_sha = hashlib.sha256(archive_bytes).hexdigest()
    archive_native_id = f"R03:Form345:{window_label}:{archive_sha}"
    archive_url = f"{FORM345_DATASET_BASE_URL}/{window_label}.zip"
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        if sum(info.file_size for info in archive.infolist()) > MAX_TABLE_BYTES:
            raise ValueError("R03 archive exceeds the 2 GB expanded-size safety limit")
        submission_member = _find_member(archive, "SUBMISSION.tsv")
        filing = _form345_metadata(archive, submission_member, accession)
        tables = _form345_archive_rows(archive, accession)
    if filing["form"] not in {"4", "4/A"}:
        raise ValueError("R03 Form345 import currently requires a captured SEC Form 4 or 4/A original")
    if not tables["NONDERIV_TRANS.tsv"]["rows"] and not tables["DERIV_TRANS.tsv"]["rows"]:
        raise ValueError(f"R03 Form 4 accession {accession} has no transaction rows")

    run_id = begin_run("F02", R03_FORM345_PARSER_VERSION)
    stored = 0
    try:
        with connect() as conn:
            original = conn.execute(
                """SELECT dv.document_version_id,dv.sha256,dv.filed_at,dv.filed_time_precision,
                          dv.public_at,dv.public_time_precision,dv.period_end_at,d.canonical_url
                   FROM document d JOIN document_version dv USING(document_id)
                   WHERE d.source_id='F02' AND d.native_id=%s
                   ORDER BY dv.retrieved_at DESC LIMIT 1""",
                (accession,),
            ).fetchone()
            if not original:
                raise ValueError("Capture the official SEC Form 4 original before importing R03 rows")
            (original_version, original_sha, xml_filed_at, filed_precision, available_at,
             availability_precision, xml_period_end, original_url) = original
            metadata_row = conn.execute(
                """SELECT parsed_value FROM observation
                   WHERE document_version_id=%s AND parser_version=%s
                     AND field_name='filing_metadata' LIMIT 1""",
                (original_version, XML_FORM4_PARSER_VERSION),
            ).fetchone()
            if not metadata_row:
                raise ValueError("SEC original filing metadata has not been captured")
            xml_metadata = metadata_row[0]
            xml_form = (xml_metadata.get("documentType") or "").strip()
            xml_issuer_cik = (xml_metadata.get("issuer") or {}).get("issuerCik")
            xml_period = xml_metadata.get("periodOfReport")
            if (not xml_filed_at or xml_filed_at.date().isoformat() != filing["filing_date"]
                    or filed_precision != "filing_date_only"
                    or xml_form != filing["form"]
                    or xml_issuer_cik != filing["cik"]
                    or xml_period != filing["period_of_report"]
                    or (filing["period_of_report"] and
                        (not xml_period_end or xml_period_end.date().isoformat() != filing["period_of_report"]))
                    or not available_at
                    or availability_precision != "acceptance_plus_one_minute_proxy"):
                raise ValueError("R03 accession, issuer, form, filing date, report date, or availability conflicts with the captured SEC original")
            if (filing["date_of_original_submission"] and xml_metadata.get("dateOfOriginalSubmission")
                    and filing["date_of_original_submission"] != xml_metadata["dateOfOriginalSubmission"]):
                raise ValueError("R03 original-submission date conflicts with the SEC filing metadata")
            xml_rows = conn.execute(
                """SELECT source_location,parsed_value FROM observation
                   WHERE document_version_id=%s AND parser_version=%s
                     AND field_name='transaction_record'
                   ORDER BY source_location""",
                (original_version, XML_FORM4_PARSER_VERSION),
            ).fetchall()
            xml_holding_rows = conn.execute(
                """SELECT source_location,parsed_value FROM observation
                   WHERE document_version_id=%s AND parser_version=%s
                     AND field_name='holding_record'
                   ORDER BY source_location""",
                (original_version, XML_FORM4_PARSER_VERSION),
            ).fetchall()

        xml_queues: dict[tuple[str, tuple[str, ...]], deque] = defaultdict(deque)
        for source_location, parsed_value in xml_rows:
            if "/derivativeTable/" in source_location:
                table = "DERIV_TRANS.tsv"
            elif "/nonDerivativeTable/" in source_location:
                table = "NONDERIV_TRANS.tsv"
            else:
                continue
            xml_queues[(table, _form345_identity(parsed_value, table, xml=True))].append(
                (source_location, parsed_value)
            )
        xml_holding_queues: dict[tuple[str, tuple[str, ...]], list] = defaultdict(list)
        for source_location, parsed_value in xml_holding_rows:
            if "/derivativeTable/" in source_location:
                table = "DERIV_HOLDING.tsv"
            elif "/nonDerivativeTable/" in source_location:
                table = "NONDERIV_HOLDING.tsv"
            else:
                continue
            xml_holding_queues[(table, _form345_holding_identity(
                parsed_value, table, xml=True
            ))].append((source_location, parsed_value))

        selected_row_count = sum(len(item["rows"]) for item in tables.values())
        archive_version, archive_new = store_document(
            source_id="F02", native_id=archive_native_id, url=archive_url,
            content=archive_bytes, content_type="application/zip; SEC Forms 3/4/5 dataset",
            filed_at=None, public_at=None, precision="unknown",
            parser_version=R03_FORM345_PARSER_VERSION, filed_time_precision="unknown",
            period_end_at=None, period_end_precision="mixed_filing_periods",
        )
        stored = int(archive_new)
        archive_metadata = {
            "accession": accession, "window": window_label, "archive_sha256": archive_sha,
            "archive_url": archive_url, "archive_bytes": len(archive_bytes),
            "r03_commit": R03_COMMIT, "parser_version": R03_FORM345_PARSER_VERSION,
            "selected_rows_by_table": {name: len(item["rows"]) for name, item in tables.items()},
            "sec_original_sha256": original_sha, "sec_original_url": original_url,
        }
        with connect() as conn:
            result = conn.execute(
                """INSERT INTO observation(document_version_id,source_location,field_name,
                   literal_value,parsed_value,parser_version,error_flags)
                   VALUES (%s,%s,'dataset_archive_metadata',%s,%s,%s,ARRAY['unreviewed_sample'])
                   ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                   DO NOTHING""",
                (archive_version, f"/R03/archive/{accession}",
                 json.dumps(archive_metadata, sort_keys=True), json.dumps(archive_metadata),
                 R03_FORM345_PARSER_VERSION),
            )
            stored += max(result.rowcount, 0)

        matched = 0
        exact = 0
        precision_only = 0
        mismatched_transactions = 0
        unmatched_r03_transactions = 0
        matched_holdings = 0
        exact_holdings = 0
        precision_rounded_holdings = 0
        mismatched_holdings = 0
        unmatched_r03_holdings = 0
        observations = []
        for member, table in tables.items():
            for line_number, row in table["rows"]:
                comparison = None
                xml_location = None
                if member in {"NONDERIV_TRANS.tsv", "DERIV_TRANS.tsv"}:
                    key = (member, _form345_identity(row, member, xml=False))
                    candidate = xml_queues[key].popleft() if xml_queues[key] else None
                    if candidate:
                        xml_location, xml_record = candidate
                        comparison = _form345_comparison(xml_record, row, member)
                        bad_fields = [name for name, value in comparison.items()
                                      if value["status"] == "mismatch"]
                        rounded_fields = [name for name, value in comparison.items()
                                          if value["status"] == "rounded_match"]
                        matched += 1
                        if bad_fields:
                            mismatched_transactions += 1
                            match_status = "mismatch"
                        elif rounded_fields:
                            precision_only += 1
                            match_status = "precision_rounded"
                        else:
                            exact += 1
                            match_status = "exact_value_match"
                    else:
                        unmatched_r03_transactions += 1
                        match_status = "unmatched_to_xml"
                elif member in {"NONDERIV_HOLDING.tsv", "DERIV_HOLDING.tsv"}:
                    key = (member, _form345_holding_identity(row, member, xml=False))
                    candidates = xml_holding_queues[key]
                    if candidates:
                        evaluated = []
                        for index, (candidate_location, candidate_record) in enumerate(candidates):
                            candidate_comparison = _form345_holding_comparison(
                                candidate_record, row, member
                            )
                            bad_count = sum(value["status"] == "mismatch"
                                            for value in candidate_comparison.values())
                            rounded_count = sum(value["status"] == "rounded_match"
                                                for value in candidate_comparison.values())
                            evaluated.append((bad_count, rounded_count, index,
                                              candidate_location, candidate_record,
                                              candidate_comparison))
                        (_, _, selected_index, xml_location, xml_record, comparison) = min(
                            evaluated, key=lambda item: item[:3]
                        )
                        del candidates[selected_index]
                        bad_fields = [name for name, value in comparison.items()
                                      if value["status"] == "mismatch"]
                        rounded_fields = [name for name, value in comparison.items()
                                          if value["status"] == "rounded_match"]
                        matched_holdings += 1
                        if bad_fields:
                            mismatched_holdings += 1
                            match_status = "holding_mismatch"
                        elif rounded_fields:
                            precision_rounded_holdings += 1
                            match_status = "holding_precision_rounded"
                        else:
                            exact_holdings += 1
                            match_status = "exact_holding_match"
                    else:
                        unmatched_r03_holdings += 1
                        match_status = "unmatched_holding_to_xml"
                else:
                    match_status = "not_transaction_comparison"

                row_key = (row.get(table["key_column"]) or "").strip() if table["key_column"] else ""
                row_hash = hashlib.sha256(json.dumps(row, sort_keys=True).encode("utf-8")).hexdigest()[:16]
                row_key = row_key or row_hash
                source_location = (
                    f"/R03/{archive_native_id}/{accession}/{member}/{row_key}@line-{line_number}"
                )
                parsed_value = {
                    "fields": row,
                    "filing": filing,
                    "availableAt": available_at.isoformat(),
                    "availabilitySource": availability_precision,
                    "archiveNativeId": archive_native_id,
                    "archiveSha256": archive_sha,
                    "archiveUrl": archive_url,
                    "secOriginalSha256": original_sha,
                    "secOriginalUrl": original_url,
                    "xmlSourceLocation": xml_location,
                    "xmlMatchStatus": match_status,
                    "xmlFieldComparison": comparison,
                }
                flags = ["unreviewed_sample"]
                if match_status in {"mismatch", "unmatched_to_xml", "holding_mismatch",
                                    "unmatched_holding_to_xml"}:
                    flags.append("parser_mismatch")
                elif match_status in {"precision_rounded", "holding_precision_rounded"}:
                    flags.append("source_precision_reduced")
                literal = "\t".join(row.get(header, "") or "" for header in table["headers"])
                observations.append((source_location, table["field_name"], literal,
                                     json.dumps(parsed_value), flags))

        unmatched_xml = sum(len(queue) for queue in xml_queues.values())
        unmatched_xml_holdings = sum(len(queue) for queue in xml_holding_queues.values())
        with connect() as conn:
            for source_location, field_name, literal, parsed_value, flags in observations:
                result = conn.execute(
                    """INSERT INTO observation(document_version_id,source_location,field_name,
                       literal_value,parsed_value,parser_version,error_flags)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                       DO NOTHING""",
                    (original_version, source_location, field_name, literal, parsed_value,
                     R03_FORM345_PARSER_VERSION, flags),
                )
                stored += max(result.rowcount, 0)

        finish_run(run_id, "F02", discovered=1 + selected_row_count,
                   stored=stored, watermark=filing["filing_date"])
        with connect() as conn:
            conn.execute(
                """UPDATE source_status SET status='sample_only',
                   incident='Accession-scoped R03 Form 3/4/5 sample rows were linked to captured SEC originals; F02 remains research'
                   WHERE source_id='F02'"""
            )
        return {
            "source": "F02", "state": "research", "status": "sample_only",
            "accession": accession, "form": filing["form"], "issuer_cik": filing["cik"],
            "filing_date": filing["filing_date"], "period_of_report": filing["period_of_report"],
            "date_of_original_submission": filing["date_of_original_submission"],
            "available_at_proxy": available_at.isoformat(),
            "availability_method": availability_precision,
            "archive_url": archive_url, "archive_sha256": archive_sha,
            "archive_bytes": len(archive_bytes), "r03_commit": R03_COMMIT,
            "r03_parser_version": R03_FORM345_PARSER_VERSION,
            "r03_rows_by_table": {name: len(item["rows"]) for name, item in tables.items()},
            "r03_transaction_rows": sum(len(tables[name]["rows"])
                                         for name in ("NONDERIV_TRANS.tsv", "DERIV_TRANS.tsv")),
            "xml_transaction_rows": len(xml_rows), "matched_transaction_rows": matched,
            "exact_value_matches": exact, "precision_rounded_matches": precision_only,
            "mismatched_transaction_rows": mismatched_transactions,
            "unmatched_r03_transaction_rows": unmatched_r03_transactions,
            "unmatched_xml_rows": unmatched_xml,
            "r03_holding_rows": sum(len(tables[name]["rows"])
                                     for name in ("NONDERIV_HOLDING.tsv", "DERIV_HOLDING.tsv")),
            "xml_holding_rows": len(xml_holding_rows), "matched_holding_rows": matched_holdings,
            "exact_holding_matches": exact_holdings,
            "precision_rounded_holding_matches": precision_rounded_holdings,
            "mismatched_holding_rows": mismatched_holdings,
            "unmatched_r03_holding_rows": unmatched_r03_holdings,
            "unmatched_xml_holding_rows": unmatched_xml_holdings,
            "mismatched_or_unmatched_rows": (mismatched_transactions + unmatched_r03_transactions
                                               + unmatched_xml + mismatched_holdings
                                               + unmatched_r03_holdings + unmatched_xml_holdings),
            "stored_new_archive": bool(archive_new),
            "stored_new_observations": stored - int(archive_new),
        }
    except Exception as exc:
        finish_run(run_id, "F02", discovered=1, stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise
