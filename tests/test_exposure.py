import pytest

from observatory import exposure
from observatory.countries import canonical_country


PARSED = {
    "fund": {"series_name": "Example ETF", "report_date": "2026-06-30"},
    "holdings_count": 3,
    "holdings": [
        {"name": "APPLE INC", "cusip": "037833100", "pct_value": 50.0,
         "value_usd": 500, "investment_country": "US", "asset_category": "EC"},
        {"name": "BUNDESREPUBLIK DEUTSCHLAND", "cusip": "D1815R4S8", "pct_value": 30.0,
         "investment_country": "DE", "asset_category": "DBT"},
        {"name": "MICROSOFT CORP", "cusip": "594918104", "pct_value": 20.0,
         "investment_country": "US", "asset_category": "EC"},
    ],
}


def test_look_through_builds_issuer_country_category_weights():
    result = exposure.look_through(PARSED)
    assert result["issuers"][0]["name"] == "APPLE INC"
    assert result["issuers"][0]["weight"] == pytest.approx(0.5)
    countries = {item["investment_country"]: item["weight"] for item in result["countries"]}
    assert countries["United States"] == pytest.approx(0.7)
    assert countries["Germany"] == pytest.approx(0.3)
    categories = {item["asset_category"]: item["weight"] for item in result["asset_categories"]}
    assert categories["EC"] == pytest.approx(0.7)
    assert result["is_recommendation"] is False


def test_issuer_weights_falls_back_to_value_when_pct_missing():
    parsed = {"fund": {}, "holdings_count": 2, "holdings": [
        {"name": "A", "cusip": "1", "value_usd": 75},
        {"name": "B", "cusip": "2", "value_usd": 25},
    ]}
    weights = exposure.issuer_weights(parsed)
    assert weights["cusip:1"]["weight"] == pytest.approx(0.75)


def test_look_through_validates_top_n():
    with pytest.raises(exposure.ExposureError):
        exposure.look_through(PARSED, top_n=0)
    with pytest.raises(exposure.ExposureError):
        exposure.issuer_weights({"holdings": "bad"})


def test_portfolio_exposure_combines_direct_and_look_through():
    holdings = [
        {"name": "Example ETF", "fund_cik": "12345", "weight": 2},
        {"cusip": "037833100", "weight": 1},
    ]
    result = exposure.portfolio_exposure(holdings, {"12345": PARSED}, top_n=10)
    assert result["looked_through_positions"] == 1
    assert result["coverage_ratio"] == pytest.approx(1.0)
    issuers = {item["key"]: item["weight"] for item in result["issuers"]}
    # Apple: 2/3 from the fund (50% of it) + 1/3 direct.
    assert issuers["cusip:037833100"] == pytest.approx(2 / 3 * 0.5 + 1 / 3)
    assert result["is_recommendation"] is False


def test_portfolio_exposure_reports_uncovered_funds():
    holdings = [
        {"name": "Unknown Fund", "fund_cik": "99999", "weight": 1},
        {"cusip": "037833100", "weight": 1},
    ]
    result = exposure.portfolio_exposure(holdings, {}, top_n=10)
    assert result["coverage_ratio"] == pytest.approx(0.5)
    assert result["uncovered"][0]["fund_cik"] == "99999"
    assert "no holdings schedule" in result["uncovered"][0]["reason"]


def test_fund_exposure_identifier_reports_an_uncovered_isin(monkeypatch):
    from observatory.sources import ucits

    def missing(scheme, identifier, *_args, **_kwargs):
        raise ucits.UcitsError(f"no stored fund holdings for {scheme}:{identifier}")

    monkeypatch.setattr(ucits, "fund_schedule", missing)
    result = exposure.fund_exposure_identifier("ISIN", "fr0000288946")
    assert result["status"] == "uncovered"
    assert result["issuers"] == []
    assert result["identifier"] == "FR0000288946"


