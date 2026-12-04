import pytest

from observatory import retrieval


def test_chunk_text_windows_and_validates():
    text = " ".join(f"w{index}" for index in range(10))
    chunks = retrieval.chunk_text(text, size=4, overlap=1)
    assert chunks[0] == "w0 w1 w2 w3"
    assert chunks[1] == "w3 w4 w5 w6"
    assert chunks[-1].endswith("w9")
    with pytest.raises(ValueError, match="overlap"):
        retrieval.chunk_text(text, size=4, overlap=4)
    with pytest.raises(ValueError, match="size"):
        retrieval.chunk_text(text, size=0)


def test_search_ranks_the_relevant_document_first(tmp_path):
    (tmp_path / "berkshire.txt").write_text(
        "Berkshire Hathaway 13F holdings Apple Bank of America.", encoding="utf-8"
    )
    (tmp_path / "tesla.txt").write_text(
        "Tesla Form 4 insider grant of options.", encoding="utf-8"
    )
    documents = retrieval.load_documents([tmp_path / "berkshire.txt", tmp_path / "tesla.txt"])
    index = retrieval.build_index(documents, chunk_size=20, chunk_overlap=0)

    results = retrieval.search("Apple 13F holdings", index, limit=5)
    assert results, "expected at least one match"
    assert results[0]["doc_id"] == "berkshire.txt"
    assert results[0]["path"].endswith("berkshire.txt")
    assert "chunk_index" in results[0] and "score" in results[0]
    assert results[0]["score"] > 0


def test_search_without_terms_or_index_returns_empty(tmp_path):
    (tmp_path / "a.txt").write_text("hello world", encoding="utf-8")
    index = retrieval.build_index(retrieval.load_documents([tmp_path / "a.txt"]))
    assert retrieval.search("zzz", index) == []
    assert retrieval.search("hello", {"chunks": [], "document_frequency": {},
                                      "n_chunks": 0, "average_length": 0.0}) == []


def test_search_validates_limit(tmp_path):
    index = retrieval.build_index([])
    with pytest.raises(ValueError, match="limit"):
        retrieval.search("hello", index, limit=0)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeConnection:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _query, _params):
        return _FakeResult(self._rows)


def test_load_captured_documents_reads_originals(monkeypatch, tmp_path):
    monkeypatch.setenv("OBSERVATORY_DATA_DIR", str(tmp_path))
    target = tmp_path / "originals" / "F01" / "aa" / "doc"
    target.parent.mkdir(parents=True)
    target.write_text("Berkshire 13F holdings Apple.", encoding="utf-8")
    rows = [("acc", "https://www.sec.gov/x", "F01/aa/doc", "text/plain")]
    monkeypatch.setattr(retrieval, "connect", lambda: _FakeConnection(rows))

    documents = retrieval.load_captured_documents(cik="1067983")
    assert documents[0]["url"] == "https://www.sec.gov/x"
    assert "Apple" in documents[0]["text"]

    found = retrieval.search_captured_originals("Apple", cik="1067983")
    assert found["results"][0]["native_id"] == "acc"
    assert found["results"][0]["url"] == "https://www.sec.gov/x"
    assert "not endorsed as facts" in found["scope"]


def test_load_captured_documents_validates_scope(monkeypatch):
    with pytest.raises(ValueError, match="at least one"):
        retrieval.load_captured_documents()
    with pytest.raises(ValueError, match="max_docs"):
        retrieval.load_captured_documents(cik="1067983", max_docs=0)


def test_read_original_rejects_path_escape(monkeypatch, tmp_path):
    monkeypatch.setenv("OBSERVATORY_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="escapes"):
        retrieval._read_original("../outside")
