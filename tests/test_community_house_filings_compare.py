from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "Compare-CommunityHouseFilings.py"
SPEC = importlib.util.spec_from_file_location("community_house_compare", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
community_house_compare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(community_house_compare)
BASE_URL = community_house_compare.BASE_URL
build_aggregate_report = community_house_compare.build_aggregate_report
run_comparison = community_house_compare.run_comparison


class _Response(io.BytesIO):
    def __init__(self, payload: bytes, url: str) -> None:
        super().__init__(payload)
        self.headers = {}
        self._url = url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def geturl(self) -> str:
        return self._url


class _FakeOpener:
    def __init__(self, responses: dict[str, bytes]) -> None:
        self.responses = responses

    def open(self, request, timeout=0):
        url = request.full_url
        if url not in self.responses:
            raise AssertionError("unexpected URL in synthetic fixture")
        return _Response(self.responses[url], url)


def _community_parquet() -> bytes:
    table = pa.Table.from_pylist(
        [
            {"chamber": "House", "docId": "synthetic-doc-a", "filingDate": date(2026, 1, 3)},
            {"chamber": "house", "docId": "synthetic-doc-b", "filingDate": date(2026, 1, 4)},
            {"chamber": "Senate", "docId": "synthetic-senate-doc", "filingDate": date(2026, 1, 5)},
        ]
    )
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()


def test_exact_document_identity_comparison_emits_aggregate_counts_only() -> None:
    shard = _community_parquet()
    digest = hashlib.sha256(shard).hexdigest()
    snapshot = {
        "schemaVersion": 2,
        "dataset": "austin-starks/congressional-stock-trades",
        "generatedAt": "2026-10-03T21:49:43.687Z",
        "tables": {
            "political_filings": {
                "manifests": [
                    {
                        "year": 2026,
                        "files": [
                            {
                                "publicPath": "data/political_filings/2026-00000-of-00001.parquet",
                                "size": len(shard),
                                "sha256": digest,
                            }
                        ],
                    }
                ]
            }
        },
    }
    snapshot_bytes = json.dumps(snapshot, separators=(",", ":")).encode()
    shard_url = BASE_URL + "data/political_filings/2026-00000-of-00001.parquet"
    opener = _FakeOpener({BASE_URL + "snapshot.json": snapshot_bytes, shard_url: shard})
    official_input = {
        "schemaVersion": "house-ptr-index-identifiers/v1",
        "observedAt": "2026-10-04T10:00:00Z",
        "years": [
            {"year": 2026, "status": "index_read", "documentIds": ["synthetic-doc-a", "official-only"]},
            {"year": 2025, "status": "error", "documentIds": []},
        ],
    }

    report = run_comparison(official_input, opener=opener)

    year_2026 = next(item for item in report["years"] if item["year"] == 2026)
    assert year_2026["officialDocumentCount"] == 2
    assert year_2026["communityDocumentCount"] == 2
    assert year_2026["exactIdMatches"] == 1
    assert year_2026["officialOnlyCount"] == 1
    assert year_2026["communityOnlyCount"] == 1
    year_2025 = next(item for item in report["years"] if item["year"] == 2025)
    assert year_2025["officialStatus"] == "error"
    assert year_2025["exactIdMatches"] is None
    serialized = json.dumps(report)
    assert "synthetic-doc-a" not in serialized
    assert "official-only" not in serialized
    assert "synthetic-senate-doc" not in serialized
    assert report["timeAlignment"].startswith("not_proven")
    assert report["communitySnapshotSha256"] == hashlib.sha256(snapshot_bytes).hexdigest()


def test_missing_community_year_is_not_reported_as_zero_or_as_coverage() -> None:
    report = build_aggregate_report(
        official_ids={2011: {"synthetic-official"}},
        official_statuses={2011: "index_read"},
        community_ids={},
        quality={"rows_missing_doc_id": 0, "rows_missing_filing_date": 0, "rows_with_partition_year_mismatch": 0},
        official_observed_at="2026-10-04T10:00:00Z",
        community_generated_at="2026-10-03T21:49:43.687Z",
        snapshot_sha256="0" * 64,
    )
    item = report["years"][0]
    assert item["status"] == "not_comparable_or_not_observed"
    assert item["communityDocumentCount"] is None
    assert "not a coverage claim or official evidence" in report["comparisonMeaning"]


def test_global_identity_join_surfaces_cross_year_partition_drift() -> None:
    report = build_aggregate_report(
        official_ids={2015: {"same-doc", "official-only"}},
        official_statuses={2015: "index_read"},
        community_ids={2014: {"same-doc", "community-only"}},
        quality={"rows_missing_doc_id": 0, "rows_missing_filing_date": 0, "rows_with_partition_year_mismatch": 0},
        official_observed_at="2026-10-04T10:00:00Z",
        community_generated_at="2026-10-03T21:49:43.687Z",
        snapshot_sha256="0" * 64,
    )

    totals = report["allObservedYearIdentityTotals"]
    assert totals["exactIdMatchesAcrossAnyYear"] == 1
    assert totals["sameYearExactIdMatches"] == 0
    assert totals["crossYearOnlyExactIdMatches"] == 1
    assert totals["officialOnlyIds"] == 1
    assert totals["communityOnlyIds"] == 1
