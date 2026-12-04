from pathlib import Path

from observatory.sources import cvm
from observatory.commands import cvm as cvm_command

SAMPLE = (
    "CNPJ_CIA;DENOM_SOCIAL;DENOM_COMERCIAL;DT_REG;SIT\n"
    "00.000.000/0001-91;PETROLEO BRASILEIRO S.A. PETROBRAS;;1970-01-01;ATIVA\n"
    ";SEM CNPJ;;2020-01-01;ATIVA\n"
    "11.111.111/1111-11;COMPANHIA EXEMPLO;EXEMPLO;2010-05-05;ATIVA\n"
)


def _migration_sql() -> str:
    migrations = Path(cvm.__file__).parent.parent / "migrations"
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(migrations.glob("*.sql")))


def test_cvm_migration_registers_f19_as_research():
    sql = _migration_sql()
    assert "'F19'" in sql
    assert "CVM" in sql


def test_parse_company_rows_skips_blank_cnpj_and_honours_limit():
    rows = cvm.parse_company_rows(SAMPLE, limit=10)
    assert [row["cnpj"] for row in rows] == [
        "00.000.000/0001-91", "11.111.111/1111-11",
    ]
    assert rows[0]["name"] == "PETROLEO BRASILEIRO S.A. PETROBRAS"
    assert cvm.parse_company_rows(SAMPLE, limit=1) == rows[:1]


def test_fetch_companies_uses_injected_fetch():
    rows = cvm.fetch_companies(limit=2, fetch=lambda url: SAMPLE)
    assert len(rows) == 2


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
            return FakeResult((9,) if self.existing else None)
        if query.strip().startswith("INSERT INTO entity("):
            return FakeResult((21,))
        return FakeResult(None)


def test_store_companies_creates_and_reuses_entities():
    rows = cvm.parse_company_rows(SAMPLE, limit=10)
    existing = FakeConnection(existing=False)
    assert cvm.store_companies(rows, conn=existing) == 2
    assert any(query.strip().startswith("INSERT INTO entity(") for query, _ in existing.executed)

    reuse = FakeConnection(existing=True)
    assert cvm.store_companies(rows, conn=reuse) == 2
    assert not any(query.strip().startswith("INSERT INTO entity(") for query, _ in reuse.executed)


def test_command_previews_by_default_and_stores_on_execute(monkeypatch):
    rows = [{"cnpj": "x", "name": "y"}]
    monkeypatch.setattr(cvm, "fetch_companies", lambda limit: rows)
    stored = []
    monkeypatch.setattr(cvm, "store_companies", lambda data: stored.extend(data) or len(data))

    class PreviewArgs:
        limit = 5
        execute = False

    assert cvm_command.run(PreviewArgs(), parser=None)["status"] == "preview"
    assert stored == []

    class ExecuteArgs(PreviewArgs):
        execute = True

    result = cvm_command.run(ExecuteArgs(), parser=None)
    assert result["status"] == "stored_identities"
    assert result["stored"] == 1
