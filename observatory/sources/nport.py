"""SEC N-PORT / N-PORT-P fund holdings (research source F33).

Bounded, read-only access to a fund's public portfolio-holdings filing. This
module parses an N-PORT XML into a fund header and a holdings schedule so the
observatory can compute fund *look-through* later. It writes nothing: F33 stays
``research`` until its access, field, temporal, identity, output and cost gates
pass, exactly like the other sources. The confidential monthly N-PORT omits
holdings; only the public N-PORT-P (or a published filing) carries them.

Everything here is a fund's self-reported schedule at a period end, filed with a
delay: it is a holdings snapshot, never a transaction, and a missing holding is
not proof of a sale.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote

from ..storage import begin_run, connect, finish_run, store_document

FORMS = {
    "N-PORT", "N-PORT-P", "N-PORT/A", "N-PORT-P/A",
    "NPORT", "NPORT-P", "NPORT/A", "NPORT-P/A",
}
MAX_HOLDINGS = 20000
PARSER_VERSION = "sec-nport-xml-0.1.0"
FTS_URL = "https://efts.sec.gov/LATEST/search-index"
FTS_FORM = "NPORT-P"


class NportError(ValueError):
    """Raised when an N-PORT document or request is malformed."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element, name: str) -> str | None:
    for child in element:
        if _local(child.tag) == name:
            text = (child.text or "").strip()
            if text:
                return text
    return None


def _deep_text(element, name: str) -> str | None:
    for node in element.iter():
        if node is not element and _local(node.tag) == name:
            text = (node.text or "").strip()
            if text:
                return text
    return None


def _to_float(value):
    if value is None:
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_nport(content: bytes) -> dict:
    """Parse an N-PORT XML into a fund header and a holdings schedule."""
    if not isinstance(content, (bytes, bytearray)) or not content.strip():
        raise NportError("N-PORT document is empty")
    if b"<!ENTITY" in bytes(content).upper():
        raise NportError("N-PORT document contains a forbidden entity declaration")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise NportError("N-PORT XML is malformed") from exc

    gen = next((node for node in root.iter() if _local(node.tag) == "genInfo"), root)
    fund = {
        "series_name": _child_text(gen, "seriesName") or _deep_text(root, "seriesName"),
        "series_id": _child_text(gen, "seriesId") or _deep_text(root, "seriesId"),
        "class_name": _child_text(gen, "className"),
        "class_id": _child_text(gen, "classId"),
        "report_date": _child_text(gen, "repPdDate") or _deep_text(root, "repPdDate"),
        "net_assets": _to_float(_child_text(gen, "netAssets")),
        "total_assets": _to_float(_child_text(gen, "totAssets")),
        "total_liabilities": _to_float(_child_text(gen, "totLiabs")),
    }

    holdings = []
    for node in root.iter():
        if _local(node.tag) != "invstOrSec":
            continue
        identifiers = next(
            (child for child in node.iter() if _local(child.tag) == "identifiers"), None
        )
        isin = None
        if identifiers is not None:
            for candidate in identifiers.iter():
                if _local(candidate.tag) == "isin":
                    isin = (candidate.get("value") or (candidate.text or "").strip()) or None
                    if isin:
                        break
        holdings.append({
            "name": _child_text(node, "name"),
            "cusip": _child_text(node, "cusip"),
            "isin": isin,
            "lei": _child_text(node, "lei"),
            "title": _child_text(node, "title"),
            "balance": _to_float(_child_text(node, "balance")),
            "value_usd": _to_float(_child_text(node, "valUSD")),
            "pct_value": _to_float(_child_text(node, "pctVal")),
            "asset_category": _child_text(node, "assetCat"),
            "investment_country": _child_text(node, "invCountry"),
        })
        if len(holdings) > MAX_HOLDINGS:
            raise NportError("N-PORT holdings exceed the configured bound")

    if fund["series_name"] is None and not holdings:
        raise NportError("N-PORT document has neither a fund header nor holdings")
    return {
        "fund": fund,
        "holdings": holdings,
        "holdings_count": len(holdings),
        "scope": (
            "fund self-reported holdings schedule at a period end, filed with a "
            "delay; a holdings snapshot, not a transaction"
        ),
    }


