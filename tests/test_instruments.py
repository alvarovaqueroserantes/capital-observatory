import pytest

from observatory import cli, instruments, portfolio


class FakeResult:
    def __init__(self, rows=None, row=None):
        self._rows = rows or []
        self._row = row

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, index_rows, filings_row=None, leads=0):
        self.index_rows = index_rows
        self.filings_row = filings_row
        self.leads = leads

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, _params=None):
        if "FROM entity e LEFT JOIN entity_identifier" in query:
            return FakeResult(rows=self.index_rows)
        if "array_agg" in query:
            return FakeResult(row=self.filings_row)
        if "discovery_lead_entity" in query:
            return FakeResult(row=(self.leads,))
        return FakeResult(row=None)


INDEX = [
    (7, "Apple Inc", "legal_entity", "CIK", "320193"),
    (9, "Example Corp", "legal_entity", "LEI", "5493001KJTIIGC8Y1R12"),
    (7, "Apple Inc", "legal_entity", None, None),
]


def _patch(monkeypatch, filings_row=(5, "0001140361-26-038307", "https://www.sec.gov/x", "2026-10-02")):
    monkeypatch.setattr(
        instruments, "connect",
        lambda: FakeConnection(INDEX, filings_row=filings_row, leads=3),
    )


def test_resolve_identifiers_matches_a_cik_and_reports_coverage(monkeypatch):
    _patch(monkeypatch)
    result = instruments.resolve_identifiers(["CIK:320193"])
    assert result["counts"] == {"identifiers": 1, "resolved": 1, "unmatched": 0}
    item = result["resolved"][0]
    assert item["entity_id"] == 7
    assert item["match_type"] == "identifier:CIK"
    assert item["coverage"]["cik"] == "320193"
    assert item["coverage"]["filings"]["count"] == 5
    assert item["coverage"]["filings"]["latest"]["accession"] == "0001140361-26-038307"
    assert item["coverage"]["leads"]["count"] == 3


def test_identifiers_to_holdings_treats_a_bare_number_as_a_cik():
    holdings = instruments._identifiers_to_holdings(["0000320193", "CIK:1", "Apple Inc"])
    assert holdings[0]["cik"] == "320193"
    assert holdings[1]["cik"] == "1"
    assert holdings[2]["name"] == "Apple Inc"


def test_resolve_identifiers_matches_by_name(monkeypatch):
    _patch(monkeypatch)
    result = instruments.resolve_identifiers(["Apple Inc"])
    assert result["resolved"][0]["match_type"] == "name"
    assert result["resolved"][0]["confidence"] == 0.6


def test_resolve_identifiers_keeps_an_unknown_name_unmatched(monkeypatch):
    _patch(monkeypatch)
    result = instruments.resolve_identifiers(["Totally Unknown Fund"])
    assert result["counts"]["unmatched"] == 1
    assert result["unmatched"][0]["reason"]


def test_resolve_holdings_attaches_weights_and_currency_values(monkeypatch):
    _patch(monkeypatch)
    result = instruments.resolve_holdings([
        {"name": "Apple Inc", "value_eur": 750},
        {"name": "Totally Unknown Fund", "value": 250},
    ])
    by_label = {item["label"]: item for item in result["resolved"]}
    assert by_label["Apple Inc"]["weight"] == pytest.approx(0.75)
    assert result["unmatched"][0]["weight"] == pytest.approx(0.25)


def test_normalize_holdings_accepts_a_currency_suffixed_value():
    positions = portfolio.normalize_holdings([
        {"name": "A", "value_eur": 600},
        {"name": "B", "amount": 200},
    ])
    weights = {item["label"]: item["weight"] for item in positions}
    assert weights["A"] == pytest.approx(0.75)
    assert weights["B"] == pytest.approx(0.25)


def test_normalize_holdings_accepts_a_cik_identifier():
    positions = portfolio.normalize_holdings([{"cik": "0001067983", "value": 1}])
    assert positions[0]["key"] == "cik:0001067983"


@pytest.mark.parametrize("identifiers", [[], "   ", [1], ["a"] * 51])
def test_resolve_identifiers_rejects_invalid_input(identifiers):
    with pytest.raises(instruments.InstrumentError):
        instruments.resolve_identifiers(identifiers)


@pytest.mark.parametrize("limit", [0, 51, True, 2.5])
def test_cli_resolve_instruments_validates_limit(limit):
    with pytest.raises(ValueError, match="limit must be between 1 and 50"):
        cli.resolve_instruments(["CIK:1"], limit=limit)


def test_cli_resolve_instruments_rejects_empty_list():
    with pytest.raises(ValueError, match="non-empty list"):
        cli.resolve_instruments([])
