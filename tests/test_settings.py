import pytest

from observatory import settings


class Result:
    def __init__(self, rows=None, row=None):
        self._rows = rows or []
        self._row = row

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._row


class Conn:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, _params=None):
        if query.strip().startswith("SELECT key"):
            return Result(rows=self._rows or [])
        if query.strip().startswith("SELECT value"):
            return Result(row=self._row)
        return Result()


def test_set_and_get(monkeypatch):
    monkeypatch.setattr(settings, "connect", lambda: Conn(row=("25",)))
    written = settings.set_value("F33", "nport.max_filings", 25)
    assert written == {"source_id": "F33", "key": "nport.max_filings", "value": "25"}
    assert settings.get_value("F33", "nport.max_filings") == "25"


def test_get_returns_default_when_unset(monkeypatch):
    monkeypatch.setattr(settings, "connect", lambda: Conn(row=None))
    assert settings.get_value("F33", "missing", "fallback") == "fallback"


def test_all_values(monkeypatch):
    monkeypatch.setattr(
        settings, "connect",
        lambda: Conn(rows=[("nport.max_filings", "25", None), ("nport.since_days", "200", None)]),
    )
    rows = settings.all_values("F33")
    assert rows[0]["key"] == "nport.max_filings"


@pytest.mark.parametrize("args", [("", "k", "v"), ("F33", "", "v"), ("F33", "k", "  ")])
def test_set_validates(args):
    with pytest.raises(settings.SettingError):
        settings.set_value(*args)