def test_fund_exposure_identifier_reraises_a_real_schedule_error(monkeypatch):
    from observatory.sources import ucits

    def bad_scheme(*_args, **_kwargs):
        raise ucits.UcitsError("scheme must be one of ['ISIN', 'TICKER', 'NAME']")

    monkeypatch.setattr(ucits, "fund_schedule", bad_scheme)
    with pytest.raises(ucits.UcitsError):
        exposure.fund_exposure_identifier("BAD", "X")


def test_fund_exposure_uses_the_latest_schedule(monkeypatch):
    monkeypatch.setattr(
        exposure.nport_module, "latest_fund_schedule",
        lambda cik, fetch_json=None, fetch_bytes=None: {
            "filing": {"accession": "a1", "form": "NPORT-P"},
            "url": "u",
            "parsed": PARSED,
        },
    )
    result = exposure.fund_exposure("1331971", top_n=3)
    assert result["source"] == "F33"
    assert result["state"] == "research"
    assert result["holdings_count"] == 3
    assert result["issuers"][0]["name"] == "APPLE INC"


def test_fund_exposure_can_read_captured_evidence(monkeypatch):
    monkeypatch.setattr(
        exposure.nport_module, "captured_fund_schedule",
        lambda cik, as_of=None: PARSED,
    )
    result = exposure.fund_exposure("1331971", top_n=3, use_captured=True)
    assert result["holdings_count"] == 3
    assert result["issuers"][0]["name"] == "APPLE INC"


def test_fund_exposure_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(cmd, "fund_exposure", lambda cik, top_n, use_captured=False: {"source": "F33", "cik": cik})

    class Args:
        command = "fund-exposure"
        cik = "1331971"
        top = 5
        captured = False

    result = cmd.run(Args(), parser=None)
    assert result == {"source": "F33", "cik": "1331971"}


def test_manager_overlap_uses_look_through_issuers(monkeypatch):
    monkeypatch.setattr(
        exposure.portfolio_engine, "fund_holdings_from_captured_13f",
        lambda cik, as_of=None: {"cik": str(int(cik)), "holdings": [
            {"key": "cusip:037833100", "label": "AAPL", "weight": 0.4},
            {"key": "cusip:594918104", "label": "MSFT", "weight": 0.6},
        ], "holdings_source": "unreviewed"},
    )
    result = exposure.manager_overlap(
        [{"name": "Example ETF", "fund_cik": "12345", "weight": 1}], {"12345": PARSED}, ["1067983"]
    )
    overlap = result["managers"][0]["overlap"]
    assert overlap["weight_overlap"] == pytest.approx(0.6)
    assert overlap["coverage_ratio"] == pytest.approx(0.7)
    assert result["is_recommendation"] is False


def test_manager_overlap_marks_a_manager_without_a_snapshot(monkeypatch):
    def missing(_cik, as_of=None):
        raise exposure.portfolio_engine.PortfolioInputError("none")

    monkeypatch.setattr(exposure.portfolio_engine, "fund_holdings_from_captured_13f", missing)
    result = exposure.manager_overlap([{"cusip": "1", "weight": 1}], {}, ["1067983"])
    assert result["managers"][0]["status"] == "no_captured_13f"


@pytest.mark.parametrize("managers", [[], ["abc"], ["1", "2", "3", "4", "5", "6"]])
def test_manager_overlap_rejects_invalid_managers(managers):
    with pytest.raises(exposure.ExposureError):
        exposure.manager_overlap([{"cusip": "1", "weight": 1}], {}, managers)


def test_fund_overlap_command(monkeypatch):
    from observatory.commands import nport as cmd

    holdings = [{"name": "F", "fund_cik": "12345", "weight": 1}]
    monkeypatch.setattr(cmd, "load_holdings_file", lambda path: holdings)
    monkeypatch.setattr(cmd.nport, "latest_fund_schedule", lambda cik: {"parsed": PARSED})
    monkeypatch.setattr(cmd, "manager_overlap", lambda h, s, m: {"managers": [{"cik": "1"}]})

    class Args:
        command = "fund-overlap"
        holdings = "h.json"
        managers = "1067983"
        top = 20

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "overlap"
    assert result["funds_loaded"] == 1
    assert result["managers"][0]["cik"] == "1"


