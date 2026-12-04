import pytest

from observatory import digest
from observatory.commands import digest as digest_command


class FakeResult:
    def __init__(self, rows=(), row=None):
        self._rows = rows
        self._row = row

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self):
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        if "FROM source_registry" in query:
            return FakeResult(rows=[
                ("F01", "research", "sample_only", "2026-10-04T00:00:00Z", "13F evidence captured"),
                ("F02", "research", "ok", None, None),
                ("F03", "research", "failed", None, "index fetch failed"),
            ])
        if "FROM ingestion_run" in query:
            return FakeResult(rows=[("success", 3), ("failed", 1)])
        if "FROM document_version" in query:
            return FakeResult(row=(9,))
        return FakeResult()


def test_build_digest_reports_failures_explicitly(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(digest, "connect", lambda: conn)
    result = digest.build_digest(hours=24)

    assert result["window_hours"] == 24
    assert result["recent_runs"] == {"success": 3, "failed": 1}
    assert result["new_documents"] == 9
    # Only an actual failure status is a failure; research states are notices.
    assert {item["source_id"] for item in result["failures"]} == {"F03"}
    assert {item["source_id"] for item in result["notices"]} == {"F01"}
    assert "never zero activity" in result["scope"]


@pytest.mark.parametrize("hours", [0, 169, True, "24"])
def test_build_digest_rejects_invalid_window(hours):
    with pytest.raises(ValueError, match="hours"):
        digest.build_digest(hours=hours)


def test_digest_command_returns_digest(monkeypatch):
    monkeypatch.setattr(digest_command, "build_digest", lambda hours: {"window_hours": hours})

    class Args:
        hours = 48

    assert digest_command.run(Args(), parser=None) == {"window_hours": 48}


def test_server_exposes_a_read_only_digest_route():
    from pathlib import Path

    from observatory import server

    source = Path(server.__file__).read_text(encoding="utf-8")
    assert 'parsed.path == "/digest"' in source
    assert "build_digest()" in source
