import re

import pytest

from observatory import dedup, entity_link, retrieval


class FakeResult:
    def __init__(self, rows=(), rowcount=0):
        self._rows = rows
        self.rowcount = rowcount

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return None


class FakeConnection:
    def __init__(self, handler):
        self._handler = handler
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        return self._handler(query, params)


# --- dedup ---

def test_simhash_and_hamming():
    first = dedup.simhash("Tesla reports record deliveries this quarter")
    assert first == dedup.simhash("Tesla reports record deliveries this quarter")
    assert dedup.hamming(first, first) == 0
    other = dedup.simhash("Completely unrelated commodity market news")
    assert dedup.hamming(first, other) > 0


def test_cluster_groups_near_duplicates_by_origin():
    leads = [
        {"lead_id": 1, "text": "Tesla reports record deliveries"},
        {"lead_id": 2, "text": "Tesla reports record deliveries"},
        {"lead_id": 3, "text": "Unrelated commodity market news"},
    ]
    assignments = dedup.cluster(leads, threshold=4)
    assert assignments[0]["is_origin"] is True
    assert assignments[1]["is_origin"] is False
    assert assignments[1]["cluster_id"] == 1
    assert assignments[2]["cluster_id"] == 3


def test_cluster_gives_empty_text_its_own_cluster():
    assignments = dedup.cluster([{"lead_id": 1, "text": ""}, {"lead_id": 2, "text": ""}])
    assert assignments[0]["cluster_id"] == 1
    assert assignments[1]["cluster_id"] == 2


def test_cluster_leads_executes_updates(monkeypatch):
    def handler(query, params):
        if query.strip().startswith("SELECT"):
            return FakeResult(rows=[(1, "Tesla deliveries", ""), (2, "Tesla deliveries", "")])
        return FakeResult(rowcount=1)

    conn = FakeConnection(handler)
    monkeypatch.setattr(dedup, "connect", lambda: conn)
    result = dedup.cluster_leads(execute=True, threshold=4)
    assert result["leads"] == 2
    assert result["independent_origins"] == 1
    assert any("UPDATE discovery_lead" in query for query, _ in conn.executed)


def test_cluster_leads_validates_limit():
    with pytest.raises(ValueError, match="limit"):
        dedup.cluster_leads(limit=0)


# --- entity linking ---

def test_find_matches_name_and_identifier():
    aliases = [
        {"entity_id": 10, "match_type": "name", "confidence": 0.6,
         "pattern": re.compile(r"\btesla\b", re.IGNORECASE)},
        {"entity_id": 11, "match_type": "identifier:CIK", "confidence": 1.0,
         "pattern": re.compile(r"\b1318605\b", re.IGNORECASE)},
    ]
    matches = entity_link.find_matches("Tesla Inc (CIK 1318605) files a notice", aliases)
    assert {match["entity_id"] for match in matches} == {10, 11}


def test_link_leads_executes(monkeypatch):
    aliases = [{"entity_id": 10, "match_type": "name", "confidence": 0.6,
                "pattern": re.compile(r"\btesla\b", re.IGNORECASE)}]
    monkeypatch.setattr(entity_link, "_load_aliases", lambda conn: aliases)

    def handler(query, params):
        if query.strip().startswith("SELECT lead_id, title, snippet"):
            return FakeResult(rows=[(5, "Tesla news", "body")])
        return FakeResult(rowcount=1)

    conn = FakeConnection(handler)
    monkeypatch.setattr(entity_link, "connect", lambda: conn)
    result = entity_link.link_leads(execute=True)
    assert result["leads_scanned"] == 1
    assert result["links"] == 1
    assert any("INSERT INTO discovery_lead_entity" in query for query, _ in conn.executed)


def test_link_leads_validates_limit():
    with pytest.raises(entity_link.EntityLinkError, match="limit"):
        entity_link.link_leads(limit=0)


# --- lead search ---

def test_search_leads_returns_cited_leads(monkeypatch):
    def handler(query, params):
        return FakeResult(rows=[
            (1, "RSS_FED_PRESS", "https://ex/a", "Fed holds rates steady", "", "en", "US"),
            (2, "RSS_BOJ", "https://ex/b", "Tesla deliveries rise", "", "en", "JP"),
        ])

    monkeypatch.setattr(retrieval, "connect", lambda: FakeConnection(handler))
    result = retrieval.search_leads("Fed rates", language="en")
    assert result["results"][0]["lead_id"] == 1
    assert result["results"][0]["source_id"] == "RSS_FED_PRESS"
    assert "not a filing fact" in result["scope"]


def test_search_leads_validates_input():
    with pytest.raises(ValueError, match="query"):
        retrieval.search_leads("  ")
    with pytest.raises(ValueError, match="limit"):
        retrieval.search_leads("q", limit=0)
