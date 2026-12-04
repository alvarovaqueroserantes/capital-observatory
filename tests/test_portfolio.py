import json

import pytest

from observatory import cli, portfolio


def test_normalize_holdings_derives_weights_from_value_and_quantity():
    holdings = [
        {"ticker": "AAA", "market_value": 600},
        {"ticker": "BBB", "quantity": 2, "price": 200},
    ]
    positions = portfolio.normalize_holdings(holdings)
    by_key = {item["key"]: item["weight"] for item in positions}
    assert by_key == {"ticker:AAA": 0.6, "ticker:BBB": 0.4}


@pytest.mark.parametrize(
    "holdings",
    [
        [],
        [{"ticker": "AAA"}],
        [{"ticker": "AAA", "weight": -1}],
        [{"ticker": "AAA", "weight": 1}, {"ticker": "AAA", "weight": 1}],
        [{"weight": 1}],
    ],
)
def test_normalize_holdings_rejects_invalid_input(holdings):
    with pytest.raises(portfolio.PortfolioInputError):
        portfolio.normalize_holdings(holdings)


def test_concentration_uses_hhi_and_effective_n():
    result = portfolio.concentration({"a": 0.5, "b": 0.25, "c": 0.25}, top_n=2)
    assert result["holdings"] == 3
    assert result["hhi"] == pytest.approx(0.375)
    assert result["effective_n"] == pytest.approx(2.6667)
    assert result["top1_weight"] == pytest.approx(0.5)
    assert result["top2_weight"] == pytest.approx(0.75)


def test_overlap_is_the_sum_of_minimum_weights():
    user = {"cusip:X": 0.5, "cusip:Y": 0.5}
    fund = {"cusip:X": 0.25, "cusip:Z": 0.75}
    result = portfolio.overlap(user, fund)
    assert result["weight_overlap"] == pytest.approx(0.25)
    assert result["coverage_ratio"] == pytest.approx(0.5)
    assert result["matched_positions"] == 1
    assert result["matched_keys"] == ["cusip:X"]
    assert result["unmatched_user_keys"] == ["cusip:Y"]


def test_analyze_portfolio_is_descriptive_and_not_a_recommendation():
    report = portfolio.analyze_portfolio(
        [{"ticker": "AAA", "weight": 1}, {"ticker": "BBB", "weight": 1}],
        fund_holdings=[{"ticker": "AAA", "weight": 1}, {"ticker": "CCC", "weight": 3}],
        fund_metadata={"cik": "1067983"},
    )
    assert report["is_recommendation"] is False
    assert "not investment advice" in report["notice"].lower()
    assert report["concentration"]["holdings"] == 2
    assert report["fund"]["overlap"]["weight_overlap"] == pytest.approx(0.25)
    assert report["fund"]["metadata"] == {"cik": "1067983"}


def test_load_holdings_file_reads_json_and_csv(tmp_path):
    json_path = tmp_path / "holdings.json"
    json_path.write_text(json.dumps([{"ticker": "AAA", "weight": 1}]), encoding="utf-8")
    assert portfolio.load_holdings_file(json_path) == [{"ticker": "AAA", "weight": 1}]

    csv_path = tmp_path / "holdings.csv"
    csv_path.write_text("ticker,weight\nAAA,1\nBBB,3\n", encoding="utf-8")
    assert portfolio.load_holdings_file(csv_path) == [
        {"ticker": "AAA", "weight": "1"},
        {"ticker": "BBB", "weight": "3"},
    ]


def test_load_holdings_file_rejects_missing_and_malformed(tmp_path):
    with pytest.raises(portfolio.PortfolioInputError):
        portfolio.load_holdings_file(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not-json", encoding="utf-8")
    with pytest.raises(portfolio.PortfolioInputError):
        portfolio.load_holdings_file(bad)


def test_fund_holdings_are_read_as_relative_weights(monkeypatch):
    rows = [
        ({"nameOfIssuer": "ALPHA", "cusip": "000000001", "value": "600"},),
        ({"nameOfIssuer": "BETA", "cusip": "000000002", "value": "200"},),
    ]

    class FakeResult:
        def fetchall(self):
            return rows

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _query, _params):
            return FakeResult()

    monkeypatch.setattr(portfolio, "connect", FakeConnection)
    loaded = portfolio.fund_holdings_from_captured_13f("1067983")
    weights = {item["key"]: item["weight"] for item in loaded["holdings"]}
    assert weights == {"cusip:000000001": 0.75, "cusip:000000002": 0.25}
    assert "not a transaction" in loaded["holdings_source"]


@pytest.mark.parametrize("cik", ["", "abc", "0"])
def test_fund_holdings_reject_invalid_cik(cik):
    with pytest.raises(portfolio.PortfolioInputError):
        portfolio.fund_holdings_from_captured_13f(cik)


def test_cli_analyze_portfolio_prints_a_descriptive_report(tmp_path, monkeypatch, capsys):
    import sys

    holdings_path = tmp_path / "holdings.json"
    holdings_path.write_text(
        json.dumps([{"ticker": "AAA", "weight": 1}, {"ticker": "BBB", "weight": 3}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys, "argv", ["capital-observatory", "analyze-portfolio", "--holdings", str(holdings_path)]
    )
    cli.main()
    report = json.loads(capsys.readouterr().out)
    assert report["is_recommendation"] is False
    assert report["concentration"]["holdings"] == 2
    assert report["concentration"]["top5_weight"] == pytest.approx(1.0)


def test_multi_manager_overlap_reports_per_manager(monkeypatch):
    def fake(cik, as_of=None):
        return {
            "cik": str(int(cik)),
            "holdings": [
                {"key": "cusip:000000001", "label": "X", "weight": 0.25},
                {"key": "cusip:000000002", "label": "Z", "weight": 0.75},
            ],
            "holdings_source": "unreviewed; a holding snapshot, not a transaction",
        }

    monkeypatch.setattr(portfolio, "fund_holdings_from_captured_13f", fake)
    report = portfolio.multi_manager_overlap(
        [{"cusip": "000000001", "weight": 1}, {"cusip": "000000002", "weight": 1}],
        ["1067983", "1350694"],
    )
    assert report["is_recommendation"] is False
    assert [item["cik"] for item in report["managers"]] == ["1067983", "1350694"]
    assert report["managers"][0]["overlap"]["weight_overlap"] == pytest.approx(0.75)


def test_multi_manager_overlap_marks_a_manager_without_a_snapshot(monkeypatch):
    def missing(cik, as_of=None):
        raise portfolio.PortfolioInputError("no captured F01 13F holdings")

    monkeypatch.setattr(portfolio, "fund_holdings_from_captured_13f", missing)
    report = portfolio.multi_manager_overlap(
        [{"cusip": "000000001", "weight": 1}], ["1067983"],
    )
    assert report["managers"][0]["status"] == "no_captured_13f"
    assert report["managers"][0]["overlap"] is None


@pytest.mark.parametrize("managers", [[], ["abc"], ["0"], ["1", "2", "3", "4", "5", "6"]])
def test_multi_manager_overlap_rejects_invalid_managers(managers):
    with pytest.raises(portfolio.PortfolioInputError):
        portfolio.multi_manager_overlap([{"cusip": "1", "weight": 1}], managers)