def test_portfolio_analysis_composes_exposure_and_overlap(monkeypatch):
    monkeypatch.setattr(
        exposure.portfolio_engine, "fund_holdings_from_captured_13f",
        lambda cik, as_of=None: {"cik": str(int(cik)), "holdings": [
            {"key": "cusip:037833100", "label": "AAPL", "weight": 0.5},
            {"key": "cusip:594918104", "label": "MSFT", "weight": 0.5},
        ], "holdings_source": "unreviewed"},
    )
    holdings = [{"name": "Example ETF", "fund_cik": "12345", "weight": 1}]
    result = exposure.portfolio_analysis(
        holdings, manager_ciks=["1067983"], fund_schedules={"12345": PARSED}
    )
    assert result["concentration"]["holdings"] == 3
    assert result["coverage_ratio"] == pytest.approx(1.0)
    assert result["manager_overlap"][0]["status"] == "ok"
    kinds = {ref["kind"] for ref in result["evidence_refs"]}
    assert "nport_schedule" in kinds and "13f_snapshot" in kinds
    assert result["is_recommendation"] is False


def test_portfolio_analysis_reports_uncovered_funds():
    holdings = [{"name": "Unknown Fund", "fund_cik": "99999", "weight": 1}]
    result = exposure.portfolio_analysis(holdings, fund_schedules={})
    assert result["coverage_ratio"] == pytest.approx(0.0)
    assert result["uncovered"][0]["fund_cik"] == "99999"
    assert result["risk"] is None


def test_portfolio_analysis_includes_risk_when_symbols_have_prices(monkeypatch):
    monkeypatch.setattr(
        exposure.risk_module, "portfolio_risk",
        lambda priced, benchmark=None: {"status": "ok", "coverage_ratio": 1.0, "benchmark": benchmark},
    )
    result = exposure.portfolio_analysis([{"ticker": "SPY", "weight": 1.0}], benchmark="SPY")
    assert result["risk"]["status"] == "ok"
    assert result["risk"]["benchmark"] == "SPY"
    assert any(ref["source_id"] == "F34" for ref in result["evidence_refs"])


def test_portfolio_analysis_forwards_identifier_holdings_to_the_risk_engine(monkeypatch):
    captured = []

    def fake_risk(holdings, benchmark=None):
        captured.append(list(holdings))
        return {"status": "ok"}

    monkeypatch.setattr(exposure.risk_module, "portfolio_risk", fake_risk)
    result = exposure.portfolio_analysis([{"isin": "US0378331005", "weight": 1.0}])
    assert result["risk"]["status"] == "ok"
    assert captured == [[{"isin": "US0378331005", "weight": 1.0}]]
    assert any(ref["source_id"] == "F34" for ref in result["evidence_refs"])


def test_portfolio_analysis_can_disable_symbol_resolution(monkeypatch):
    calls = []

    def resolve(identifier, scheme=None, provider=None):
        calls.append(identifier)
        return {"symbol": "AAPL"}

    monkeypatch.setattr(exposure.risk_module.symbols_module, "resolve_symbol", resolve)
    monkeypatch.setattr(
        exposure.risk_module, "portfolio_risk",
        lambda priced, benchmark=None: {"status": "ok"},
    )
    result = exposure.portfolio_analysis(
        [{"isin": "US0378331005", "weight": 1.0}], resolve_symbols=False
    )
    assert result["risk"] is None
    assert calls == []


