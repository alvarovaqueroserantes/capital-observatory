import pytest

from observatory.sources import prices

SAMPLE_CSV = (
    b"Date,Open,High,Low,Close,Volume\n"
    b"2026-01-02,100,101,99,100.5,1000\n"
    b"2026-01-03,100.5,102,100,101.0,1200\n"
)


def test_parse_daily_csv_reads_rows():
    bars = prices.parse_daily_csv(SAMPLE_CSV)
    assert len(bars) == 2
    assert bars[0]["bar_date"] == "2026-01-02"
    assert bars[0]["close"] == 100.5
    assert bars[-1]["close"] == 101.0


def test_parse_daily_csv_rejects_bad_input():
    with pytest.raises(prices.PriceError):
        prices.parse_daily_csv(b"No data")
    with pytest.raises(prices.PriceError):
        prices.parse_daily_csv(b"foo,bar\n1,2\n")


def test_stooq_url_encodes_the_symbol():
    assert "s=aapl.us" in prices.stooq_url("aapl.us")


def test_fetch_prices_uses_injected_reader():
    bars = prices.fetch_prices("aapl.us", source="stooq", fetch_bytes=lambda url: SAMPLE_CSV)
    assert len(bars) == 2


def test_fetch_prices_rejects_local_source():
    with pytest.raises(prices.PriceError, match="only the yahoo and stooq"):
        prices.fetch_prices("aapl.us", source="local")


YAHOO_JSON = (
    b'{"chart":{"result":[{"timestamp":[1735776000,1735862400],'
    b'"indicators":{"quote":[{"close":[100.0,101.5],"open":[99,100],'
    b'"high":[101,102],"low":[98,99],"volume":[1000,1200]}]}}]}}'
)


def test_parse_yahoo_json_reads_rows():
    bars = prices.parse_yahoo_json(YAHOO_JSON)
    assert len(bars) == 2
    assert bars[-1]["close"] == 101.5


def test_fetch_prices_yahoo_uses_injected_reader():
    bars = prices.fetch_prices("SPY", source="yahoo", fetch_bytes=lambda url, accept: YAHOO_JSON)
    assert len(bars) == 2


def test_import_preview_does_not_touch_the_database(monkeypatch):
    monkeypatch.setattr(prices, "connect", lambda: (_ for _ in ()).throw(AssertionError()))
    result = prices.import_prices("aapl.us", prices.parse_daily_csv(SAMPLE_CSV), execute=False)
    assert result["status"] == "preview"
    assert result["bars"] == 2


def test_import_execute_stores(monkeypatch):
    executed = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            executed.append((query, params))

    monkeypatch.setattr(prices, "connect", lambda: Conn())
    result = prices.import_prices("aapl.us", prices.parse_daily_csv(SAMPLE_CSV), execute=True)
    assert result["status"] == "stored"
    assert len(executed) == 2


def test_price_series_reads_rows(monkeypatch):
    rows = [("2026-01-02", 100.5, "yahoo"), ("2026-01-03", 101.0, "stooq")]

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

    monkeypatch.setattr(prices, "connect", lambda: Conn())
    series = prices.price_series("aapl.us")
    assert series[0]["close"] == 100.5
    assert series[0]["source"] == "yahoo"
    assert series[1]["source"] == "stooq"


@pytest.mark.parametrize("symbol", ["", "   "])
def test_price_series_requires_a_symbol(symbol):
    with pytest.raises(prices.PriceError):
        prices.price_series(symbol)
