import pytest

from observatory.sources import ucits


def test_normalize_holding_accepts_flexible_keys():
    item = ucits.normalize_holding({
        "Name": "Example SA", "ISIN": "ES0000000001", "weight_pct": "4.5",
        "Country": "ES", "asset_class": "Equity",
    })
    assert item["name"] == "Example SA"
    assert item["isin"] == "ES0000000001"
    assert item["pct_value"] == 4.5
    assert item["investment_country"] == "ES"
    assert item["asset_category"] == "Equity"


def test_normalize_holdings_rejects_empty_or_valueless():
    with pytest.raises(ucits.UcitsError):
        ucits.normalize_holdings([])
    with pytest.raises(ucits.UcitsError):
        ucits.normalize_holdings([{"name": "No weight"}])


def test_import_preview_does_not_touch_the_database(monkeypatch):
    monkeypatch.setattr(ucits, "connect", lambda: (_ for _ in ()).throw(AssertionError()))
    result = ucits.import_fund_holdings(
        "ISIN", "IE00B4L5Y983", [{"name": "Apple", "weight": 5.0}], execute=False
    )
    assert result["status"] == "preview"
    assert result["holdings_count"] == 1
    assert result["scheme"] == "ISIN"


def test_import_execute_stores(monkeypatch):
    executed = {}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params):
            executed["query"] = query
            executed["params"] = params

    monkeypatch.setattr(ucits, "connect", lambda: Conn())
    result = ucits.import_fund_holdings(
        "isin", "ie00b4l5y983",
        [{"isin": "US0378331005", "pct": 5.0, "country": "US"}],
        fund_name="Example ETF", as_of="2026-06-30", execute=True,
    )
    assert result["status"] == "stored"
    assert executed["params"][0] == "ISIN"
    assert executed["params"][1] == "IE00B4L5Y983"
    assert len(executed["params"]) == 7


def test_fund_schedule_reads_rows(monkeypatch):
    rows = [("Example ETF", None, "user", [{"name": "Apple", "pct_value": 5.0}])]

    class Result:
        def fetchone(self):
            return rows[0]

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return Result()

    monkeypatch.setattr(ucits, "connect", lambda: Conn())
    schedule = ucits.fund_schedule("ISIN", "IE00B4L5Y983")
    assert schedule["holdings_count"] == 1
    assert schedule["fund"]["name"] == "Example ETF"


def test_fund_schedule_errors_when_missing(monkeypatch):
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

    monkeypatch.setattr(ucits, "connect", lambda: Conn())
    with pytest.raises(ucits.UcitsError, match="no stored fund holdings"):
        ucits.fund_schedule("ISIN", "IE00B4L5Y983")


@pytest.mark.parametrize("scheme,identifier", [("", "x"), ("BAD", "x"), ("ISIN", " ")])
def test_validate_rejects_bad_inputs(scheme, identifier):
    with pytest.raises(ucits.UcitsError):
        ucits.fund_schedule(scheme, identifier)


def test_available_adapters_lists_expected():
    adapters = ucits.available_adapters()
    assert {"generic", "column_map", "auto"} <= set(adapters)
    assert adapters == sorted(adapters)


def test_column_map_adapter_renames_and_normalizes():
    normalized = ucits.ADAPTERS["column_map"](
        [{"Security": "Example SA", "Id": "ES0000000001", "Wt": "4.5", "Ctry": "ES"}],
        column_map={"Security": "name", "Id": "isin", "Wt": "weight", "Ctry": "country"},
    )
    assert normalized[0]["name"] == "Example SA"
    assert normalized[0]["isin"] == "ES0000000001"
    assert normalized[0]["pct_value"] == 4.5
    assert normalized[0]["investment_country"] == "ES"


def test_column_map_adapter_requires_a_map():
    with pytest.raises(ucits.UcitsError):
        ucits.ADAPTERS["column_map"]([{"name": "Example SA", "weight": 1.0}])


def test_column_map_adapter_rejects_unknown_target():
    with pytest.raises(ucits.UcitsError):
        ucits.ADAPTERS["column_map"]([{"a": "b"}], column_map={"a": "not_a_field"})


def test_auto_adapter_detects_common_headers():
    normalized = ucits.ADAPTERS["auto"]([
        {"Security Name": "Example SA", "ISIN": "ES0000000001", "Weight (%)": "4.5",
         "Country": "ES", "Asset Class": "Equity"},
    ])
    assert normalized[0]["name"] == "Example SA"
    assert normalized[0]["isin"] == "ES0000000001"
    assert normalized[0]["pct_value"] == 4.5
    assert normalized[0]["investment_country"] == "ES"
    assert normalized[0]["asset_category"] == "Equity"


def test_auto_adapter_falls_back_to_generic():
    normalized = ucits.ADAPTERS["auto"]([{"issuer": "Fallback SA", "percentage": 2.0}])
    assert normalized[0]["name"] == "Fallback SA"
    assert normalized[0]["pct_value"] == 2.0


def test_import_uses_selected_adapter(monkeypatch):
    monkeypatch.setattr(ucits, "connect", lambda: (_ for _ in ()).throw(AssertionError()))
    result = ucits.import_fund_holdings(
        "ISIN", "IE00B4L5Y983",
        [{"Security": "Example SA", "Id": "ES0000000001", "Wt": "4.5"}],
        adapter="column_map", column_map={"Security": "name", "Id": "isin", "Wt": "weight"},
    )
    assert result["status"] == "preview"
    assert result["holdings_count"] == 1
    assert result["sample"][0]["name"] == "Example SA"


def test_import_rejects_unknown_adapter():
    with pytest.raises(ucits.UcitsError):
        ucits.import_fund_holdings(
            "ISIN", "IE00B4L5Y983", [{"name": "Example", "weight": 1.0}],
            adapter="does_not_exist",
        )


def test_import_column_map_execute_stores(monkeypatch):
    executed = {}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, params):
            executed["params"] = params

    monkeypatch.setattr(ucits, "connect", lambda: Conn())
    result = ucits.import_fund_holdings(
        "ISIN", "IE00B4L5Y983",
        [{"Security": "Example SA", "Id": "ES0000000001", "Wt": "4.5"}],
        adapter="column_map", column_map={"Security": "name", "Id": "isin", "Wt": "weight"},
        execute=True,
    )
    assert result["status"] == "stored"
    assert executed["params"][0] == "ISIN"
    assert executed["params"][1] == "IE00B4L5Y983"


def test_provider_catalog_is_disabled():
    assert {"ishares_csv", "vanguard_csv", "morningstar"} <= set(ucits.PROVIDER_CATALOG)
    for entry in ucits.PROVIDER_CATALOG.values():
        assert entry["status"] == "disabled"


def test_import_from_provider_raises():
    with pytest.raises(ucits.UcitsError, match="not enabled"):
        ucits.import_from_provider("ishares_csv", "ISIN", "IE00B4L5Y983", [])
    with pytest.raises(ucits.UcitsError, match="not enabled"):
        ucits.import_from_provider("unknown_provider")