def summarize_nport(parsed: dict, top_n: int = 25) -> dict:
    """Aggregate a parsed N-PORT into counts and the largest positions."""
    if not isinstance(parsed, dict) or "holdings" not in parsed:
        raise NportError("parsed N-PORT is malformed")
    holdings = parsed["holdings"]
    ranked = sorted(
        (item for item in holdings if item.get("pct_value") is not None),
        key=lambda item: item["pct_value"], reverse=True,
    )
    by_country: dict[str, float] = {}
    by_category: dict[str, int] = {}
    for item in holdings:
        if item.get("value_usd"):
            country = item.get("investment_country") or "unknown"
            by_country[country] = round(by_country.get(country, 0.0) + item["value_usd"], 2)
        category = item.get("asset_category") or "unknown"
        by_category[category] = by_category.get(category, 0) + 1
    return {
        "fund": parsed["fund"],
        "holdings_count": parsed["holdings_count"],
        "top_holdings": ranked[:top_n],
        "value_usd_by_country": dict(sorted(by_country.items(), key=lambda kv: kv[1], reverse=True)[:20]),
        "count_by_asset_category": dict(sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)),
        "scope": parsed["scope"],
    }


def recent_nport_filings(submissions: dict, start_date: str | None = None, end_date: str | None = None) -> list[dict]:
    """Discover a fund's N-PORT filings from a SEC submissions JSON (no fetch)."""
    if not isinstance(submissions, dict) or "cik" not in submissions:
        raise NportError("SEC submissions payload is malformed")
    recent = submissions.get("filings", {}).get("recent", {})
    fields = ("accessionNumber", "form", "primaryDocument", "filingDate", "reportDate")
    count = len(recent.get("accessionNumber", []))
    if any(len(recent.get(field, [])) < count for field in fields):
        raise NportError("SEC submissions arrays are incomplete")
    cik = int(submissions["cik"])
    rows = []
    for index in range(count):
        form = recent["form"][index]
        if form not in FORMS:
            continue
        filing_date = recent["filingDate"][index]
        if start_date is not None and filing_date < start_date:
            continue
        if end_date is not None and filing_date > end_date:
            continue
        accession = recent["accessionNumber"][index]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise NportError("Unexpected SEC accession format")
        rows.append({
            "accession": accession,
            "form": form,
            "filing_date": filing_date,
            "report_date": recent["reportDate"][index],
            "url": (
                f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accession.replace('-', '')}/{accession}.txt"
            ),
        })
    return sorted(rows, key=lambda row: (row["filing_date"], row["accession"]))


def _check_date_window(start_date: str | None, end_date: str | None) -> None:
    for name, value in (("start_date", start_date), ("end_date", end_date)):
        if value is None:
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
            raise NportError(f"{name} must be an ISO date (YYYY-MM-DD)")
        try:
            date.fromisoformat(str(value))
        except ValueError:
            raise NportError(f"{name} must be a valid ISO date") from None
    if start_date is not None and end_date is not None and start_date > end_date:
        raise NportError("start_date must not be later than end_date")


