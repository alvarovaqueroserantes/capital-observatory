import urllib.error
from pathlib import Path

import pytest

from observatory import storage
from observatory.sources import gleif

SAMPLE = {
    "data": {
        "id": "5493001KJTIIGC8Y1R12",
        "type": "lei-records",
        "attributes": {
            "lei": "5493001KJTIIGC8Y1R12",
            "entity": {
                "legalName": {"name": "Example Holdings Ltd"},
                "status": "ACTIVE",
                "legalForm": {"id": "H0"},
                "jurisdiction": "GB",
                "creationDate": "2012-02-07",
            },
            "registration": {"status": "ISSUED"},
        },
    }
}


def _migration_sql() -> str:
    migrations = Path(gleif.__file__).parent.parent / "migrations"
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(migrations.glob("*.sql")))


def test_identity_migration_registers_f28_as_research():
    sql = _migration_sql()
    assert "'F28'" in sql
    assert "GLEIF" in sql
    assert "'research'" in sql


@pytest.mark.parametrize("lei", ["5493001KJTIIGC8Y1R12", "5493001KJTIIGC8Y1R12".lower()])
def test_validate_lei_accepts_valid_values(lei):
    assert gleif.validate_lei(lei) == "5493001KJTIIGC8Y1R12"


@pytest.mark.parametrize("lei", ["", "abc", "5493001KJTIIGC8Y1R1", "5493001KJTIIGC8Y1R1!"])
def test_validate_lei_rejects_invalid_values(lei):
    with pytest.raises(ValueError, match="20 uppercase"):
        gleif.validate_lei(lei)


def test_parse_lei_record_extracts_identity_fields():
    record = gleif.parse_lei_record(SAMPLE)
    assert record == {
        "lei": "5493001KJTIIGC8Y1R12",
        "name": "Example Holdings Ltd",
        "status": "ACTIVE",
        "legal_form": "H0",
        "jurisdiction": "GB",
        "registration_status": "ISSUED",
        "valid_from": "2012-02-07",
    }


@pytest.mark.parametrize("payload", [None, {}, {"data": {}}, {"data": {"attributes": {}}}])
def test_parse_lei_record_returns_none_for_malformed_payloads(payload):
    assert gleif.parse_lei_record(payload) is None


def test_fetch_lei_record_returns_none_on_404():
    def not_found(_url):
        raise urllib.error.HTTPError(_url, 404, "Not Found", {}, None)

    assert gleif.fetch_lei_record("5493001KJTIIGC8Y1R12", fetch_json=not_found) is None


def test_fetch_lei_record_parses_a_successful_response():
    seen = []

    def fetch(url):
        seen.append(url)
        return SAMPLE

    record = gleif.fetch_lei_record("5493001KJTIIGC8Y1R12", fetch_json=fetch)
    assert record["name"] == "Example Holdings Ltd"
    assert seen == ["https://api.gleif.org/api/v1/lei-records/5493001KJTIIGC8Y1R12"]


def test_parse_search_response_keeps_only_valid_records():
    payload = {"data": [SAMPLE["data"], {"id": "BROKEN", "attributes": {}}, "not-a-dict"]}
    records = gleif.parse_search_response(payload)
    assert [record["name"] for record in records] == ["Example Holdings Ltd"]
    assert gleif.parse_search_response(None) == []


def test_search_lei_records_builds_a_filtered_query():
    seen = []

    def fetch(url):
        seen.append(url)
        return {"data": [SAMPLE["data"]]}

    records = gleif.search_lei_records("Berkshire Hathaway", limit=3, fetch_json=fetch)
    assert records[0]["lei"] == "5493001KJTIIGC8Y1R12"
    assert "filter[entity.legalName]=Berkshire%20Hathaway" in seen[0]
    assert "page[size]=3" in seen[0]


@pytest.mark.parametrize("name", ["", "   "])
def test_search_lei_records_requires_a_name(name):
    with pytest.raises(ValueError, match="name is required"):
        gleif.search_lei_records(name, fetch_json=lambda _url: {})


def test_search_lei_records_validates_limit():
    with pytest.raises(ValueError, match="limit"):
        gleif.search_lei_records("x", limit=0, fetch_json=lambda _url: {})


class FakeResult:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, existing):
        self.existing = existing
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))
        if query.strip().startswith("SELECT entity_id"):
            return FakeResult((7,) if self.existing else None)
        if query.strip().startswith("INSERT INTO entity("):
            return FakeResult((11,))
        return FakeResult(None)


def test_store_identity_record_reuses_an_existing_entity():
    conn = FakeConnection(existing=True)
    entity_id = gleif.store_identity_record(gleif.parse_lei_record(SAMPLE), conn=conn)
    assert entity_id == 7
    assert not any(query.strip().startswith("INSERT INTO entity(") for query, _ in conn.executed)
    identifiers = [
        params for query, params in conn.executed
        if query.strip().startswith("INSERT INTO entity_identifier")
    ]
    assert identifiers == [(7, "5493001KJTIIGC8Y1R12", "2012-02-07")]


def test_store_identity_record_creates_a_new_entity():
    conn = FakeConnection(existing=False)
    entity_id = gleif.store_identity_record(gleif.parse_lei_record(SAMPLE), conn=conn)
    assert entity_id == 11


def test_identity_collector_writes_nothing_by_default_in_the_command(monkeypatch):
    from observatory.commands import identity

    calls = []
    monkeypatch.setattr(gleif, "fetch_lei_record", lambda lei: {"lei": lei, "name": "X"})
    monkeypatch.setattr(gleif, "store_identity_record", lambda record: calls.append(record) or 1)

    class Args:
        lei = "5493001KJTIIGC8Y1R12"
        execute = False

    result = identity.run(Args(), parser=None)
    assert result["status"] == "preview"
    assert calls == []


def test_identity_refresh_refetches_lei_and_cvm(monkeypatch):
    from observatory.commands import identity

    class Result:
        def fetchall(self):
            return [("5493001KJTIIGC8Y1R12",)]

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params=None):
            return Result()

    monkeypatch.setattr(identity, "connect", lambda: Conn())
    monkeypatch.setattr(identity.gleif, "fetch_lei_record", lambda lei: {"lei": lei, "name": "X"})
    refreshed = []
    monkeypatch.setattr(identity.gleif, "store_identity_record", lambda rec: refreshed.append(rec) or 1)
    monkeypatch.setattr(identity.cvm, "fetch_companies", lambda limit: [{"cnpj": "x", "name": "y"}])
    monkeypatch.setattr(identity.cvm, "store_companies", lambda rows: len(rows))

    result = identity.identity_refresh(limit=10)
    assert result["lei_refreshed"] == 1
    assert result["cnpj_processed"] == 1
    assert refreshed and refreshed[0]["lei"] == "5493001KJTIIGC8Y1R12"


def test_identity_refresh_validates_limit():
    from observatory.commands import identity

    with pytest.raises(ValueError, match="limit"):
        identity.identity_refresh(limit=0)


def test_migrations_apply_f28_registration(monkeypatch):
    # The identity migration must be picked up by the ordered runner.
    files = [path.name for path in storage.migration_files()]
    assert "0100_identity_sources.sql" in files
