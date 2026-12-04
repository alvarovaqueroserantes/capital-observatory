"""Conservative SEC filing discovery; sources stay disabled until gates pass."""

from __future__ import annotations

import json
import os
import re
from threading import Lock
from time import monotonic, sleep
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .storage import begin_run, finish_run, source_is_enabled, store_document

VERSION = "sec-discovery-0.1.0"
FORMS = {"F01": {"13F-HR", "13F-HR/A"},
         "F02": {"3", "3/A", "4", "4/A", "5", "5/A"}}
MAX_BYTES = 50_000_000
SEC_REQUEST_INTERVAL_SECONDS = 0.2
_SEC_REQUEST_LOCK = Lock()
_LAST_SEC_REQUEST_AT = 0.0


def fetch_bytes(url: str, accept: str = "application/json") -> bytes:
    global _LAST_SEC_REQUEST_AT
    agent = os.environ.get("SEC_USER_AGENT", "")
    if not re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", agent):
        raise ValueError("SEC_USER_AGENT must identify an operator and contact email")
    with _SEC_REQUEST_LOCK:
        wait_seconds = SEC_REQUEST_INTERVAL_SECONDS - (monotonic() - _LAST_SEC_REQUEST_AT)
        if wait_seconds > 0:
            sleep(wait_seconds)
        _LAST_SEC_REQUEST_AT = monotonic()
    request = Request(url, headers={"User-Agent": agent, "Accept": accept})
    try:
        with urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"SEC HTTP {response.status}")
            body = response.read(MAX_BYTES + 1)
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"SEC request failed: {exc}") from exc
    if len(body) > MAX_BYTES:
        raise ValueError("SEC response exceeds configured size limit")
    return body


def fetch_json(url: str) -> dict:
    return json.loads(fetch_bytes(url, "application/json"))


def recent_filings(
    submissions: dict,
    source_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Discover accessions; this does not validate filing fields or amendments."""
    recent = submissions.get("filings", {}).get("recent", {})
    fields = ("accessionNumber", "form", "primaryDocument", "filingDate", "reportDate", "acceptanceDateTime")
    count = len(recent.get("accessionNumber", []))
    if any(len(recent.get(field, [])) < count for field in fields):
        raise ValueError("SEC submissions arrays are incomplete")
    cik = int(submissions["cik"])
    rows = []
    for i in range(count):
        form = recent["form"][i]
        if form not in FORMS[source_id]:
            continue
        filing_date = recent["filingDate"][i]
        if (start_date is not None and filing_date < start_date) or (
            end_date is not None and filing_date > end_date
        ):
            continue
        accession = recent["accessionNumber"][i]
        primary = recent["primaryDocument"][i]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError("Unexpected SEC accession format")
        parts = primary.split("/")
        if (not primary or "\\" in primary or
                any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."}
                    for part in parts)):
            raise ValueError("Unsafe SEC primary document name")
        rows.append({"accession": accession, "form": form,
                     "filing_date": filing_date,
                     "report_date": recent["reportDate"][i],
                     "accepted": recent["acceptanceDateTime"][i],
                     "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{primary}"})
    return rows


def company_filings(
    submissions: dict,
    source_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """Include SEC archived submission shards for a bounded historical filing window."""
    if source_id not in FORMS:
        raise ValueError("Unsupported SEC source")
    if start_date is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_date):
        raise ValueError("start_date must be an ISO date")
    if end_date is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_date):
        raise ValueError("end_date must be an ISO date")
    try:
        if start_date is not None:
            datetime.strptime(start_date, "%Y-%m-%d")
        if end_date is not None:
            datetime.strptime(end_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("filing bounds must be valid ISO dates") from None
    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValueError("start_date must not be later than end_date")

    rows = recent_filings(submissions, source_id, start_date, end_date)
    archive_files = submissions.get("filings", {}).get("files", [])
    if not isinstance(archive_files, list):
        raise ValueError("SEC submission archive index is malformed")
    cik = int(submissions["cik"])
    for archive in archive_files:
        if not isinstance(archive, dict):
            raise ValueError("SEC submission archive entry is malformed")
        name = archive.get("name", "")
        if not re.fullmatch(rf"CIK{cik:010d}-submissions-\d{{3}}\.json", name):
            raise ValueError("SEC submission archive filename is unsafe")
        filing_from = archive.get("filingFrom")
        filing_to = archive.get("filingTo")
        if (
            not isinstance(filing_from, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filing_from)
            or not isinstance(filing_to, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filing_to)
        ):
            raise ValueError("SEC submission archive date range is malformed")
        try:
            datetime.strptime(filing_from, "%Y-%m-%d")
            datetime.strptime(filing_to, "%Y-%m-%d")
        except ValueError:
            raise ValueError("SEC submission archive date range is malformed") from None
        if start_date is not None and filing_to < start_date:
            continue
        if end_date is not None and filing_from > end_date:
            continue
        archived = fetch_json(f"https://data.sec.gov/submissions/{name}")
        rows.extend(recent_filings(
            {"cik": str(cik), "filings": {"recent": archived}},
            source_id, start_date, end_date,
        ))

    unique: dict[str, dict] = {}
    for row in rows:
        accession = row["accession"]
        if accession in unique and unique[accession] != row:
            raise ValueError("Conflicting SEC filing metadata for one accession")
        unique[accession] = row
    filtered = [
        row for row in unique.values()
        if (start_date is None or row["filing_date"] >= start_date)
        and (end_date is None or row["filing_date"] <= end_date)
    ]
    return sorted(filtered, key=lambda row: (row["filing_date"], row["accession"]))


def collect(cik: str, source_id: str) -> dict:
    if source_id not in FORMS:
        raise ValueError("Unsupported SEC source")
    if not re.fullmatch(r"\d{1,10}", cik):
        raise ValueError("CIK must contain 1 to 10 digits")
    if not source_is_enabled(source_id):
        return {"source": source_id, "status": "skipped", "reason": "source gates incomplete"}
    run_id = begin_run(source_id, VERSION)
    discovered = stored = 0
    try:
        submissions_url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
        submissions = fetch_json(submissions_url)
        rows = recent_filings(submissions, source_id)
        discovered = len(rows)
        # Preserve SEC's original submission index; individual filing fetches follow
        # only after document and field-level accuracy gates are completed.
        content = json.dumps(submissions, sort_keys=True).encode("utf-8")
        _, is_new = store_document(
            source_id=source_id, native_id=f"submissions:{int(cik):010d}",
            url=submissions_url, content=content, content_type="application/json",
            filed_at=None, public_at=None, precision="unknown", parser_version=VERSION)
        stored = int(is_new)
        finish_run(run_id, source_id, discovered=discovered, stored=stored,
                   watermark=datetime.now(timezone.utc).isoformat())
        return {"source": source_id, "status": "success", "discovered": discovered,
                "stored": stored, "note": "Filing discovery only; no verified events"}
    except Exception as exc:
        finish_run(run_id, source_id, discovered=discovered, stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise
