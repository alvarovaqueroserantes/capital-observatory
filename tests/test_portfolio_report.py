import pytest

from observatory import portfolio_report


def test_report_without_manager_is_descriptive_and_not_a_recommendation():
    report = portfolio_report.build_report(
        [{"ticker": "AAA", "weight": 1}, {"ticker": "BBB", "weight": 3}]
    )
    assert report["is_recommendation"] is False
    assert report["concentration"]["holdings"] == 2
    assert report["concentration"]["top5_weight"] == pytest.approx(1.0)
    assert "overlap" not in report
    assert any("effective-N" in line for line in report["narrative"])
    assert isinstance(report["limitations"], list)


def test_report_with_manager_adds_overlap_and_trend(monkeypatch):
    monkeypatch.setattr(
        portfolio_report.portfolio_engine, "fund_holdings_from_captured_13f",
        lambda cik, as_of=None: {"holdings": [
            {"key": "ticker:AAA", "label": "AAA", "weight": 0.5},
            {"key": "ticker:ZZZ", "label": "ZZZ", "weight": 0.5},
        ], "holdings_source": "unreviewed"},
    )
    monkeypatch.setattr(
        portfolio_report.trends_engine, "manager_trend",
        lambda cik, as_of=None, max_filings=8, top_n=5: {
            "cik": cik, "periods": [{"period_end_at": "2026-06-30",
                                     "feature": {"positions": 2, "effective_n": 2.0, "top5_weight": 1.0}}],
        },
    )
    report = portfolio_report.build_report(
        [{"ticker": "AAA", "weight": 1}, {"ticker": "BBB", "weight": 1}], cik="1067983"
    )
    assert report["overlap"]["weight_overlap"] == pytest.approx(0.5)
    assert report["manager_trend"]["periods"][0]["period_end_at"] == "2026-06-30"
    assert any("Overlap with the captured 13F" in line for line in report["narrative"])


def test_report_handles_missing_13f_gracefully(monkeypatch):
    def boom(cik, as_of=None):
        raise portfolio_report.portfolio_engine.PortfolioInputError("none")

    monkeypatch.setattr(portfolio_report.portfolio_engine, "fund_holdings_from_captured_13f", boom)
    monkeypatch.setattr(
        portfolio_report.trends_engine, "manager_trend",
        lambda cik, as_of=None, max_filings=8, top_n=5: {"cik": cik, "periods": []},
    )
    report = portfolio_report.build_report([{"ticker": "AAA", "weight": 1}], cik="1067983")
    assert report["overlap"] is None
    assert any("No captured 13F holdings" in line for line in report["narrative"])
