from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "Check-PublicFilingsSnapshot.py"
SPEC = importlib.util.spec_from_file_location("public_filings_snapshot", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def _index() -> dict:
    return {
        "dataset_version": 2,
        "build_id": "synthetic-build",
        "generated_at": "2026-10-04T12:52:07Z",
        "item_total": 5,
        "txn_total": 3,
        "paper_total": 2,
        "page_count": 1,
        "ceiling_bytes": 1_048_576,
        "parts": [
            {
                "part": "2026-1",
                "year": 2026,
                "offset": 0,
                "rows": 5,
                "txn_offset": 0,
                "txn_rows": 3,
                "bytes": 512,
                "first_key": "house:synthetic-person:secret-first",
                "last_key": "senate:synthetic-person:secret-last",
            }
        ],
    }


def test_summarizes_index_without_emitting_part_keys() -> None:
    index = _index()
    raw = json.dumps(index).encode()

    report = module.summarize_index(index, raw)

    assert report["totals"]["items"] == 5
    assert report["totals"]["transactionRows"] == 3
    assert report["totals"]["paperItems"] == 2
    assert report["comparisonStatus"] == "not_comparable_to_House_PTR_document_index"
    serialized = json.dumps(report)
    assert "synthetic-person" not in serialized
    assert "secret-first" not in serialized
    assert "secret-last" not in serialized


def test_rejects_noncontiguous_parts_and_inconsistent_totals() -> None:
    index = _index()
    index["parts"].append({
        "part": "2025-1",
        "year": 2025,
        "offset": 6,
        "rows": 1,
        "txn_offset": 3,
        "txn_rows": 1,
        "bytes": 100,
        "first_key": "synthetic-first",
        "last_key": "synthetic-last",
    })
    with pytest.raises(module.SnapshotError):
        module.summarize_index(index, b"synthetic")

    index = _index()
    index["paper_total"] = 1
    with pytest.raises(module.SnapshotError):
        module.summarize_index(index, b"synthetic")