def company_nport_filings(submissions: dict, start_date: str | None = None,
                          end_date: str | None = None, fetch_json=None) -> list[dict]:
    """Discover a fund's N-PORT filings across the recent array **and** archived shards.

    The SEC submissions payload only lists the most recent ~1,000 filings; older
    ones live in yearly archive shards under ``filings.files``. This mirrors
    ``observatory.sec.company_filings`` for N-PORT so discovery is not limited to
    the recent window.
    """
    from ..sec import fetch_json as sec_fetch_json

    if not isinstance(submissions, dict) or "cik" not in submissions:
        raise NportError("SEC submissions payload is malformed")
    _check_date_window(start_date, end_date)
    reader = fetch_json or sec_fetch_json
    cik = int(submissions["cik"])

    rows = recent_nport_filings(submissions, start_date, end_date)
    archive_files = submissions.get("filings", {}).get("files", [])
    if not isinstance(archive_files, list):
        raise NportError("SEC submission archive index is malformed")
    for archive in archive_files:
        if not isinstance(archive, dict):
            raise NportError("SEC submission archive entry is malformed")
        name = archive.get("name", "")
        if not re.fullmatch(rf"CIK{cik:010d}-submissions-\d{{3}}\.json", name):
            raise NportError("SEC submission archive filename is unsafe")
        filing_from = archive.get("filingFrom")
        filing_to = archive.get("filingTo")
        if (
            not isinstance(filing_from, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filing_from)
            or not isinstance(filing_to, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", filing_to)
        ):
            raise NportError("SEC submission archive date range is malformed")
        if start_date is not None and filing_to < start_date:
            continue
        if end_date is not None and filing_from > end_date:
            continue
        archived = reader(f"https://data.sec.gov/submissions/{name}")
        rows.extend(recent_nport_filings(
            {"cik": str(cik), "filings": {"recent": archived}},
            start_date, end_date,
        ))

    unique: dict[str, dict] = {}
    for row in rows:
        accession = row["accession"]
        if accession in unique and unique[accession] != row:
            raise NportError("Conflicting SEC filing metadata for one accession")
        unique[accession] = row
    return sorted(unique.values(), key=lambda row: (row["filing_date"], row["accession"]))


def fetch_and_parse(url: str, fetch=None) -> dict:
    """Fetch one N-PORT XML URL through the SEC reader and parse it (read-only)."""
    from ..sec import fetch_bytes

    if not isinstance(url, str) or not url.startswith("https://www.sec.gov/"):
        raise NportError("N-PORT URL must be an official https://www.sec.gov/ URL")
    reader = fetch or fetch_bytes
    content = reader(url, "application/xml")
    return parse_nport(content)


_FILENAME = re.compile(r"[A-Za-z0-9_.-]+")


def _check_cik(cik) -> str:
    if not re.fullmatch(r"[0-9]{1,10}", str(cik)) or int(cik) == 0:
        raise NportError("cik must be a positive SEC CIK with 1 to 10 digits")
    return str(int(cik))


def _check_accession(accession) -> str:
    if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", str(accession)):
        raise NportError("accession must use the SEC format 0000000000-00-000000")
    return str(accession)


def nport_index_files(cik, accession, fetch_json=None) -> list[str]:
    """List the file names in one filing's EDGAR index (bounded, safe names only)."""
    from ..sec import fetch_json as sec_fetch_json

    cik = _check_cik(cik)
    accession = _check_accession(accession)
    reader = fetch_json or sec_fetch_json
    url = (
        f"https://www.sec.gov/Archives/edgar/data/{cik}/"
        f"{accession.replace('-', '')}/index.json"
    )
    payload = reader(url)
    items = ((payload or {}).get("directory") or {}).get("item") or []
    if not isinstance(items, list):
        raise NportError("EDGAR filing index is malformed")
    files = []
    for item in items:
        name = str((item or {}).get("name") or "")
        if not name or not _FILENAME.fullmatch(name) or name in {".", ".."}:
            continue
        files.append(name)
    return files


def resolve_schedule_url(cik, accession, fetch_json=None) -> str:
    """Resolve the official URL of the N-PORT holdings XML inside one filing."""
    cik = _check_cik(cik)
    accession = _check_accession(accession)
    files = nport_index_files(cik, accession, fetch_json=fetch_json)
    preferred = [name for name in files if name.lower() == "primary_doc.xml"]
    candidates = preferred or [name for name in files if name.lower().endswith(".xml")]
    if not candidates:
        raise NportError("no N-PORT XML file found in the filing index")
    name = candidates[0]
    return (
        f"https://www.sec.gov/Archives/edgar/data/{cik}/"
        f"{accession.replace('-', '')}/{name}"
    )


def latest_fund_schedule(cik, fetch_json=None, fetch_bytes=None,
                         start_date: str | None = None, end_date: str | None = None) -> dict:
    """Resolve and parse a fund's most recent public N-PORT schedule by CIK."""
    from ..sec import fetch_json as sec_fetch_json

    cik = _check_cik(cik)
    reader = fetch_json or sec_fetch_json
    submissions = reader(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    filings = recent_nport_filings(submissions, start_date, end_date)
    if not filings:
        raise NportError("no N-PORT filings found for the fund CIK")
    filing = filings[-1]
    url = resolve_schedule_url(cik, filing["accession"], fetch_json=reader)
    parsed = fetch_and_parse(url, fetch=fetch_bytes)
    return {"filing": filing, "url": url, "parsed": parsed}


def search_fund_ciks(query, limit: int = 100, fetch_json=None) -> dict:
    """Find candidate fund CIKs whose N-PORT-P filings mention a name or CUSIP.

    Uses the official EDGAR full-text search. A candidate is a filer that
    mentioned the term somewhere in an N-PORT-P document (for example, as a
    holding), so this is a discovery aid: it narrows the fund CIK to try, and it
    is not a verified name-to-series mapping.
    """
    from ..sec import fetch_json as sec_fetch_json

    if not query or not str(query).strip():
        raise NportError("query is required")
    if len(str(query)) > 200:
        raise NportError("query must be at most 200 characters")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise NportError("limit must be between 1 and 100")
    reader = fetch_json or sec_fetch_json
    url = f"{FTS_URL}?q={quote(str(query))}&forms={FTS_FORM}"
    try:
        payload = reader(url)
    except Exception as exc:  # network / rate limit / upstream error
        raise NportError(f"SEC full-text search is unavailable: {exc}") from None
    hits_block = (payload or {}).get("hits") or {}
    hits = hits_block.get("hits") or []
    total = (hits_block.get("total") or {}).get("value")
    candidates: dict[str, dict] = {}
    for hit in hits[:limit]:
        source = (hit or {}).get("_source") or {}
        ciks = source.get("ciks") or []
        if not ciks:
            continue
        entry = None
        for raw_cik in ciks:
            text = str(raw_cik)
            if not re.fullmatch(r"[0-9]{1,10}", text) or int(text) == 0:
                continue
            cik = str(int(text))
            entry = candidates.setdefault(
                cik, {"cik": cik, "names": set(), "matches": 0, "filings": []}
            )
        if entry is None:
            continue
        for name in source.get("display_names") or []:
            entry["names"].add(str(name))
        entry["matches"] += 1
        entry["filings"].append({
            "accession": source.get("adsh"),
            "file_date": source.get("file_date"),
            "period_ending": source.get("period_ending"),
        })
    ranked = []
    for entry in candidates.values():
        entry["names"] = sorted(entry["names"])
        entry["filings"] = entry["filings"][:5]
        ranked.append(entry)
    ranked.sort(key=lambda item: (-item["matches"], item["cik"]))
    return {
        "query": str(query).strip(),
        "total_hits": total,
        "candidates": ranked,
        "scope": (
            "EDGAR full-text candidates that mention the term in N-PORT-P filings; "
            "a candidate filer CIK to try, not a verified fund-to-series mapping"
        ),
    }


def _day_at_utc(value):
    if not value:
        return None
    try:
        return datetime.combine(date.fromisoformat(str(value)), time.min, tzinfo=timezone.utc)
    except ValueError:
        return None


def store_schedule(parsed: dict, filing: dict, *, cik, content: bytes, url: str) -> dict:
    """Store one N-PORT XML as an unreviewed F33 document plus observations."""
    accession = _check_accession(filing.get("accession"))
    filed_at = _day_at_utc(filing.get("filing_date"))
    period_end_at = _day_at_utc(filing.get("report_date"))
    version_id, is_new = store_document(
        source_id="F33", native_id=f"{accession}:primary_doc", url=url, content=content,
        content_type="application/xml; SEC N-PORT", filed_at=filed_at, public_at=filed_at,
        precision="filing_date_only", parser_version=PARSER_VERSION,
        filed_time_precision="filing_date_only", period_end_at=period_end_at,
        period_end_precision="report_date_only" if period_end_at else "unknown",
    )
    observations = 0
    if is_new:
        header = {
            "cik": str(int(cik)), "accession": accession, "form": filing.get("form"),
            "filing_date": filing.get("filing_date"), "report_date": filing.get("report_date"),
            "series_id": (parsed.get("fund") or {}).get("series_id"),
            "class_id": (parsed.get("fund") or {}).get("class_id"),
            "series_name": (parsed.get("fund") or {}).get("series_name"),
        }
        rows = [{"source_location": "/N-PORT/fund", "field_name": "fund_header",
                 "literal_value": json.dumps(header, sort_keys=True), "parsed_value": header}]
        for index, holding in enumerate(parsed.get("holdings") or [], start=1):
            rows.append({
                "source_location": f"/N-PORT/invstOrSecs/invstOrSec[{index}]",
                "field_name": "holding_record",
                "literal_value": json.dumps(holding, sort_keys=True),
                "parsed_value": holding,
            })
        with connect() as conn:
            for item in rows:
                conn.execute(
                    """INSERT INTO observation(document_version_id,source_location,field_name,
                       literal_value,parsed_value,parser_version,error_flags)
                       VALUES (%s,%s,%s,%s,%s,%s,ARRAY['unreviewed_sample'])
                       ON CONFLICT(document_version_id,source_location,field_name,parser_version)
                       DO NOTHING""",
                    (version_id, item["source_location"], item["field_name"],
                     item["literal_value"], json.dumps(item["parsed_value"]), PARSER_VERSION),
                )
        observations = len(rows)
    return {"document_version_id": version_id, "is_new": is_new, "observations": observations}


def collect_fund(cik, *, execute: bool = False, start_date: str | None = None,
                 end_date: str | None = None, max_filings: int | None = None,
                 fetch_json=None, fetch_bytes=None) -> dict:
    """Preview (default) or capture a fund's N-PORT filings as unreviewed F33 evidence."""
    from ..sec import fetch_bytes as sec_fetch_bytes
    from ..sec import fetch_json as sec_fetch_json

    if max_filings is not None and (
        isinstance(max_filings, bool) or not isinstance(max_filings, int) or not 1 <= max_filings <= 500
    ):
        raise NportError("max_filings must be between 1 and 500")
    cik = _check_cik(cik)
    reader_json = fetch_json or sec_fetch_json
    reader_bytes = fetch_bytes or sec_fetch_bytes
    submissions = reader_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    filings = company_nport_filings(submissions, start_date, end_date, fetch_json=reader_json)
    if max_filings is not None:
        filings = filings[-max_filings:]
    if not execute:
        return {"source": "F33", "state": "research", "status": "preview",
                "cik": cik, "eligible_filings": len(filings), "filings": filings}
    captured = _captured_f33_accessions()
    pending = [filing for filing in filings if filing["accession"] not in captured]
    run_id = begin_run("F33", PARSER_VERSION)
    stored = 0
    results = []
    try:
        for filing in pending:
            url = resolve_schedule_url(cik, filing["accession"], fetch_json=reader_json)
            content = reader_bytes(url, "application/xml")
            parsed = parse_nport(content)
            outcome = store_schedule(parsed, filing, cik=cik, content=content, url=url)
            stored += int(outcome["is_new"])
            results.append({
                "accession": filing["accession"], "form": filing["form"],
                "holdings": parsed["holdings_count"], "new_document": outcome["is_new"],
            })
        finish_run(run_id, "F33", discovered=len(filings), stored=stored)
        return {"source": "F33", "state": "research", "status": "captured", "cik": cik,
                "discovered": len(filings), "already_captured": len(filings) - len(pending),
                "stored_documents": stored, "results": results}
    except Exception as exc:
        finish_run(run_id, "F33", discovered=len(filings), stored=stored,
                   error=f"{type(exc).__name__}: {exc}")
        raise


def _captured_f33_accessions() -> set[str]:
    """Accessions already stored as F33 documents (for cheap incremental reruns)."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT native_id FROM document
               WHERE source_id = 'F33' AND native_id LIKE '%:primary_doc'"""
        ).fetchall()
    return {str(row[0]).split(":", 1)[0] for row in rows if row[0]}


def captured_fund_schedule(cik, as_of=None) -> dict:
    """Reconstruct the latest captured F33 schedule for a fund CIK (read-only)."""
    cik = _check_cik(cik)
    pattern = f"%/data/{cik}/%"
    query = """
        WITH candidate AS (
            SELECT dv.document_version_id, dv.period_end_at, dv.public_at
            FROM document d
            JOIN document_version dv USING(document_id)
            WHERE d.source_id = 'F33'
              AND d.canonical_url LIKE %s
              AND (%s::timestamptz IS NULL OR dv.public_at <= %s)
              AND EXISTS (SELECT 1 FROM observation o
                          WHERE o.document_version_id = dv.document_version_id
                            AND o.field_name = 'fund_header')
            ORDER BY dv.period_end_at DESC NULLS LAST, dv.ingested_at DESC,
                     dv.document_version_id DESC
            LIMIT 1
        )
        SELECT o.field_name, o.parsed_value
        FROM observation o JOIN candidate c USING(document_version_id)
        WHERE o.field_name IN ('fund_header', 'holding_record')
    """
    with connect() as conn:
        rows = conn.execute(query, (pattern, as_of, as_of)).fetchall()
    if not rows:
        raise NportError("no captured F33 N-PORT schedule found for the requested CIK and as-of")
    fund = None
    holdings = []
    for field_name, parsed in rows:
        record = parsed
        if isinstance(record, str):
            try:
                record = json.loads(record)
            except json.JSONDecodeError:
                continue
        if not isinstance(record, dict):
            continue
        if field_name == "fund_header":
            fund = record
        elif field_name == "holding_record":
            holdings.append(record)
    return {
        "cik": cik, "as_of": as_of, "fund": fund or {}, "holdings": holdings,
        "holdings_count": len(holdings),
        "holdings_source": (
            "captured F33 N-PORT observations; unreviewed; a period-end snapshot, "
            "not a transaction"
        ),
    }


def refresh_watched(*, execute: bool = False, since_days: int | None = None,
                    max_filings: int | None = None,
                    fetch_json=None, fetch_bytes=None) -> dict:
    """Collect every watched F33 fund CIK over a bounded recent window.

    When ``since_days``/``max_filings`` are omitted they are read from the F33
    settings (``nport.since_days`` / ``nport.max_filings``), so depth is
    configurable without editing the scheduled task.
    """
    from ..settings import get_value
    from ..watchlist import list_watchlist

    if since_days is None:
        try:
            since_days = int(get_value("F33", "nport.since_days", 120))
        except (TypeError, ValueError):
            since_days = 120
    if max_filings is None:
        stored_max = get_value("F33", "nport.max_filings")
        if stored_max is not None:
            try:
                max_filings = int(stored_max)
            except (TypeError, ValueError):
                max_filings = None
    if isinstance(since_days, bool) or not isinstance(since_days, int) or not 1 <= since_days <= 3650:
        raise NportError("since_days must be between 1 and 3650")
    entries = [row for row in list_watchlist("F33") if row.get("scheme") == "CIK"]
    start_date = (date.today() - timedelta(days=since_days)).isoformat()
    results = []
    total_stored = 0
    for entry in entries:
        try:
            outcome = collect_fund(
                entry["identifier"], execute=execute, start_date=start_date,
                max_filings=max_filings, fetch_json=fetch_json, fetch_bytes=fetch_bytes,
            )
            stored = outcome.get("stored_documents", 0)
            total_stored += stored
            results.append({
                "cik": entry["identifier"], "label": entry.get("label"),
                "status": outcome.get("status"),
                "discovered": outcome.get("discovered", outcome.get("eligible_filings")),
                "stored_documents": stored,
            })
        except Exception as exc:
            results.append({
                "cik": entry["identifier"], "label": entry.get("label"),
                "status": "error", "error": f"{type(exc).__name__}: {exc}",
            })
    return {
        "source": "F33", "state": "research",
        "mode": "capture" if execute else "dry_run",
        "watched": len(entries), "since": start_date,
        "settings": {"since_days": since_days, "max_filings": max_filings},
        "stored_documents": total_stored, "results": results,
    }


