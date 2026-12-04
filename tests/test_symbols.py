import pytest

from observatory import cli
from observatory.sources import symbols


def test_map_preview_does_not_touch_the_database(monkeypatch):
    monkeypatch.setattr(symbols, "connect", lambda: (_ for _ in ()).throw(AssertionError()))
    result = symbols.map_symbol("isin", "us0378331005", "AAPL", execute=False)
    assert result["status"] == "preview"
    assert result["source"] == "F34"
    assert result["state"] == "research"
    assert result["scheme"] == "ISIN"
    assert result["identifier"] == "US0378331005"
    assert result["symbol"] == "AAPL"
    assert result["provider"] == "yahoo"


def test_map_execute_stores(monkeypatch):
    executed = {}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            executed["query"] = query
            executed["params"] = params

    monkeypatch.setattr(symbols, "connect", lambda: Conn())
    result = symbols.map_symbol("ISIN", "us0378331005", "AAPL", provider="yahoo", execute=True)
    assert result["status"] == "stored"
    assert executed["params"] == ("ISIN", "US0378331005", "AAPL", "yahoo", "user")


def test_resolve_symbol_reads_rows(monkeypatch):
    row = ("ISIN", "US0378331005", "AAPL", "yahoo", "user", "2026-10-07")

    class Result:
        def fetchone(self):
            return row

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(symbols, "connect", lambda: Conn())
    stored = symbols.resolve_symbol("us0378331005")
    assert stored["symbol"] == "AAPL"
    assert stored["scheme"] == "ISIN"


def test_resolve_symbol_returns_none_when_missing(monkeypatch):
    class Result:
        def fetchone(self):
            return None

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(symbols, "connect", lambda: Conn())
    assert symbols.resolve_symbol("US0378331005") is None


def test_list_symbols_reads_rows(monkeypatch):
    rows = [
        ("CUSIP", "037833100", "AAPL", "yahoo", "user", "2026-10-07"),
        ("ISIN", "US0378331005", "AAPL", "yahoo", "user", "2026-10-07"),
    ]

    class Result:
        def fetchall(self):
            return rows

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(symbols, "connect", lambda: Conn())
    records = symbols.list_symbols()
    assert len(records) == 2
    assert records[0]["scheme"] == "CUSIP"


OPENFIGI_RESPONSE = [
    {
        "data": [
            {"ticker": "AAPL", "exchCode": "US", "name": "APPLE INC",
             "figi": "BBG000B9XRY4", "securityType2": "Common Stock"},
            {"ticker": "APC", "exchCode": "GR", "name": "APPLE INC",
             "figi": "BBG000B9Y5X2", "securityType2": "Common Stock"},
        ]
    }
]


def test_parse_openfigi_response_reads_candidates():
    candidates = symbols.parse_openfigi_response(OPENFIGI_RESPONSE)
    assert len(candidates) == 2
    assert candidates[0]["ticker"] == "AAPL"
    assert candidates[0]["exch_code"] == "US"
    assert candidates[0]["security_type"] == "Common Stock"
    assert candidates[0]["figi"] == "BBG000B9XRY4"


def test_parse_openfigi_response_tolerates_bad_payloads():
    assert symbols.parse_openfigi_response(None) == []
    assert symbols.parse_openfigi_response([{"data": []}]) == []


def test_lookup_openfigi_uses_injected_poster():
    seen = {}

    def fetch_json(url, payload):
        seen["url"] = url
        seen["payload"] = payload
        return OPENFIGI_RESPONSE

    candidates = symbols.lookup_openfigi("us0378331005", fetch_json=fetch_json)
    assert candidates[0]["ticker"] == "AAPL"
    assert seen["url"].endswith("/v3/mapping")
    assert seen["payload"] == [{"idType": "ID_ISIN", "idValue": "US0378331005"}]


def test_lookup_openfigi_requires_isin_or_cusip():
    with pytest.raises(symbols.SymbolError, match="ISIN or CUSIP"):
        symbols.lookup_openfigi("AAPL", scheme="TICKER")


