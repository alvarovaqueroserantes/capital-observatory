"""Check Public Filings publisher-index freshness using aggregate metadata only.

This does not download feed parts or inspect transaction rows. First/last row
keys in the index are parsed only for validation and never written or printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INDEX_URL = "https://publicfilings.org/congress/data/feed/index.v1.json"
MAX_INDEX_BYTES = 2_000_000
MAX_PARTS = 500
MAX_ROWS = 1_000_000


class SnapshotError(RuntimeError):
    """Safe-to-display metadata validation or network failure."""


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        target = urllib.parse.urlsplit(newurl)
        if target.scheme != "https" or target.hostname != "publicfilings.org" or target.username or target.password:
            raise SnapshotError("The publisher index redirected outside its approved HTTPS host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_index(opener: Any | None = None) -> tuple[dict[str, Any], bytes]:
    request = urllib.request.Request(INDEX_URL, headers={"User-Agent": "CapitalObservatoryLocalMetadataCheck/1.0", "Accept": "application/json"})
    client = opener or urllib.request.build_opener(SameHostRedirect())
    try:
        with client.open(request, timeout=30) as response:
            if response.geturl() != INDEX_URL:
                final = urllib.parse.urlsplit(response.geturl())
                if final.scheme != "https" or final.hostname != "publicfilings.org" or final.username or final.password:
                    raise SnapshotError("The publisher index resolved outside its approved HTTPS host.")
            declared = response.headers.get("Content-Length")
            if declared is not None and int(declared) > MAX_INDEX_BYTES:
                raise SnapshotError("The publisher index exceeded its configured byte limit.")
            raw = response.read(MAX_INDEX_BYTES + 1)
            if len(raw) > MAX_INDEX_BYTES:
                raise SnapshotError("The publisher index exceeded its configured byte limit.")
    except SnapshotError:
        raise
    except Exception as exc:
        raise SnapshotError("The Public Filings metadata request failed; no response body was logged.") from exc
    try:
        value = json.loads(raw)
    except Exception as exc:
        raise SnapshotError("The Public Filings index is not valid JSON.") from exc
    if not isinstance(value, dict):
        raise SnapshotError("The Public Filings index root must be an object.")
    return value, raw


def summarize_index(index: dict[str, Any], raw: bytes) -> dict[str, Any]:
    version = index.get("dataset_version")
    build_id = index.get("build_id")
    generated_at = index.get("generated_at")
    if type(version) is not int or version < 1 or not isinstance(build_id, str) or not build_id or not isinstance(generated_at, str):
        raise SnapshotError("The publisher index is missing version, build, or generation metadata.")
    try:
        generated = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError("The publisher generation timestamp is invalid.") from exc
    if generated.tzinfo is None:
        raise SnapshotError("The publisher generation timestamp has no timezone.")
    totals = {key: index.get(key) for key in ("item_total", "txn_total", "paper_total", "page_count", "ceiling_bytes")}
    if any(type(value) is not int or value < 0 for value in totals.values()):
        raise SnapshotError("The publisher index has invalid aggregate totals.")
    if totals["item_total"] > MAX_ROWS or totals["txn_total"] + totals["paper_total"] != totals["item_total"]:
        raise SnapshotError("The publisher index aggregate totals are inconsistent or exceed limits.")
    parts = index.get("parts")
    if not isinstance(parts, list) or not parts or len(parts) > MAX_PARTS:
        raise SnapshotError("The publisher index has an invalid number of part manifests.")
    row_cursor = 0
    transaction_cursor = 0
    paper_cursor = 0
    by_year: dict[int, dict[str, int]] = {}
    seen_parts: set[str] = set()
    for part in parts:
        if not isinstance(part, dict):
            raise SnapshotError("The publisher index includes an invalid part record.")
        name, year = part.get("part"), part.get("year")
        rows, txn_rows = part.get("rows"), part.get("txn_rows")
        offset, txn_offset, size = part.get("offset"), part.get("txn_offset"), part.get("bytes")
        first_key, last_key = part.get("first_key"), part.get("last_key")
        if (
            not isinstance(name, str)
            or not name
            or name in seen_parts
            or type(year) is not int
            or not 2000 <= year <= 2200
            or type(rows) is not int
            or rows < 1
            or type(txn_rows) is not int
            or not 0 <= txn_rows <= rows
            or offset != row_cursor
            or txn_offset != transaction_cursor
            or type(size) is not int
            or not 1 <= size <= 2_000_000
            or not isinstance(first_key, str)
            or not isinstance(last_key, str)
        ):
            raise SnapshotError("The publisher part manifest failed its continuity or shape checks.")
        seen_parts.add(name)
        row_cursor += rows
        transaction_cursor += txn_rows
        paper_cursor += rows - txn_rows
        year_totals = by_year.setdefault(year, {"items": 0, "transactions": 0, "paperItems": 0, "parts": 0})
        year_totals["items"] += rows
        year_totals["transactions"] += txn_rows
        year_totals["paperItems"] += rows - txn_rows
        year_totals["parts"] += 1
    if (
        row_cursor != totals["item_total"]
        or transaction_cursor != totals["txn_total"]
        or paper_cursor != totals["paper_total"]
    ):
        raise SnapshotError("The publisher part totals do not reconcile to the index totals.")
    years = sorted(by_year)
    return {
        "schemaVersion": "public-filings-index-metadata/v1",
        "privacyBoundary": "publisher aggregate metadata only; no feed part or transaction row downloaded",
        "publisher": "Public Filings",
        "indexUrl": INDEX_URL,
        "datasetVersion": version,
        "buildId": build_id,
        "generatedAt": generated.isoformat().replace("+00:00", "Z"),
        "indexSha256": hashlib.sha256(raw).hexdigest(),
        "totals": {
            "items": totals["item_total"],
            "transactionRows": totals["txn_total"],
            "paperItems": totals["paper_total"],
            "parts": len(parts),
            "years": len(years),
            "firstYear": years[0],
            "lastYear": years[-1],
        },
        "yearAggregates": [{"year": year, **by_year[year]} for year in years],
        "comparisonStatus": "not_comparable_to_House_PTR_document_index",
        "comparisonLimit": "Publisher totals mix chambers, transaction rows, and paper filing placeholders; metadata does not provide annual distinct House PTR document counts.",
        "publisherAuthenticityVerified": False,
        "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def _output_path(path: Path) -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise SnapshotError("LOCALAPPDATA is unavailable; no report was written.")
    root = Path(local_app_data).resolve(strict=True)
    resolved = path.resolve(strict=False)
    repository = Path(__file__).resolve().parents[1]
    if resolved == root or root not in resolved.parents or resolved == repository or repository in resolved.parents:
        raise SnapshotError("The aggregate report must be under local application data and outside the repository.")
    if path.exists():
        raise SnapshotError("The aggregate report already exists; choose a new filename.")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-path", required=True, type=Path)
    args = parser.parse_args()
    try:
        index, raw = fetch_index()
        report = summarize_index(index, raw)
        target = _output_path(args.output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(json.dumps({"result": "written", "buildId": report["buildId"], "path": str(target)}) + "\n")
        return 0
    except SnapshotError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 2
    except Exception:
        sys.stderr.write("The local publisher-metadata check failed; no feed rows were inspected.\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
