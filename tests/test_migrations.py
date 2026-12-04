import re

from observatory import storage


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, applied=()):
        self.applied = list(applied)
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))
        stripped = query.strip()
        if stripped.startswith("SELECT version"):
            return FakeResult([(version,) for version in self.applied])
        if stripped.startswith("INSERT INTO schema_migration"):
            self.applied.append(params[0])
            return FakeResult([])
        return FakeResult([])


def test_migration_files_are_named_and_ordered():
    files = storage.migration_files()
    assert files, "at least one migration must exist"
    names = [path.name for path in files]
    assert names == sorted(names)
    for name in names:
        assert re.fullmatch(r"\d{4}_[a-z0-9_]+\.sql", name), name
    prefixes = [name[:4] for name in names]
    assert len(prefixes) == len(set(prefixes)), "migration prefixes must be unique"


def test_apply_migrations_applies_every_pending_file_in_order():
    conn = FakeConnection()
    applied = storage.apply_migrations(conn)

    assert applied == [path.stem for path in storage.migration_files()]
    inserts = [
        params[0]
        for query, params in conn.executed
        if query.strip().startswith("INSERT INTO schema_migration")
    ]
    assert inserts == applied


def test_apply_migrations_is_idempotent_for_already_applied_versions():
    known = [path.stem for path in storage.migration_files()]
    conn = FakeConnection(applied=known)

    assert storage.apply_migrations(conn) == []
    inserts = [
        query
        for query, _params in conn.executed
        if query.strip().startswith("INSERT INTO schema_migration")
    ]
    assert inserts == []
