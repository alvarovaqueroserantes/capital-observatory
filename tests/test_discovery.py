from pathlib import Path
from urllib.error import HTTPError

import pytest

from observatory import discovery
from observatory.commands import discovery as discovery_command


def _migration_sql() -> str:
    migrations = Path(discovery.__file__).parent / "migrations"
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(migrations.glob("*.sql")))


def test_discovery_migration_registers_lead_table_and_f32():
    sql = _migration_sql()
    assert "CREATE TABLE IF NOT EXISTS discovery_lead" in sql
    assert "'F32'" in sql


def test_parse_hn_hit_keeps_source_link_and_hash():
    lead = discovery.parse_hn_hit(
        {
            "objectID": "123",
            "title": "Inside Berkshire's latest 13F",
            "url": "https://example.com/a",
            "story_text": "  discussion  ",
            "created_at": "2026-10-01T10:00:00Z",
            "points": 42,
            "num_comments": 7,
            "author": "someone",
        }
    )
    assert lead["source_id"] == "HN"
    assert lead["native_id"] == "123"
    assert lead["url"] == "https://example.com/a"
    assert lead["snippet"] == "discussion"
    assert len(lead["content_sha256"]) == 64
    assert lead["metadata"]["points"] == 42


def test_parse_hn_hit_uses_permalink_without_url():
    lead = discovery.parse_hn_hit({"objectID": "9", "title": "T"})
    assert lead["url"] == "https://news.ycombinator.com/item?id=9"


def test_parse_gdelt_and_valuepickr():
    gdelt = discovery.parse_gdelt_article(
        {"url": "https://news.example/x", "title": "Capital flows", "seendate": "20261001T120000Z"}
    )
    assert gdelt["source_id"] == "GDELT"
    assert gdelt["url"] == "https://news.example/x"
    assert gdelt["occurred_at"] == "20261001T120000Z"

    vp = discovery.parse_valuepickr_topic({"id": 55, "title": "Tracking institutions", "slug": "tracking"})
    assert vp["source_id"] == "VALUEPICKR"
    assert vp["url"] == "https://forum.valuepickr.com/t/tracking/55"


def test_collectors_use_injected_fetch():
    hn = discovery.collect_hn("berkshire", limit=5, fetch=lambda url, params: {"hits": [
        {"objectID": "1", "title": "A"}, {"objectID": "2", "title": "B"},
    ]})
    assert [lead["native_id"] for lead in hn] == ["1", "2"]

    gdelt = discovery.collect_gdelt("flows", limit=5, fetch=lambda url, params: {"articles": [
        {"url": "https://n/x", "title": "T"},
    ]})
    assert gdelt[0]["source_id"] == "GDELT"

    vp = discovery.collect_valuepickr(limit=5, fetch=lambda url: {"topic_list": {"topics": [
        {"id": 1, "title": "T", "slug": "s"},
    ]}})
    assert vp[0]["source_id"] == "VALUEPICKR"


class FakeResult:
    def __init__(self, rowcount):
        self.rowcount = rowcount


class FakeConnection:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))
        return FakeResult(self.rowcount)


def test_store_leads_inserts_idempotently():
    leads = discovery.collect_hn("q", limit=2, fetch=lambda url, params: {"hits": [
        {"objectID": "1", "title": "A"}, {"objectID": "2", "title": "B"},
    ]})
    conn = FakeConnection(rowcount=1)
    assert discovery.store_leads(leads, conn=conn) == 2
    assert len(conn.executed) == 2
    assert "INSERT INTO discovery_lead" in conn.executed[0][0]

    assert discovery.store_leads(leads, conn=FakeConnection(rowcount=0)) == 0


def test_http_json_retries_on_429_then_succeeds(monkeypatch):
    calls = {"n": 0}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size):
            return b'{"ok": true}'

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise HTTPError(request.full_url, 429, "Too Many Requests", {}, None)
        return FakeResponse()

    monkeypatch.setattr(discovery.urllib.request, "urlopen", fake_urlopen)
    slept = []
    result = discovery._http_json("http://x", {"q": "1"}, sleep=slept.append)
    assert result == {"ok": True}
    assert calls["n"] == 2
    assert slept


def test_http_json_raises_a_clear_error_on_persistent_429(monkeypatch):
    def fake_urlopen(request, timeout):
        raise HTTPError(request.full_url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(discovery.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(discovery.DiscoveryError, match="HTTP 429"):
        discovery._http_json("http://x", None, sleep=lambda _seconds: None)


def test_discovery_refresh_loops_and_surfaces_errors(monkeypatch):
    leads = [{"source_id": "HN", "native_id": "1", "url": "u", "title": "t"}]
    monkeypatch.setattr(discovery, "collect_hn", lambda query, limit: leads)

    def boom(limit):
        raise discovery.DiscoveryError("discovery source returned HTTP 429")

    monkeypatch.setattr(discovery, "collect_valuepickr", boom)
    stored = []
    monkeypatch.setattr(discovery, "store_leads", lambda ls: stored.extend(ls) or len(ls))

    class Args:
        command = "discovery-refresh"
        query = "13F"
        sources = "hn,valuepickr"
        limit = 5

    result = discovery_command.run(Args(), parser=None)
    assert result["results"]["hn"] == {"status": "ok", "collected": 1, "stored": 1}
    assert result["results"]["valuepickr"]["status"] == "error"
    assert result["stored"] == 1
    assert stored == leads


def test_command_reports_a_discovery_error_explicitly(monkeypatch):
    def boom(_query, _limit):
        raise discovery.DiscoveryError("discovery source returned HTTP 429")

    monkeypatch.setattr(discovery, "collect_hn", boom)

    class Args:
        source = "hn"
        query = "q"
        limit = 5
        execute = False

    result = discovery_command.run(Args(), parser=None)
    assert result["status"] == "error"
    assert "HTTP 429" in result["error"]


def test_command_previews_by_default_and_stores_on_execute(monkeypatch):
    lead = {"source_id": "HN", "native_id": "1", "url": "u", "title": "t"}
    monkeypatch.setattr(discovery, "collect_hn", lambda query, limit: [lead])
    stored = []
    monkeypatch.setattr(discovery, "store_leads", lambda leads: stored.extend(leads) or len(leads))

    class PreviewArgs:
        source = "hn"
        query = "q"
        limit = 5
        execute = False

    preview = discovery_command.run(PreviewArgs(), parser=None)
    assert preview["status"] == "preview"
    assert stored == []

    class ExecuteArgs(PreviewArgs):
        execute = True

    executed = discovery_command.run(ExecuteArgs(), parser=None)
    assert executed["status"] == "stored"
    assert executed["stored"] == 1
    assert stored == [lead]
