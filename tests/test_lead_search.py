from datetime import datetime, timezone

import pytest

from observatory import lead_search


class FakeResult:
    def __init__(self, rows=None):
        self._rows = rows or []

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, rows, vectors=None):
        self.rows = rows
        self.vectors = vectors or []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, _params=None):
        if "FROM discovery_lead" in query:
            return FakeResult(self.rows)
        if "lead_embedding" in query:
            return FakeResult(self.vectors)
        return FakeResult([])


ROWS = [
    (1, "GNEWS:es:ES", "https://a", "El petroleo sube con fuerza", "El crudo repunta", "es", "ES",
     datetime(2026, 10, 1, tzinfo=timezone.utc)),
    (2, "HN", "https://b", "Oil price outlook", None, "en", "US",
     datetime(2026, 10, 2, tzinfo=timezone.utc)),
]


def _patch(monkeypatch, vectors=None):
    monkeypatch.setattr(lead_search, "connect", lambda: FakeConnection(ROWS, vectors=vectors))


def test_bm25_search_returns_cited_matches(monkeypatch):
    _patch(monkeypatch)
    result = lead_search.search_leads_evidence("petroleo", mode="bm25")
    assert result["total_matched"] >= 1
    assert result["results"][0]["lead_id"] == 1
    assert result["results"][0]["url"] == "https://a"
    assert "lead" in result["scope"]


def test_search_paginates(monkeypatch):
    _patch(monkeypatch)
    result = lead_search.search_leads_evidence("oil", mode="bm25", limit=1, offset=0)
    assert result["returned"] <= 1
    assert result["truncated"] in (True, False)


def test_semantic_search_ranks_by_cosine(monkeypatch):
    class StubEmbedder:
        name = "stub"

        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(lead_search.embeddings, "get_embedder", lambda *a, **k: StubEmbedder())
    _patch(monkeypatch, vectors=[(1, [1.0, 0.0]), (2, [0.0, 1.0])])
    result = lead_search.search_leads_evidence("anything", mode="semantic")
    assert result["mode"] == "semantic"
    assert result["results"][0]["lead_id"] == 1


def test_semantic_search_without_vectors_reports_a_note(monkeypatch):
    class StubEmbedder:
        name = "stub"

        def embed(self, texts):
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(lead_search.embeddings, "get_embedder", lambda *a, **k: StubEmbedder())
    _patch(monkeypatch, vectors=[])
    result = lead_search.search_leads_evidence("anything", mode="semantic")
    assert result["results"] == []
    assert result["note"]


@pytest.mark.parametrize("kwargs", [
    {"query": "  "},
    {"query": "x" * 501},
    {"query": "x", "mode": "fuzzy"},
    {"query": "x", "limit": 0},
    {"query": "x", "limit": 51},
    {"query": "x", "offset": -1},
])
def test_search_rejects_invalid_input(kwargs):
    with pytest.raises(lead_search.LeadSearchError):
        lead_search.search_leads_evidence(**kwargs)


def test_search_rejects_naive_instant():
    with pytest.raises(lead_search.LeadSearchError, match="timezone"):
        lead_search.search_leads_evidence("x", published_from="2026-01-01T00:00:00")
