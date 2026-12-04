from datetime import datetime, timezone

import pytest

from observatory import trends


def test_issuer_key_prefers_cusip_then_name():
    assert trends.issuer_key({"cusip": "037833100", "nameOfIssuer": "APPLE"}) == "cusip:037833100"
    assert trends.issuer_key({"nameOfIssuer": "Apple Inc."}) == "name:APPLE INC"
    with pytest.raises(ValueError):
        trends.issuer_key({})


def test_snapshot_feature_reports_concentration():
    holdings = [
        {"key": "cusip:A", "label": "A", "value": 500.0, "shares": 5.0},
        {"key": "cusip:B", "label": "B", "value": 500.0, "shares": 5.0},
    ]
    feature = trends.snapshot_feature(holdings, top_n=2)
    assert feature["positions"] == 2
    assert feature["total_value"] == 1000.0
    assert feature["hhi"] == pytest.approx(0.5)
    assert feature["effective_n"] == pytest.approx(2.0)
    assert feature["top2_weight"] == pytest.approx(1.0)


def test_compare_snapshots_classifies_changes():
    previous = [
        {"key": "cusip:A", "label": "A", "value": 500.0, "shares": 5.0},
        {"key": "cusip:C", "label": "C", "value": 500.0, "shares": 5.0},
    ]
    current = [
        {"key": "cusip:A", "label": "A", "value": 600.0, "shares": 6.0},
        {"key": "cusip:B", "label": "B", "value": 400.0, "shares": 4.0},
    ]
    change = trends.compare_snapshots(previous, current)
    assert change["new_positions"] == ["cusip:B"]
    assert change["exited_positions"] == ["cusip:C"]
    assert change["increased"][0]["key"] == "cusip:A"
    assert change["increased"][0]["value_delta"] == pytest.approx(100.0)
    assert change["decreased"] == []


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, rows):
        self._rows = rows
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params):
        self.calls.append((query, params))
        return FakeResult(self._rows)


def _row(version_id, period_end, public_at, url, parsed):
    return (version_id, period_end, public_at, url, parsed)


def test_captured_series_dedupes_periods_and_orders_oldest_first(monkeypatch):
    rows = [
        _row(2, "2026-06-30", "2026-08-14", "u2", {"cusip": "A", "value": "600"}),
        _row(2, "2026-06-30", "2026-08-14", "u2", {"cusip": "B", "value": "400"}),
        _row(1, "2026-03-31", "2026-05-14", "u1", {"cusip": "A", "value": "500"}),
        _row(1, "2026-03-31", "2026-05-14", "u1", {"cusip": "C", "value": "500"}),
    ]
    monkeypatch.setattr(trends, "connect", lambda: FakeConnection(rows))
    snapshots = trends.captured_13f_series("1067983", max_filings=8)

    assert [snapshot["period_end_at"] for snapshot in snapshots] == ["2026-03-31", "2026-06-30"]
    assert snapshots[0]["original_url"] == "u1"
    assert len(snapshots[0]["holdings"]) == 2
    keys = {item["key"] for item in snapshots[1]["holdings"]}
    assert keys == {"cusip:A", "cusip:B"}


def test_manager_trend_computes_changes_between_periods(monkeypatch):
    rows = [
        _row(2, "2026-06-30", "2026-08-14", "u2", {"cusip": "A", "value": "600"}),
        _row(2, "2026-06-30", "2026-08-14", "u2", {"cusip": "B", "value": "400"}),
        _row(1, "2026-03-31", "2026-05-14", "u1", {"cusip": "A", "value": "500"}),
        _row(1, "2026-03-31", "2026-05-14", "u1", {"cusip": "C", "value": "500"}),
    ]
    monkeypatch.setattr(trends, "connect", lambda: FakeConnection(rows))
    report = trends.manager_trend("1067983")

    assert report["cik"] == "1067983"
    assert len(report["periods"]) == 2
    assert "change_vs_previous" not in report["periods"][0]
    change = report["periods"][1]["change_vs_previous"]
    assert change["new_positions"] == ["cusip:B"]
    assert change["exited_positions"] == ["cusip:C"]
    assert "not investment advice" in report["notice"].lower()


def test_captured_series_rejects_invalid_arguments():
    with pytest.raises(ValueError, match="cik"):
        trends.captured_13f_series("0")
    with pytest.raises(ValueError, match="max_filings"):
        trends.captured_13f_series("1067983", max_filings=0)
    with pytest.raises(ValueError, match="timezone"):
        trends.captured_13f_series("1067983", as_of=datetime(2026, 1, 1))
