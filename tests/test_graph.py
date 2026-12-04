from datetime import date
from pathlib import Path

import pytest

from observatory import graph


def test_schema_defines_the_read_only_edge_projection():
    migrations = Path(graph.__file__).with_name("migrations")
    schema = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(migrations.glob("*.sql"))
    )
    assert "CREATE OR REPLACE VIEW entity_graph_edge AS" in schema
    assert "FROM entity_link" in schema
    assert "FROM economic_event" in schema


def test_entity_edges_rejects_invalid_arguments():
    with pytest.raises(graph.GraphQueryError, match="entity_id"):
        graph.entity_edges(entity_id=0)
    with pytest.raises(graph.GraphQueryError, match="YYYY-MM-DD"):
        graph.entity_edges(as_of="2026/01/01")
    with pytest.raises(graph.GraphQueryError, match="limit"):
        graph.entity_edges(limit=0)
    with pytest.raises(graph.GraphQueryError, match="offset"):
        graph.entity_edges(offset=-1)


def test_entity_edges_reads_the_projection_with_bounded_paging(monkeypatch):
    calls = []
    row = ("entity_link", 7, 9, "controls", date(2020, 1, 1), None, "pending", 3)

    class FakeResult:
        def fetchall(self):
            return [row]

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            calls.append((query, params))
            return FakeResult()

    monkeypatch.setattr(graph, "connect", FakeConnection)
    result = graph.entity_edges(entity_id=7, as_of="2026-01-01", limit=1, offset=0)

    query, params = calls[0]
    assert "FROM entity_graph_edge" in query
    assert "LIMIT %s OFFSET %s" in query
    assert params == (7, 7, 7, date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 1), 1, 0)
    assert result["returned_edges"] == 1
    assert result["truncated"] is True
    assert result["next_offset"] == 1
    assert result["edges"][0]["relation_type"] == "controls"
    assert "projection over local" in result["scope"]


def test_entity_edges_marks_the_last_page_as_not_truncated(monkeypatch):
    class FakeResult:
        def fetchall(self):
            return []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return FakeResult()

    monkeypatch.setattr(graph, "connect", FakeConnection)
    result = graph.entity_edges(limit=50)
    assert result["returned_edges"] == 0
    assert result["truncated"] is False
    assert result["next_offset"] is None


def test_graph_summary_counts_base_tables_and_projection(monkeypatch):
    class FakeResult:
        def fetchone(self):
            return (4, 3, 2, 5)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query):
            assert "entity_graph_edge" in query
            return FakeResult()

    monkeypatch.setattr(graph, "connect", FakeConnection)
    summary = graph.graph_summary()
    assert summary["entities"] == 4
    assert summary["entity_links"] == 3
    assert summary["economic_events"] == 2
    assert summary["projected_edges"] == 5
