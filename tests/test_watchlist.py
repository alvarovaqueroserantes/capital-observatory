import pytest

from observatory import watchlist


class Result:
    def __init__(self, rows=None, rowcount=0):
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows


class Conn:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, _params=None):
        if query.strip().startswith("SELECT"):
            return Result(rows=[("F33", "CIK", "1331971", "John Hancock", None)])
        return Result(rowcount=1)


def _patch(monkeypatch):
    monkeypatch.setattr(watchlist, "connect", lambda: Conn())


def test_add_and_remove(monkeypatch):
    _patch(monkeypatch)
    added = watchlist.add("F33", "CIK", "1331971", "John Hancock")
    assert added["added"] is True
    assert added["scheme"] == "CIK"
    removed = watchlist.remove("F33", "CIK", "1331971")
    assert removed["removed"] is True


def test_list_returns_rows(monkeypatch):
    _patch(monkeypatch)
    rows = watchlist.list_watchlist("F33")
    assert rows[0]["identifier"] == "1331971"
    assert rows[0]["scheme"] == "CIK"


@pytest.mark.parametrize("args", [
    ("", "CIK", "1"), ("F33", "", "1"), ("F33", "CIK", "  "),
])
def test_validates_input(args):
    with pytest.raises(watchlist.WatchlistError):
        watchlist.add(*args)