@pytest.mark.parametrize("scheme,identifier", [("", "x"), ("BAD", "x"), ("ISIN", " ")])
def test_lookup_rejects_bad_inputs(scheme, identifier):
    with pytest.raises(symbols.SymbolError):
        symbols.lookup_openfigi(identifier, scheme=scheme)


def test_map_requires_a_symbol():
    with pytest.raises(symbols.SymbolError, match="symbol is required"):
        symbols.map_symbol("ISIN", "US0378331005", "  ")


def test_list_symbols_rejects_bad_scheme():
    with pytest.raises(symbols.SymbolError):
        symbols.list_symbols("BAD")


def test_resolve_or_store_prefers_stored(monkeypatch):
    row = ("ISIN", "US0378331005", "AAPL", "yahoo", "user", "2026-10-07")

    class Result:
        def fetchone(self):
            return row

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(symbols, "connect", lambda: Conn())
    result = symbols.resolve_or_store("US0378331005")
    assert result["status"] == "stored"
    assert result["symbol"] == "AAPL"


def test_resolve_symbol_view_prefers_a_stored_mapping(monkeypatch):
    monkeypatch.setattr(
        symbols, "resolve_symbol",
        lambda identifier, scheme=None, provider=None: {
            "scheme": "ISIN", "identifier": "US0378331005", "symbol": "AAPL",
            "provider": "yahoo", "source": "user", "updated_at": "2026-10-07",
        },
    )
    monkeypatch.setattr(
        symbols, "lookup_openfigi",
        lambda *_a, **_k: [{"ticker": "IGNORED", "exch_code": "X"}],
    )
    monkeypatch.setattr(
        symbols, "lookup_yahoo_symbol",
        lambda *_a, **_k: [{"symbol": "IGNORED.TOO"}],
    )
    result = cli.resolve_symbol_view("us0378331005")
    assert result["status"] == "stored"
    assert result["symbol"] == "AAPL"
    assert result["symbol_source"] == "stored"
    assert result["identifier"] == "US0378331005"


def test_resolve_symbol_view_proposes_the_provider_symbol_first(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)
    monkeypatch.setattr(
        symbols, "lookup_openfigi",
        lambda *_a, **_k: [{"ticker": "OPENFIGI", "exch_code": "ID"}],
    )
    monkeypatch.setattr(
        symbols, "lookup_yahoo_symbol",
        lambda *_a, **_k: [{"symbol": "0P0001MRGY.F", "quote_type": "MUTUALFUND"}],
    )
    result = cli.resolve_symbol_view("ES0165242001")
    assert result["status"] == "proposed"
    assert result["symbol"] == "0P0001MRGY.F"
    assert result["symbol_source"] == "provider"
    assert result["provider_candidates"][0]["quote_type"] == "MUTUALFUND"
    assert result["candidates"][0]["ticker"] == "OPENFIGI"


def test_resolve_symbol_view_falls_back_to_an_openfigi_candidate(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)
    monkeypatch.setattr(symbols, "lookup_yahoo_symbol", lambda *_a, **_k: [])
    monkeypatch.setattr(
        symbols, "lookup_openfigi",
        lambda *_a, **_k: [{
            "ticker": "BRREDEA", "exch_code": "ID", "name": "iShares",
            "figi": "BBG00GTZ11P4", "security_type": "Mutual Fund",
        }],
    )
    result = cli.resolve_symbol_view("ie00bdrk7p73")
    assert result["status"] == "proposed"
    assert result["symbol"] == "BRREDEA"
    assert result["symbol_source"] == "openfigi"
    assert result["candidates"][0]["exch_code"] == "ID"


def test_resolve_symbol_view_reports_unmatched_without_a_mapping(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)
    monkeypatch.setattr(symbols, "lookup_openfigi", lambda *_a, **_k: [])
    monkeypatch.setattr(symbols, "lookup_yahoo_symbol", lambda *_a, **_k: [])
    result = cli.resolve_symbol_view("FR0000288946")
    assert result["status"] == "unmatched"
    assert result["symbol"] is None
    assert result["symbol_source"] is None


