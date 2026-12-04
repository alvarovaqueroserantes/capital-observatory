import pytest

from observatory import risk


def _series(closes, source=None):
    return [
        {
            "bar_date": f"2026-01-{day:02d}",
            "close": close,
            **({"source": source} if source is not None else {}),
        }
        for day, close in enumerate(closes, start=1)
    ]


def test_returns_volatility_and_drawdown():
    assert risk.returns_from_closes([100, 110, 99]) == pytest.approx([0.1, -0.1], rel=1e-6)
    assert risk.volatility([0.01, -0.01, 0.0]) is not None
    assert risk.max_drawdown([100, 120, 60, 80]) == pytest.approx(-0.5)


def test_portfolio_risk_computes_metrics(monkeypatch):
    data = {"A": _series([100, 101, 102, 103]), "B": _series([50, 50.5, 51, 51.5])}
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    result = risk.portfolio_risk([{"ticker": "A", "weight": 0.6}, {"ticker": "B", "weight": 0.4}])
    assert result["status"] == "ok"
    assert result["coverage_ratio"] == pytest.approx(1.0)
    assert result["portfolio"]["total_return"] > 0
    assert result["is_recommendation"] is False
    assert set(result["per_asset"]) == {"A", "B"}


def test_portfolio_risk_reports_price_provenance(monkeypatch):
    data = {
        "A": _series([100, 101, 102, 103], source="yahoo"),
        "B": _series([50, 50.5, 51, 51.5], source="stooq"),
    }
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    result = risk.portfolio_risk([{"ticker": "A", "weight": 0.6}, {"ticker": "B", "weight": 0.4}])
    assert result["status"] == "ok"
    assert result["price_sources"] == ["stooq", "yahoo"]
    assert result["provenance"]["A"] == {"providers": ["yahoo"], "observations": 4}
    assert result["provenance"]["B"] == {"providers": ["stooq"], "observations": 4}


def test_portfolio_risk_reports_no_data(monkeypatch):
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: [],
    )
    result = risk.portfolio_risk([{"ticker": "X", "weight": 1}])
    assert result["status"] == "no_data"
    assert result["missing"] == ["X"]


def test_portfolio_risk_with_benchmark(monkeypatch):
    data = {"A": _series([100, 101, 102, 103]), "SPY": _series([100, 100.5, 101, 101.5])}
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    result = risk.portfolio_risk([{"ticker": "A", "weight": 1}], benchmark="SPY")
    assert result["benchmark"]["beta"] is not None
    assert result["benchmark"]["correlation"] is not None


def test_portfolio_risk_normalizes_weights(monkeypatch):
    data = {"A": _series([100, 110, 121]), "B": _series([100, 100, 100])}
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    scaled = risk.portfolio_risk([{"ticker": "A", "weight": 60}, {"ticker": "B", "weight": 40}])
    fraction = risk.portfolio_risk([{"ticker": "A", "weight": 0.6}, {"ticker": "B", "weight": 0.4}])
    assert scaled["portfolio"]["total_return"] == fraction["portfolio"]["total_return"]
    assert scaled["portfolio"]["total_return"] < 1.0


def test_portfolio_risk_resolves_a_stored_symbol_for_an_isin_holding(monkeypatch):
    monkeypatch.setattr(risk.symbols_module, "resolve_symbol", lambda identifier, scheme=None: {"symbol": "AAPL"})
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: _series([100, 101, 102, 103]) if symbol == "AAPL" else [],
    )
    result = risk.portfolio_risk([{"isin": "US0378331005", "weight": 1}])
    assert result["status"] == "ok"
    assert "AAPL" in result["per_asset"]


def test_portfolio_risk_skips_an_isin_without_a_mapping(monkeypatch):
    monkeypatch.setattr(risk.symbols_module, "resolve_symbol", lambda identifier, scheme=None: None)
    result = risk.portfolio_risk([{"isin": "XX0000000000", "weight": 1}])
    assert result["status"] == "no_data"
    assert "XX0000000000" in result["missing"]


def test_portfolio_risk_coverage_counts_a_skipped_isin(monkeypatch):
    monkeypatch.setattr(
        risk.symbols_module, "resolve_symbol",
        lambda identifier, scheme=None: {"symbol": "AAPL"} if str(identifier).upper().startswith("US") else None,
    )
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: _series([100, 101, 102, 103]) if symbol == "AAPL" else [],
    )
    result = risk.portfolio_risk([
        {"isin": "US0378331005", "weight": 75},
        {"isin": "XX0000000000", "weight": 25},
    ])
    assert result["status"] == "ok"
    assert result["coverage_ratio"] == pytest.approx(0.75)
    assert "XX0000000000" in result["missing"]


@pytest.mark.parametrize("holdings", [[], [{"weight": 1}], [{"ticker": "A"}], [{"ticker": "A", "weight": "x"}]])
def test_portfolio_risk_validates(holdings):
    with pytest.raises(risk.RiskError):
        risk.portfolio_risk(holdings)


def test_portfolio_risk_excludes_a_thin_symbol_instead_of_failing(monkeypatch):
    data = {
        "A": _series([100, 101, 102, 103]),
        "B": _series([50, 50.5, 51, 51.5]),
        "THIN": [{"bar_date": "2026-02-01", "close": 9.0}],
    }
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    result = risk.portfolio_risk([
        {"ticker": "A", "weight": 40},
        {"ticker": "B", "weight": 40},
        {"ticker": "THIN", "weight": 20},
    ])
    assert result["status"] == "ok"
    assert set(result["per_asset"]) == {"A", "B"}
    assert result["excluded"] == [
        {"symbol": "THIN", "reason": "insufficient overlapping price history"}
    ]
    assert result["coverage_ratio"] == pytest.approx(0.8)


def test_portfolio_risk_reports_no_data_when_all_series_are_thin(monkeypatch):
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: [{"bar_date": "2026-01-01", "close": 10.0}],
    )
    result = risk.portfolio_risk([{"ticker": "A", "weight": 1}])
    assert result["status"] == "no_data"
    assert result["excluded"] == [
        {"symbol": "A", "reason": "insufficient overlapping price history"}
    ]


def test_portfolio_risk_reports_benchmark_provenance(monkeypatch):
    data = {
        "A": _series([100, 101, 102, 103], source="yahoo"),
        "SPY": _series([100, 100.5, 101, 101.5], source="stooq"),
    }
    monkeypatch.setattr(
        risk.prices_module, "price_series",
        lambda symbol, source=None, start=None, end=None: data.get(symbol, []),
    )
    result = risk.portfolio_risk([{"ticker": "A", "weight": 1}], benchmark="SPY")
    assert result["price_sources"] == ["yahoo"]
    assert result["benchmark"]["providers"] == ["stooq"]
