"""Verify a small R04 House PTR sample against official PDF bytes in memory.

The script reads only filing identity, source URL, and published source hash
columns. It never prints IDs or report contents, and only writes aggregate
counts under the current user's local application-data directory.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

BASE_URL = "https://huggingface.co/datasets/austin-starks/congressional-stock-trades/resolve/main/"
DATASET_ID = "austin-starks/congressional-stock-trades"
HOUSE_HOST = "disclosures-clerk.house.gov"
YEARS = (2014, 2015, 2018, 2021, 2024, 2026)
SAMPLES_PER_YEAR = 2
MAX_SNAPSHOT_BYTES = 2_000_000
MAX_PART_BYTES = 64_000_000
MAX_TOTAL_BYTES = 512_000_000
MAX_PDF_BYTES = 25_000_000
MAX_PARTS_PER_YEAR = 16
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
USER_AGENT = "CapitalObservatoryPrivateLocalResearch/1.0 (+)"


class VerificationError(RuntimeError):
    """Safe-to-display failure that contains no upstream response body."""


def _allowed_host_url(url: str, host: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    actual_host = (parsed.hostname or "").lower()
    host_allowed = (
        actual_host == "huggingface.co"
        or actual_host.endswith(".huggingface.co")
        or actual_host == "hf.co"
        or actual_host.endswith(".hf.co")
    ) if host == "huggingface" else (
        actual_host == host
        or (host == HOUSE_HOST and (actual_host == "house.gov" or actual_host.endswith(".house.gov")))
    )
    return (
        parsed.scheme == "https"
        and host_allowed
        and parsed.username is None
        and parsed.password is None
        and not parsed.fragment
    )


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, host: str) -> None:
        super().__init__()
        self.host = host

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not _allowed_host_url(newurl, self.host):
            redirect_host = urllib.parse.urlsplit(newurl).hostname or "unknown"
            redirect_parts = urllib.parse.urlsplit(newurl)
            raise VerificationError(
                f"A source redirect left the approved host family (host: {redirect_host}; "
                f"scheme: {redirect_parts.scheme}; fragment: {bool(redirect_parts.fragment)})."
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_limited(response: Any, limit: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            if int(declared) > limit:
                raise VerificationError("An upstream response exceeded its configured byte limit.")
        except ValueError as exc:
            raise VerificationError("An upstream response has an invalid content length.") from exc
    payload = response.read(limit + 1)
    if len(payload) > limit:
        raise VerificationError("An upstream response exceeded its configured byte limit.")
    return payload


def _open_bytes(url: str, host: str, limit: int, opener: Any | None = None) -> bytes:
    if not _allowed_host_url(url, host):
        raise VerificationError("A requested URL is outside the approved HTTPS host.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    client = opener or urllib.request.build_opener(SameHostRedirect(host))
    try:
        with client.open(request, timeout=60) as response:
            if not _allowed_host_url(response.geturl(), host):
                raise VerificationError("An upstream response resolved outside the approved host.")
            return _read_limited(response, limit)
    except VerificationError:
        raise
    except Exception as exc:
        raise VerificationError("A bounded source request failed; no response body was logged.") from exc


def _snapshot_parts(snapshot: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if snapshot.get("dataset") != DATASET_ID or snapshot.get("schemaVersion") != 2:
        raise VerificationError("The response is not the expected versioned R04 snapshot.")
    generated = snapshot.get("generatedAt")
    if not isinstance(generated, str):
        raise VerificationError("The R04 snapshot has no generation timestamp.")
    try:
        datetime.fromisoformat(generated.replace("Z", "+00:00"))
    except ValueError as exc:
        raise VerificationError("The R04 snapshot generation timestamp is invalid.") from exc
    table = snapshot.get("tables", {}).get("political_filings")
    manifests = table.get("manifests") if isinstance(table, dict) else None
    if not isinstance(manifests, list):
        raise VerificationError("The R04 snapshot has no filing partitions.")
    selected: list[dict[str, Any]] = []
    seen_years: set[int] = set()
    total_bytes = 0
    for year_manifest in manifests:
        if not isinstance(year_manifest, dict) or type(year_manifest.get("year")) is not int:
            raise VerificationError("The R04 snapshot has a malformed annual partition.")
        year = year_manifest["year"]
        if year in seen_years:
            raise VerificationError("The R04 snapshot repeats an annual partition.")
        seen_years.add(year)
        if year not in YEARS:
            continue
        files = year_manifest.get("files")
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_PARTS_PER_YEAR:
            raise VerificationError("A selected R04 year has an invalid shard list.")
        valid_files = []
        for entry in files:
            path_text = entry.get("publicPath") if isinstance(entry, dict) else None
            path = PurePosixPath(path_text) if isinstance(path_text, str) else None
            size = entry.get("size") if isinstance(entry, dict) else None
            digest = entry.get("sha256") if isinstance(entry, dict) else None
            if (
                path is None
                or path.is_absolute()
                or ".." in path.parts
                or path.parts[:2] != ("data", "political_filings")
                or len(path.parts) != 3
                or path.suffix != ".parquet"
                or not path.name.startswith(f"{year}-")
                or type(size) is not int
                or not 1 <= size <= MAX_PART_BYTES
                or not isinstance(digest, str)
                or not SHA256_RE.fullmatch(digest)
            ):
                raise VerificationError("A selected R04 shard failed path, size, or hash validation.")
            total_bytes += size
            valid_files.append({"publicPath": path_text, "size": size, "sha256": digest})
        selected.append({"year": year, "files": valid_files})
    if total_bytes > MAX_TOTAL_BYTES:
        raise VerificationError("The selected R04 shards exceed the in-memory byte budget.")
    return generated, selected


def _house_record_candidates(shards: list[dict[str, Any]], opener: Any | None) -> dict[int, list[dict[str, str]]]:
    candidates: dict[int, list[dict[str, str]]] = {year: [] for year in YEARS}
    for year_shards in shards:
        year = year_shards["year"]
        for part in year_shards["files"]:
            url = urllib.parse.urljoin(BASE_URL, urllib.parse.quote(part["publicPath"], safe="/"))
            payload = _open_bytes(url, "huggingface", min(part["size"], MAX_PART_BYTES), opener)
            if len(payload) != part["size"] or hashlib.sha256(payload).hexdigest() != part["sha256"]:
                raise VerificationError("An R04 shard failed its published size or SHA-256 check.")
            try:
                table = pq.read_table(
                    pa.BufferReader(payload),
                    columns=["chamber", "docId", "filingDate", "sourceUrl", "rawSha256"],
                )
            except Exception as exc:
                raise VerificationError("An R04 filing shard failed schema or Parquet validation.") from exc
            rows = zip(
                table.column("chamber").to_pylist(),
                table.column("docId").to_pylist(),
                table.column("filingDate").to_pylist(),
                table.column("sourceUrl").to_pylist(),
                table.column("rawSha256").to_pylist(),
                strict=True,
            )
            for chamber, doc_id, filing_date, source_url, raw_hash in rows:
                if not isinstance(chamber, str) or chamber.casefold() != "house":
                    continue
                if not isinstance(filing_date, (datetime,)) and not hasattr(filing_date, "year"):
                    continue
                if filing_date.year != year:
                    continue
                if not isinstance(doc_id, str) or not doc_id or len(doc_id) > 64:
                    continue
                if not isinstance(raw_hash, str) or not SHA256_RE.fullmatch(raw_hash):
                    continue
                if not isinstance(source_url, str) or not _allowed_host_url(source_url, HOUSE_HOST):
                    continue
                parts = urllib.parse.urlsplit(source_url)
                path = PurePosixPath(parts.path)
                if (
                    len(path.parts) != 5
                    or path.parts[1:4] != ("public_disc", "ptr-pdfs", str(year))
                ):
                    continue
                # Only the final official path component is read for comparison;
                # it must be exactly the filing ID plus the PDF extension.
                file_name = path.name
                if file_name != f"{doc_id}.pdf":
                    continue
                candidates[year].append({"sourceUrl": source_url, "rawSha256": raw_hash, "docId": doc_id})
            del rows, table, payload
    for year, entries in candidates.items():
        entries.sort(key=lambda item: hashlib.sha256(item["docId"].encode("utf-8")).digest())
        candidates[year] = entries[:SAMPLES_PER_YEAR]
    return candidates


def verify_official_sample(snapshot: dict[str, Any], opener: Any | None = None) -> dict[str, Any]:
    generated, shards = _snapshot_parts(snapshot)
    snapshot_raw = json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    candidates = _house_record_candidates(shards, opener)
    result_by_year = []
    total_selected = 0
    total_matches = 0
    total_mismatches = 0
    total_failures = 0
    for year in YEARS:
        verified = 0
        mismatch = 0
        failed = 0
        for candidate in candidates[year]:
            total_selected += 1
            try:
                pdf = _open_bytes(candidate["sourceUrl"], HOUSE_HOST, MAX_PDF_BYTES, opener)
                time.sleep(1.0)
                if not pdf.startswith(b"%PDF-"):
                    failed += 1
                    total_failures += 1
                elif hashlib.sha256(pdf).hexdigest() == candidate["rawSha256"]:
                    verified += 1
                    total_matches += 1
                else:
                    mismatch += 1
                    total_mismatches += 1
            except VerificationError:
                failed += 1
                total_failures += 1
                time.sleep(1.0)
        result_by_year.append({
            "year": year,
            "selected": len(candidates[year]),
            "officialBytesHashMatched": verified,
            "officialBytesHashMismatched": mismatch,
            "requestOrFormatFailed": failed,
            "status": "sample_verified" if verified == SAMPLES_PER_YEAR and not mismatch and not failed else (
                "review_required" if candidates[year] else "no_eligible_community_records"
            ),
        })
    return {
        "schemaVersion": "r04-house-original-hash-sample/v1",
        "privacyBoundary": "local_process; report bytes, filing identifiers, and person-level fields were not persisted",
        "dataClass": "aggregate_verification_counts_only",
        "communitySource": DATASET_ID,
        "communitySnapshotGeneratedAt": generated,
        "communitySnapshotSha256": hashlib.sha256(snapshot_raw).hexdigest(),
        "officialSource": "House Clerk original PTR PDF bytes at the R04 sourceUrl",
        "comparisonMeaning": "Checks byte-level source identity for this bounded sample only; does not validate extracted transactions or source completeness.",
        "samplePolicy": {"years": list(YEARS), "maximumPerYear": SAMPLES_PER_YEAR, "selection": "deterministic SHA-256 order of document IDs"},
        "totals": {
            "selected": total_selected,
            "officialBytesHashMatched": total_matches,
            "officialBytesHashMismatched": total_mismatches,
            "requestOrFormatFailed": total_failures,
            "reviewRequired": total_selected != len(YEARS) * SAMPLES_PER_YEAR or total_mismatches > 0 or total_failures > 0,
        },
        "years": result_by_year,
        "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def _report_path(path: Path) -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise VerificationError("LOCALAPPDATA is unavailable; no report was written.")
    root = Path(local_app_data).resolve(strict=True)
    resolved = path.resolve(strict=False)
    repo_root = Path(__file__).resolve().parents[1]
    if resolved == root or root not in resolved.parents or resolved == repo_root or repo_root in resolved.parents:
        raise VerificationError("The aggregate report must be under local application data and outside the repository.")
    if path.exists():
        raise VerificationError("The aggregate report already exists; choose a new filename.")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-path", type=Path, required=True)
    args = parser.parse_args()
    try:
        snapshot, _ = _fetch_snapshot()
        report = verify_official_sample(snapshot)
        output = _report_path(args.output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(json.dumps({"result": "written", "selected": report["totals"]["selected"], "path": str(output)}) + "\n")
        return 0
    except VerificationError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 2
    except Exception:
        sys.stderr.write("The local sample verification failed; no row-level output was written.\n")
        return 3


def _fetch_snapshot() -> tuple[dict[str, Any], bytes]:
    raw = _open_bytes(BASE_URL + "snapshot.json", "huggingface", MAX_SNAPSHOT_BYTES)
    try:
        snapshot = json.loads(raw)
    except Exception as exc:
        raise VerificationError("The R04 snapshot is not valid JSON.") from exc
    if not isinstance(snapshot, dict):
        raise VerificationError("The R04 snapshot root must be an object.")
    return snapshot, raw


if __name__ == "__main__":
    raise SystemExit(main())
