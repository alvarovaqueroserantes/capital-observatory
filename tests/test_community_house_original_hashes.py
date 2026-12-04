from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "Verify-CommunityHouseOriginalHashes.py"
SPEC = importlib.util.spec_from_file_location("community_house_original_hashes", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class _Response(io.BytesIO):
    def __init__(self, payload: bytes, url: str) -> None:
        super().__init__(payload)
        self.headers = {}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def geturl(self) -> str:
        return self.url


class _FakeOpener:
    def __init__(self, responses: dict[str, bytes]) -> None:
        self.responses = responses
        self.requested: list[str] = []

    def open(self, request, timeout=0):
        url = request.full_url
        self.requested.append(url)
        if url not in self.responses:
            raise AssertionError("unexpected URL in synthetic fixture")
        return _Response(self.responses[url], url)


def _snapshot(*, source_url: str | None = None) -> tuple[dict, dict[str, bytes]]:
    pdf = b"%PDF-1.7\nsynthetic report bytes\n"
    official_url = source_url or "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/synthetic-doc.pdf"
    table = pa.Table.from_pylist([
        {
            "chamber": "house",
            "docId": "synthetic-doc",
            "filingDate": date(2026, 10, 1),
            "sourceUrl": official_url,
            "rawSha256": hashlib.sha256(pdf).hexdigest(),
        }
    ])
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    shard = buffer.getvalue()
    manifest = {
        "schemaVersion": 2,
        "dataset": "austin-starks/congressional-stock-trades",
        "generatedAt": "2026-10-03T21:49:43.687Z",
        "tables": {
            "political_filings": {
                "manifests": [{
                    "year": 2026,
                    "files": [{
                        "publicPath": "data/political_filings/2026-00000-of-00001.parquet",
                        "size": len(shard),
                        "sha256": hashlib.sha256(shard).hexdigest(),
                    }],
                }]
            }
        },
    }
    return manifest, {
        module.BASE_URL + "data/political_filings/2026-00000-of-00001.parquet": shard,
        official_url: pdf,
    }


def test_sample_checks_original_pdf_hash_and_persists_aggregate_only(monkeypatch) -> None:
    manifest, responses = _snapshot()
    opener = _FakeOpener(responses)
    monkeypatch.setattr(module.time, "sleep", lambda *_args: None)

    report = module.verify_official_sample(manifest, opener=opener)

    assert report["totals"]["selected"] == 1
    assert report["totals"]["officialBytesHashMatched"] == 1
    assert report["totals"]["officialBytesHashMismatched"] == 0
    assert report["totals"]["requestOrFormatFailed"] == 0
    assert report["totals"]["reviewRequired"] is True
    serialized = json.dumps(report)
    assert "synthetic-doc" not in serialized
    assert "synthetic report bytes" not in serialized


def test_nonofficial_document_url_is_not_requested(monkeypatch) -> None:
    manifest, responses = _snapshot(
        source_url="https://example.invalid/public_disc/ptr-pdfs/2026/synthetic-doc.pdf",
    )
    opener = _FakeOpener(responses)
    monkeypatch.setattr(module.time, "sleep", lambda *_args: None)

    report = module.verify_official_sample(manifest, opener=opener)

    assert report["totals"]["selected"] == 0
    assert report["totals"]["reviewRequired"] is True
    assert all("example.invalid" not in url for url in opener.requested)


def test_official_url_cannot_redirect_to_another_host() -> None:
    redirect = module.SameHostRedirect(module.HOUSE_HOST)
    with pytest.raises(module.VerificationError):
        redirect.redirect_request(None, None, 302, "redirect", {}, "https://example.invalid/document.pdf")