def test_resolve_symbol_view_surfaces_lookup_errors(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)

    def openfigi_boom(*_a, **_k):
        raise symbols.SymbolError("OpenFIGI is unreachable")

    def yahoo_boom(*_a, **_k):
        raise symbols.SymbolError("Yahoo search is unreachable")

    monkeypatch.setattr(symbols, "lookup_openfigi", openfigi_boom)
    monkeypatch.setattr(symbols, "lookup_yahoo_symbol", yahoo_boom)
    result = cli.resolve_symbol_view("US0378331005")
    assert result["status"] == "unmatched"
    assert result["lookup_error"] == "OpenFIGI is unreachable"
    assert result["provider_error"] == "Yahoo search is unreachable"


def test_resolve_symbol_view_skips_openfigi_for_a_ticker_scheme(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)

    def should_not_call(*_a, **_k):
        raise AssertionError("lookup_openfigi must not run for a non-ISIN/CUSIP scheme")

    monkeypatch.setattr(symbols, "lookup_openfigi", should_not_call)
    monkeypatch.setattr(symbols, "lookup_yahoo_symbol", lambda *_a, **_k: [])
    result = cli.resolve_symbol_view("AAPL", scheme="TICKER")
    assert result["status"] == "unmatched"


def test_resolve_symbol_view_skips_the_provider_for_a_non_yahoo_provider(monkeypatch):
    monkeypatch.setattr(symbols, "resolve_symbol", lambda *_a, **_k: None)
    monkeypatch.setattr(symbols, "lookup_openfigi", lambda *_a, **_k: [])

    def should_not_call(*_a, **_k):
        raise AssertionError("Yahoo search must not run for a different provider")

    monkeypatch.setattr(symbols, "lookup_yahoo_symbol", should_not_call)
    result = cli.resolve_symbol_view("US0378331005", provider="stooq")
    assert result["status"] == "unmatched"
    assert result["provider"] == "stooq"


def test_resolve_symbol_view_rejects_a_bad_scheme():
    with pytest.raises(ValueError, match="scheme must be one of"):
        cli.resolve_symbol_view("US0378331005", scheme="WKN")


def test_parse_yahoo_search_reduces_candidates():
    payload = {"quotes": [
        {"symbol": "0P0001MRGY.F", "quoteType": "MUTUALFUND", "shortname": "Fund"},
        {"symbol": "OTHER", "quoteType": "EQUITY", "longname": "Other Inc"},
        {"nosymbol": True},
        "junk",
    ]}
    candidates = symbols.parse_yahoo_search(payload)
    assert candidates[0]["symbol"] == "0P0001MRGY.F"
    assert candidates[0]["name"] == "Fund"
    assert candidates[1]["name"] == "Other Inc"
    assert len(candidates) == 2


def test_parse_yahoo_search_tolerates_bad_payloads():
    assert symbols.parse_yahoo_search("nope") == []
    assert symbols.parse_yahoo_search({"quotes": "bad"}) == []


def test_lookup_yahoo_symbol_uses_the_injected_fetcher():
    seen = {}

    def fetch_json(url):
        seen["url"] = url
        return {"quotes": [{"symbol": "0P0001MRGY.F", "quoteType": "MUTUALFUND"}]}

    candidates = symbols.lookup_yahoo_symbol("es0165242001", fetch_json=fetch_json)
    assert candidates[0]["symbol"] == "0P0001MRGY.F"
    assert "es0165242001" in seen["url"]
    assert seen["url"].startswith(symbols.YAHOO_SEARCH_URL)


def test_lookup_yahoo_symbol_requires_an_identifier():
    with pytest.raises(symbols.SymbolError, match="identifier is required"):
        symbols.lookup_yahoo_symbol("   ")
