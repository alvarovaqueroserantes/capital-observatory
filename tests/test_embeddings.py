import pytest

from observatory import embeddings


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


def test_cosine_properties():
    assert embeddings.cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert embeddings.cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    with pytest.raises(embeddings.EmbeddingError, match="dimension"):
        embeddings.cosine([1.0], [1.0, 2.0])


def test_hashing_embedder_is_deterministic_and_ranked():
    embedder = embeddings.HashingEmbedder(dim=128)
    assert embedder.name == "hashing-128"
    a = embedder.embed(["Tesla deliveries rise"])[0]
    b = embedder.embed(["Tesla deliveries rise"])[0]
    assert a == b and len(a) == 128
    related = embedder.embed(["Tesla deliveries"])[0]
    unrelated = embedder.embed(["Central bank rates"])[0]
    assert embeddings.cosine(a, related) > embeddings.cosine(a, unrelated)


def test_embed_leads_dry_run_and_execute(monkeypatch):
    def handler(query, params):
        if query.strip().startswith("SELECT lead_id, title, snippet"):
            return FakeResult(rows=[(1, "Tesla", "body"), (2, "Fed", "rates")])
        return FakeResult(rowcount=1)

    conn = FakeConnection(handler)
    monkeypatch.setattr(embeddings, "connect", lambda: conn)
    dry = embeddings.embed_leads(execute=False)
    assert dry["leads_embedded"] == 2 and dry["executed"] is False
    assert dry["model"] == "hashing-256"
    assert not any("INSERT INTO lead_embedding" in q for q, _ in conn.executed)

    conn2 = FakeConnection(handler)
    monkeypatch.setattr(embeddings, "connect", lambda: conn2)
    executed = embeddings.embed_leads(execute=True)
    assert executed["written"] == 2
    assert any("INSERT INTO lead_embedding" in q for q, _ in conn2.executed)


def test_embed_leads_validates_limit():
    with pytest.raises(embeddings.EmbeddingError, match="limit"):
        embeddings.embed_leads(limit=0)


def test_semantic_search_ranks_by_cosine(monkeypatch):
    embedder = embeddings.HashingEmbedder()
    rows = [
        (1, embedder.embed(["Tesla deliveries rise"])[0], "RSS_A", "u1", "Tesla deliveries rise", "en", "US"),
        (2, embedder.embed(["Central bank holds rates"])[0], "RSS_B", "u2", "Central bank holds rates", "en", "US"),
    ]
    monkeypatch.setattr(embeddings, "connect", lambda: FakeConnection(lambda q, p: FakeResult(rows=rows)))
    result = embeddings.semantic_search("Tesla", top_k=2)
    assert result["results"][0]["lead_id"] == 1
    assert result["candidates"] == 2
    assert "not a filing fact" in result["scope"]


def test_semantic_search_validates_input():
    with pytest.raises(embeddings.EmbeddingError, match="query"):
        embeddings.semantic_search("  ")
    with pytest.raises(embeddings.EmbeddingError, match="top_k"):
        embeddings.semantic_search("q", top_k=0)


def test_fastembed_embedder_requires_optional_dependency():
    # fastembed is an optional extra; without it the error must be explicit.
    try:
        import fastembed  # noqa: F401
    except ImportError:
        with pytest.raises(embeddings.EmbeddingError, match="fastembed"):
            embeddings.fastembed_embedder("intfloat/multilingual-e5-small")
