import pytest

from observatory import relations

META = {
    "issuer": {"issuerName": "Tesla, Inc.", "issuerCik": "0001318605"},
    "reportingOwners": [
        {
            "reportingOwnerId": {"rptOwnerName": "Musk Elon", "rptOwnerCik": "0001494730"},
            "reportingOwnerRelationship": {"isDirector": "1", "isOfficer": "true", "officerTitle": "CEO"},
        }
    ],
}


class FakeResult:
    def __init__(self, rows=(), row=None, rowcount=0):
        self._rows = rows
        self._row = row
        self.rowcount = rowcount

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, plan_rows):
        self.plan_rows = plan_rows
        self.executed = []
        self._ids = iter(range(1, 1000))

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        text = query.strip()
        if text.startswith("SELECT o.parsed_value"):
            return FakeResult(rows=self.plan_rows)
        if text.startswith("SELECT entity_id FROM entity_identifier"):
            return FakeResult(row=None)
        if text.startswith("INSERT INTO entity("):
            return FakeResult(row=(next(self._ids),))
        if text.startswith("INSERT INTO entity_link"):
            return FakeResult(rowcount=1)
        return FakeResult()


def test_extract_relations_from_metadata_parses_roles():
    result = relations.extract_relations_from_metadata(META)
    assert result["issuer"] == {"name": "Tesla, Inc.", "cik": "0001318605"}
    assert result["persons"][0]["name"] == "Musk Elon"
    assert set(result["persons"][0]["roles"]) == {"director", "officer"}


@pytest.mark.parametrize(
    "payload",
    [None, {}, {"issuer": {}}, {"issuer": {"issuerName": "X"}, "reportingOwners": []}],
)
def test_extract_relations_returns_none_when_incomplete(payload):
    assert relations.extract_relations_from_metadata(payload) is None


def test_plan_relations_summarizes(monkeypatch):
    conn = FakeConnection([(META, 5, "2026-06-05", "acc", "url")])
    monkeypatch.setattr(relations, "connect", lambda: conn)
    plan = relations.plan_relations("F02")
    assert plan["filings_with_relations"] == 1
    assert plan["persons_total"] == 1
    assert plan["items"][0]["accession"] == "acc"
    assert plan["items"][0]["persons"][0]["roles"] == ["director", "officer"]


def test_extract_relations_execute_records_links(monkeypatch):
    conn = FakeConnection([(META, 5, "2026-06-05", "acc", "url")])
    monkeypatch.setattr(relations, "connect", lambda: conn)
    result = relations.extract_relations("F02", execute=True)
    assert result["executed"] is True
    assert result["issuers"] == 1
    assert result["persons"] == 1
    assert result["links"] == 2
    assert any("INSERT INTO entity_link" in query for query, _ in conn.executed)


def test_extract_relations_dry_run_does_not_write(monkeypatch):
    conn = FakeConnection([(META, 5, "2026-06-05", "acc", "url")])
    monkeypatch.setattr(relations, "connect", lambda: conn)
    result = relations.extract_relations("F02", execute=False)
    assert result["executed"] is False
    assert not any("INSERT INTO entity_link" in query for query, _ in conn.executed)


def test_relations_validate_input():
    with pytest.raises(relations.RelationError, match="source_id"):
        relations.plan_relations("F03")
    with pytest.raises(relations.RelationError, match="limit"):
        relations.plan_relations("F02", limit=0)
