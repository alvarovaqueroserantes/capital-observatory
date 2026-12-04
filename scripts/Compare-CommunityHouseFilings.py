"""Compare aggregate House PTR identities against the published R04 snapshot.

Only the minimum Parquet columns needed for an exact document-ID comparison are
read. Filing identifiers and source rows remain in process memory and are never
printed or written. The output is aggregate metadata only.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any


BASE_URL = "https://huggingface.co/datasets/austin-starks/congressional-stock-trades/resolve/main/"
DATASET_ID = "austin-starks/congressional-stock-trades"
MAX_SNAPSHOT_BYTES = 2_000_000
MAX_PART_BYTES = 64_000_000
MAX_TOTAL_BYTES = 512_000_000
MAX_PARTS_PER_YEAR = 16
USER_AGENT = "CapitalObservatoryPrivateLocalResearch/1.0 (+)"
REQUIRED_COLUMNS = {"chamber", "docId", "filingDate"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ComparisonError(RuntimeError):
    """A safe-to-display comparison failure with no upstream response body."""


def _allowed_hf_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host == "huggingface.co"
        or host.endswith(".huggingface.co")
        or host == "hf.co"
        or host.endswith(".hf.co")
    ) and not parsed.username and not parsed.password


class BoundedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not _allowed_hf_url(newurl):
            raise ComparisonError("The community snapshot redirected outside the approved HTTPS host family.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_limited(response: Any, maximum_bytes: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            if int(declared) > maximum_bytes:
                raise ComparisonError("The source response exceeded its configured byte limit.")
        except ValueError as exc:
            raise ComparisonError("The source returned an invalid content length.") from exc
    payload = response.read(maximum_bytes + 1)
    if len(payload) > maximum_bytes:
        raise ComparisonError("The source response exceeded its configured byte limit.")
    return payload


def fetch_json(url: str, maximum_bytes: int, opener: Any | None = None) -> tuple[dict[str, Any], bytes]:
    if not _allowed_hf_url(url):
        raise ComparisonError("A requested metadata URL is outside the approved HTTPS host family.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    client = opener or urllib.request.build_opener(BoundedRedirect())
    try:
        with client.open(request, timeout=45) as response:
            if not _allowed_hf_url(response.geturl()):
                raise ComparisonError("The metadata response resolved outside the approved HTTPS host family.")
            raw = _read_limited(response, maximum_bytes)
    except ComparisonError:
        raise
    except Exception as exc:
        raise ComparisonError("The community metadata request failed; no source body was logged.") from exc
    try:
        value = json.loads(raw)
    except Exception as exc:
        raise ComparisonError("The community metadata is not valid JSON.") from exc
    if not isinstance(value, dict):
        raise ComparisonError("The community metadata root must be an object.")
    return value, raw


def _read_hf_bytes(url: str, expected_size: int, maximum_bytes: int, opener: Any | None = None) -> bytes:
    if not _allowed_hf_url(url) or expected_size < 1 or expected_size > maximum_bytes:
        raise ComparisonError("A community shard failed its URL or size preflight.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"})
    client = opener or urllib.request.build_opener(BoundedRedirect())
    try:
        with client.open(request, timeout=90) as response:
            if not _allowed_hf_url(response.geturl()):
                raise ComparisonError("A community shard resolved outside the approved HTTPS host family.")
            payload = _read_limited(response, min(expected_size, maximum_bytes))
    except ComparisonError:
        raise
    except Exception as exc:
        raise ComparisonError("A community shard request failed; no source body was logged.") from exc
    if len(payload) != expected_size:
        raise ComparisonError("A community shard byte count did not match the published snapshot manifest.")
    return payload


def _validate_snapshot(manifest: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if manifest.get("dataset") != DATASET_ID or manifest.get("schemaVersion") != 2:
        raise ComparisonError("The response is not the expected versioned R04 community snapshot.")
    generated_at = manifest.get("generatedAt")
    if not isinstance(generated_at, str):
        raise ComparisonError("The community snapshot has no generatedAt timestamp.")
    try:
        datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ComparisonError("The community snapshot timestamp is invalid.") from exc
    tables = manifest.get("tables")
    table = tables.get("political_filings") if isinstance(tables, dict) else None
    if not isinstance(table, dict):
        raise ComparisonError("The snapshot does not publish its political_filings table manifest.")
    manifests = table.get("manifests")
    if not isinstance(manifests, list) or not manifests:
        raise ComparisonError("The snapshot has no political_filings partitions.")
    by_year: dict[int, dict[str, Any]] = {}
    total_bytes = 0
    for entry in manifests:
        if not isinstance(entry, dict) or type(entry.get("year")) is not int:
            raise ComparisonError("A community partition manifest has an invalid year entry.")
        year = entry["year"]
        if not 1900 <= year <= 2200 or year in by_year:
            raise ComparisonError("The community snapshot repeats or misstates a partition year.")
        files = entry.get("files")
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_PARTS_PER_YEAR:
            raise ComparisonError("A community annual partition has an unsupported file count.")
        normalized_files = []
        for file_entry in files:
            if not isinstance(file_entry, dict):
                raise ComparisonError("A community shard manifest is invalid.")
            public_path = file_entry.get("publicPath")
            size = file_entry.get("size")
            digest = file_entry.get("sha256")
            path = PurePosixPath(public_path) if isinstance(public_path, str) else None
            if (
                path is None
                or path.is_absolute()
                or ".." in path.parts
                or path.suffix != ".parquet"
                or len(path.parts) != 3
                or path.parts[0] != "data"
                or path.parts[1] != "political_filings"
                or not path.name.startswith(f"{year}-")
                or type(size) is not int
                or not 1 <= size <= MAX_PART_BYTES
                or not isinstance(digest, str)
                or not SHA256_RE.fullmatch(digest)
            ):
                raise ComparisonError("A community shard failed path, hash, or size validation.")
            total_bytes += size
            normalized_files.append({"publicPath": public_path, "size": size, "sha256": digest})
        by_year[year] = {"year": year, "files": normalized_files}
    if total_bytes > MAX_TOTAL_BYTES:
        raise ComparisonError("The complete community snapshot exceeds the configured in-memory byte budget.")
    return generated_at, [by_year[year] for year in sorted(by_year)]


def aggregate_community_house_filings(manifests: list[dict[str, Any]], opener: Any | None = None) -> tuple[dict[int, set[str]], dict[str, int]]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ComparisonError("Install the optional pyarrow dependency to inspect the local snapshot in memory.") from exc

    community_ids: dict[int, set[str]] = {}
    quality = {"rows_missing_doc_id": 0, "rows_missing_filing_date": 0, "rows_with_partition_year_mismatch": 0}
    for year_manifest in manifests:
        year = year_manifest["year"]
        ids = community_ids.setdefault(year, set())
        for file_entry in year_manifest["files"]:
            url = urllib.parse.urljoin(BASE_URL, urllib.parse.quote(file_entry["publicPath"], safe="/"))
            payload = _read_hf_bytes(url, file_entry["size"], MAX_PART_BYTES, opener)
            if hashlib.sha256(payload).hexdigest() != file_entry["sha256"]:
                raise ComparisonError("A community shard failed its published SHA-256 check.")
            try:
                parquet = pq.read_table(pa.BufferReader(payload), columns=["chamber", "docId", "filingDate"])
            except Exception as exc:
                raise ComparisonError("A community shard failed schema or Parquet validation.") from exc
            if not REQUIRED_COLUMNS.issubset(set(parquet.schema.names)):
                raise ComparisonError("A community shard does not have the required filing identity columns.")
            # These are the only source columns read. Names, amounts, assets,
            # row text, and extraction outputs are deliberately not requested.
            chamber_values = parquet.column("chamber").to_pylist()
            document_values = parquet.column("docId").to_pylist()
            date_values = parquet.column("filingDate").to_pylist()
            for chamber, document_id, filing_date in zip(chamber_values, document_values, date_values, strict=True):
                if not isinstance(chamber, str) or chamber.strip().casefold() != "house":
                    continue
                if not isinstance(document_id, str) or not document_id.strip():
                    quality["rows_missing_doc_id"] += 1
                    continue
                if filing_date is None:
                    quality["rows_missing_filing_date"] += 1
                    continue
                if filing_date.year != year:
                    quality["rows_with_partition_year_mismatch"] += 1
                    continue
                ids.add(document_id.strip())
            del parquet, chamber_values, document_values, date_values, payload
    return community_ids, quality


def _normalize_official_input(value: Any) -> tuple[str, dict[int, set[str]], dict[int, str]]:
    if not isinstance(value, dict) or value.get("schemaVersion") != "house-ptr-index-identifiers/v1":
        raise ComparisonError("The local official-index handoff has an unsupported schema.")
    observed_at = value.get("observedAt")
    if not isinstance(observed_at, str):
        raise ComparisonError("The official-index handoff has no observation timestamp.")
    try:
        datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ComparisonError("The official-index observation timestamp is invalid.") from exc
    years = value.get("years")
    if not isinstance(years, list) or len(years) > 100:
        raise ComparisonError("The official-index handoff has an invalid year list.")
    ids_by_year: dict[int, set[str]] = {}
    statuses: dict[int, str] = {}
    for entry in years:
        if not isinstance(entry, dict) or type(entry.get("year")) is not int:
            raise ComparisonError("The official-index handoff contains an invalid year entry.")
        year = entry["year"]
        if year in statuses:
            raise ComparisonError("The official-index handoff repeats a year.")
        status = entry.get("status")
        if status == "index_read":
            document_ids = entry.get("documentIds")
            if not isinstance(document_ids, list) or len(document_ids) > 100_000:
                raise ComparisonError("An observed official index has an unsupported identifier count.")
            if any(not isinstance(document_id, str) or not document_id or len(document_id) > 64 for document_id in document_ids):
                raise ComparisonError("An official index contains an invalid document identifier.")
            ids_by_year[year] = set(document_ids)
        elif status in {"error", "not_observed"}:
            if entry.get("documentIds") not in (None, []):
                raise ComparisonError("An unobserved official index may not provide identifiers.")
        else:
            raise ComparisonError("An official-index year has an unsupported status.")
        statuses[year] = status
    return observed_at, ids_by_year, statuses


def build_aggregate_report(
    official_ids: dict[int, set[str]],
    official_statuses: dict[int, str],
    community_ids: dict[int, set[str]],
    quality: dict[str, int],
    *,
    official_observed_at: str,
    community_generated_at: str,
    snapshot_sha256: str,
) -> dict[str, Any]:
    output_years = []
    same_year_matched_ids: set[str] = set()
    for year in sorted(set(official_statuses) | set(community_ids)):
        official = official_ids.get(year)
        community = community_ids.get(year)
        official_status = official_statuses.get(year, "not_observed")
        if official is None or community is None or official_status != "index_read":
            output_years.append({
                "year": year,
                "status": "not_comparable_or_not_observed",
                "officialStatus": official_status,
                "officialDocumentCount": None if official is None else len(official),
                "communityDocumentCount": None if community is None else len(community),
                "exactIdMatches": None,
                "officialOnlyCount": None,
                "communityOnlyCount": None,
            })
            continue
        common = official & community
        same_year_matched_ids.update(common)
        output_years.append({
            "year": year,
            "status": "aggregate_exact_document_id_comparison",
            "officialStatus": "index_read",
            "officialDocumentCount": len(official),
            "communityDocumentCount": len(community),
            "exactIdMatches": len(common),
            "officialOnlyCount": len(official - community),
            "communityOnlyCount": len(community - official),
        })

    comparable_years = [item for item in output_years if item["status"] == "aggregate_exact_document_id_comparison"]
    totals = {
        key: sum(item[field] for item in comparable_years)
        for key, field in (
            ("officialDocumentCount", "officialDocumentCount"),
            ("communityDocumentCount", "communityDocumentCount"),
            ("exactIdMatches", "exactIdMatches"),
            ("officialOnlyCount", "officialOnlyCount"),
            ("communityOnlyCount", "communityOnlyCount"),
        )
    }
    all_official_ids: set[str] = set()
    for year, status in official_statuses.items():
        if status == "index_read":
            all_official_ids.update(official_ids.get(year, set()))
    all_community_ids: set[str] = set().union(*community_ids.values()) if community_ids else set()
    all_matches = all_official_ids & all_community_ids
    return {
        "schemaVersion": "community-house-comparison/v1",
        "privacyBoundary": "local_process; no row values or filing identifiers persisted",
        "dataClass": "aggregate_document_counts_only",
        "officialSource": "House Clerk annual financial-disclosure XML index, PTR (P) entries only",
        "officialSourceScope": "This compares against entries exposed by the annual XML indexes; it does not test separate direct-PDF paths or prove a complete House PTR catalog.",
        "communitySource": DATASET_ID,
        "communityTable": "political_filings",
        "communitySnapshotGeneratedAt": community_generated_at,
        "communitySnapshotSha256": snapshot_sha256,
        "officialIndicesObservedAt": official_observed_at,
        "timeAlignment": "not_proven; community snapshot and official index capture times differ",
        "comparisonMeaning": (
            "Exact document-ID set overlap and count differences against the stated annual-index scope; "
            "an unmatched community ID means only that it was not listed in that observed annual index. "
            "This is not a coverage claim or official evidence. Quality-flagged rows are excluded and may make the aggregate incomplete."
        ),
        "qualityCounts": quality,
        "qualityReviewRequired": any(quality.values()),
        "comparableYearTotals": totals,
        "allObservedYearIdentityTotals": {
            "officialDocumentIds": len(all_official_ids),
            "communityDocumentIds": len(all_community_ids),
            "exactIdMatchesAcrossAnyYear": len(all_matches),
            "sameYearExactIdMatches": len(same_year_matched_ids),
            "crossYearOnlyExactIdMatches": len(all_matches - same_year_matched_ids),
            "officialOnlyIds": len(all_official_ids - all_community_ids),
            "communityOnlyIds": len(all_community_ids - all_official_ids),
        },
        "years": output_years,
    }


def run_comparison(official_input: dict[str, Any], opener: Any | None = None) -> dict[str, Any]:
    official_observed_at, official_ids, official_statuses = _normalize_official_input(official_input)
    manifest, raw_snapshot = fetch_json(BASE_URL + "snapshot.json", MAX_SNAPSHOT_BYTES, opener)
    snapshot_sha256 = hashlib.sha256(raw_snapshot).hexdigest()
    community_generated_at, year_manifests = _validate_snapshot(manifest)
    community_ids, quality = aggregate_community_house_filings(year_manifests, opener)
    return build_aggregate_report(
        official_ids,
        official_statuses,
        community_ids,
        quality,
        official_observed_at=official_observed_at,
        community_generated_at=community_generated_at,
        snapshot_sha256=snapshot_sha256,
    )


def _assert_output_path(path: Path) -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise ComparisonError("LOCALAPPDATA is unavailable; no report was written.")
    resolved = path.resolve(strict=False)
    root = Path(local_app_data).resolve(strict=True)
    if root not in resolved.parents or resolved == root:
        raise ComparisonError("The aggregate report must be written under the local application-data directory.")
    repo_root = Path(__file__).resolve().parents[1]
    if resolved == repo_root or repo_root in resolved.parents:
        raise ComparisonError("The aggregate report may not be written into the Git repository.")
    if path.exists():
        raise ComparisonError("The aggregate report already exists; choose a new filename.")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-path", required=True, type=Path)
    args = parser.parse_args()
    try:
        input_bytes = sys.stdin.buffer.read(8_000_001)
        if len(input_bytes) > 8_000_000:
            raise ComparisonError("The local official-index handoff exceeded its size limit.")
        official_input = json.loads(input_bytes)
        report = run_comparison(official_input)
        output_path = _assert_output_path(args.output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, separators=(",", ":")) + "\n", encoding="utf-8")
        sys.stdout.write(json.dumps({"result": "written", "years": len(report["years"]), "path": str(output_path)}) + "\n")
        return 0
    except ComparisonError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 2
    except Exception:
        sys.stderr.write("The local comparison failed; no row-level source output was written.\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