def test_portfolio_exposure_looks_through_an_isin_holding():
    holdings = [{"name": "Vanguard", "isin": "IE00B03HD191", "weight": 1}]
    result = exposure.portfolio_exposure(holdings, {"IE00B03HD191": PARSED}, top_n=10)
    assert result["looked_through_positions"] == 1
    assert result["coverage_ratio"] == pytest.approx(1.0)
    assert {item["key"] for item in result["issuers"]} == {
        "cusip:037833100", "cusip:D1815R4S8", "cusip:594918104",
    }


def test_portfolio_exposure_reports_an_isin_without_a_schedule_as_uncovered():
    holdings = [{"name": "Some fund", "isin": "IE00B4L5Y983", "weight": 1}]
    result = exposure.portfolio_exposure(holdings, {}, top_n=10)
    assert result["looked_through_positions"] == 0
    assert result["uncovered"][0]["fund_key"] == "IE00B4L5Y983"
    assert result["coverage_ratio"] == pytest.approx(0.0)


def test_portfolio_exposure_reports_an_explicit_fund_without_a_schedule():
    holdings = [{"name": "Fund", "fund_isin": "ie00b4l5y983", "weight": 1}]
    result = exposure.portfolio_exposure(holdings, {}, top_n=10)
    assert result["coverage_ratio"] == pytest.approx(0.0)
    assert result["uncovered"][0]["fund_key"] == "ie00b4l5y983"


def test_portfolio_analysis_view_looks_through_a_ucits_holding_by_isin(monkeypatch):
    from observatory import cli
    from observatory.sources import ucits

    monkeypatch.setattr(ucits, "fund_schedule", lambda scheme, identifier, *a, **k: PARSED)
    shared_symbols = exposure.risk_module.symbols_module
    monkeypatch.setattr(shared_symbols, "resolve_symbol", lambda *a, **k: None)
    result = cli.portfolio_analysis_view(
        [{"name": "Vanguard", "isin": "ie00b03hd191", "weight": 1}]
    )
    assert result["looked_through_positions"] == 1
    assert "cusip:037833100" in {item["key"] for item in result["issuers"]}


def test_canonical_country_maps_codes_names_and_aliases():
    assert canonical_country("us") == "United States"
    assert canonical_country("United States of America") == "United States"
    assert canonical_country("GB") == "United Kingdom"
    assert canonical_country(None) is None
    assert canonical_country("Wakanda") == "Wakanda"


def test_portfolio_exposure_merges_equivalent_country_labels():
    us_schedule = {
        "fund": {}, "holdings_count": 1,
        "holdings": [{"name": "A", "cusip": "1", "pct_value": 100.0,
                      "investment_country": "US", "asset_category": "EC"}],
    }
    named_schedule = {
        "fund": {}, "holdings_count": 1,
        "holdings": [{"name": "B", "cusip": "2", "pct_value": 100.0,
                      "investment_country": "United States", "asset_category": "EC"}],
    }
    holdings = [
        {"name": "Fund A", "isin": "AAA", "weight": 1},
        {"name": "Fund B", "isin": "BBB", "weight": 1},
    ]
    result = exposure.portfolio_exposure(
        holdings, {"AAA": us_schedule, "BBB": named_schedule}, top_n=10
    )
    assert len(result["countries"]) == 1
    assert result["countries"][0]["key"] == "United States"
    assert result["countries"][0]["weight"] == pytest.approx(1.0)


def test_fund_exposure_identifier_uses_stored_schedule_scope(monkeypatch):
    from observatory.sources import ucits

    schedule = {
        "fund": {"name": "Test Fund", "as_of": "2026-06-30", "source": "captured"},
        "holdings": [{"name": "APPLE INC", "cusip": "037833100", "pct_value": 100.0,
                      "investment_country": "US", "asset_category": "EC"}],
        "holdings_count": 1,
        "scope": "F35 test scope",
    }
    monkeypatch.setattr(ucits, "fund_schedule", lambda scheme, identifier, *a, **k: schedule)
    result = exposure.fund_exposure_identifier("ISIN", "US0378331005")
    assert result["scope"] == "F35 test scope"
    assert "N-PORT" not in result["scope"]
