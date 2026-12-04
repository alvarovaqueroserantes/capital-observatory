from datetime import datetime, timezone

import pytest

from observatory import cli
from observatory.cli import evidence_as_of


def test_evidence_as_of_requires_an_explicit_timezone():
    with pytest.raises(ValueError, match="include timezone"):
        evidence_as_of(datetime(2026, 8, 15, 4, 0, 0))


def test_evidence_as_of_query_is_hard_limited_to_sec_sources(monkeypatch):
    calls = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return self

        def fetchall(self):
            return []

    monkeypatch.setattr(cli, "connect", FakeConnection)

    result = cli.evidence_as_of(datetime(2026, 10, 4, tzinfo=timezone.utc))

    assert result == []
    assert len(calls) == 1
    assert "d.source_id IN ('F01','F02')" in calls[0][0]


def test_filing_evidence_query_and_empty_count_are_sec_only(monkeypatch):
    calls = []

    class FakeResult:
        def fetchall(self):
            return []

        def fetchone(self):
            return (0,)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return FakeResult()

    monkeypatch.setattr(cli, "connect", FakeConnection)

    result = cli.filing_evidence("0000919574-25-001652")

    assert result["total_observations"] == 0
    assert len(calls) == 2
    assert all("d.source_id IN ('F01','F02')" in query for query, _ in calls)


def test_source_health_derives_never_run_for_an_unchecked_source():
    assert cli._source_health("enabled", "ok", None, None) == "never_run"
    assert cli._source_health("enabled", "ok", "2026", "2026") == "ok"
    assert cli._source_health("enabled", "failed", "2026", None) == "failed"
    assert cli._source_health("research", "running", "2026", None) == "running"
    assert cli._source_health("research", "not_connected", None, None) == "never_run"
    assert cli._source_health("enabled", "unverified", "2026", None) == "unverified"
