from pathlib import Path

import pytest

from observatory import review


def _migration_sql() -> str:
    migrations = Path(review.__file__).with_name("migrations")
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(migrations.glob("*.sql")))


def test_review_migration_adds_table_and_view():
    sql = _migration_sql()
    assert "CREATE TABLE IF NOT EXISTS review_decision" in sql
    assert "CREATE OR REPLACE VIEW review_queue AS" in sql


class FakeResult:
    def __init__(self, rows=(), row=None):
        self._rows = rows
        self._row = row

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._row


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


def test_record_decision_validates_input():
    with pytest.raises(review.ReviewError, match="review_status"):
        review.record_decision(1, "maybe", "me", "why")
    with pytest.raises(review.ReviewError, match="reviewer"):
        review.record_decision(1, "approved", "  ", "why")
    with pytest.raises(review.ReviewError, match="reason"):
        review.record_decision(1, "approved", "me", "")
    with pytest.raises(review.ReviewError, match="document_version_id"):
        review.record_decision(0, "approved", "me", "why")


def test_record_decision_inserts_and_returns_id():
    conn = FakeConnection(lambda query, params: FakeResult(row=(5,)))
    decision_id = review.record_decision(3, "approved", "operator", "checked vs original", conn=conn)
    assert decision_id == 5
    query, params = conn.executed[0]
    assert "INSERT INTO review_decision" in query
    assert params == (3, None, "approved", "operator", "checked vs original")


def test_review_queue_is_bounded_and_paginated():
    rows = [
        ("F01", "a", 1, "2026-08-14", "2026-08-14", 2),
        ("F01", "b", 2, "2026-05-14", "2026-05-14", 3),
    ]
    conn = FakeConnection(lambda query, params: FakeResult(rows=rows))

    import observatory.review as module

    original = module.connect
    module.connect = lambda: conn
    try:
        result = review.review_queue(limit=2, offset=0)
    finally:
        module.connect = original

    query, params = conn.executed[0]
    assert "FROM review_queue" in query
    assert params == (None, None, 2, 0)
    assert result["returned"] == 2
    assert result["truncated"] is True
    assert result["next_offset"] == 2


def test_review_worklist_ranks_by_mismatch_then_size(monkeypatch):
    rows = [
        ("F02", "a", 1, "2026-01-01", 2, 10),
        ("F02", "b", 2, "2026-01-02", 0, 5),
    ]
    conn = FakeConnection(lambda query, params: FakeResult(rows=rows))
    import observatory.review as module

    original = module.connect
    module.connect = lambda: conn
    try:
        result = review.review_worklist(limit=10)
    finally:
        module.connect = original

    assert [item["native_id"] for item in result["items"]] == ["a", "b"]
    assert result["items"][0]["priority"] == "high"
    assert result["items"][1]["priority"] == "normal"
    query, params = conn.executed[0]
    assert "parser_mismatch" in query
    assert params == (None, None, 10)


def test_batch_review_dry_run_and_execute(monkeypatch):
    rows = [("approved",), ("approved",), ("needs_info",)]
    conn = FakeConnection(lambda query, params: FakeResult(rows=rows))
    monkeypatch.setattr(review, "connect", lambda: conn)
    dry = review.batch_review(execute=False)
    assert dry["executed"] is False
    assert dry["approved"] == 2 and dry["needs_info"] == 1
    assert "INSERT" not in conn.executed[0][0]
    # A tuple would be adapted as a row, not a SQL array; pass a list.
    assert isinstance(conn.executed[0][1][0], list)

    conn2 = FakeConnection(lambda query, params: FakeResult(rows=[("approved",)]))
    monkeypatch.setattr(review, "connect", lambda: conn2)
    executed = review.batch_review(execute=True)
    assert executed["executed"] is True and executed["approved"] == 1
    assert "INSERT INTO review_decision" in conn2.executed[0][0]


def test_batch_review_validates_inputs():
    with pytest.raises(review.ReviewError, match="source_ids"):
        review.batch_review(("F03",))
    with pytest.raises(review.ReviewError, match="reviewer"):
        review.batch_review(("F01",), reviewer=" ")


def test_review_summary_combines_decisions_and_queue():
    def handler(query, params):
        if "GROUP BY review_status" in query:
            return FakeResult(rows=[("approved", 4), ("rejected", 1)])
        return FakeResult(row=(7,))

    conn = FakeConnection(handler)
    import observatory.review as module

    original = module.connect
    module.connect = lambda: conn
    try:
        summary = review.review_summary()
    finally:
        module.connect = original

    assert summary["decisions"] == {"approved": 4, "rejected": 1, "needs_info": 0}
    assert summary["total_decisions"] == 5
    assert summary["queue_size"] == 7
