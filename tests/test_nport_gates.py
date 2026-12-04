import pytest

from observatory.sources import nport_gates

GOOD = {
    "fund": {"series_name": "Fund", "series_id": "S1", "class_id": "C1"},
    "holdings_count": 2,
    "holdings": [
        {"name": "A", "cusip": "1", "pct_value": 60.0, "value_usd": 60},
        {"name": "B", "cusip": "2", "pct_value": 40.0, "value_usd": 40},
    ],
}

BAD = {
    "fund": {"series_name": "Fund"},
    "holdings_count": 3,
    "holdings": [
        {"name": "", "pct_value": 50.0},
        {"name": "B", "cusip": "2", "pct_value": -5.0, "value_usd": -5},
        {"name": "C", "pct_value": None, "value_usd": None},
    ],
}

FILING = {"accession": "a", "report_date": "2026-06-30", "filing_date": "2026-08-01"}


def test_field_quality_clean_schedule():
    result = nport_gates.check_field_quality(GOOD)
    assert result["clean"] is True
    assert result["metrics"]["pct_within_tolerance"] is True


def test_field_quality_flags_problems_and_reports_metrics():
    result = nport_gates.check_field_quality(BAD)
    assert result["clean"] is False
    assert result["problems"]["missing_name"] == 1
    assert result["problems"]["missing_identifier"] == 2
    assert result["problems"]["missing_value"] == 1
    # Negatives are legitimate (shorts/derivatives) and reported as a metric.
    assert result["metrics"]["negative_values"] == 1
    assert result["metrics"]["pct_within_tolerance"] is False


def test_temporal_detects_delay_and_missing_period():
    assert nport_gates.check_temporal(FILING)["filing_after_period"] is True
    assert nport_gates.check_temporal({"report_date": None})["report_period_present"] is False


def test_identity_reports_ids_and_ratio():
    good = nport_gates.check_identity(GOOD)
    assert good["series_id"] is True
    assert good["holdings_with_identifier_ratio"] == pytest.approx(1.0)
    bad = nport_gates.check_identity(BAD)
    assert bad["series_id"] is False
    assert bad["holdings_with_identifier_ratio"] == pytest.approx(1 / 3, abs=1e-4)


def test_summarize_aggregates_without_claiming_a_gate():
    summary = nport_gates.summarize([
        nport_gates.evaluate_fund(GOOD, FILING),
        nport_gates.evaluate_fund(BAD, FILING),
    ])
    assert summary["funds"] == 2
    assert summary["G2_field_quality"]["ok"] is False
    assert summary["G4_identity"]["funds_missing_series_id"] == 1
    assert "never inferred" in summary["note"]


def test_field_quality_rejects_empty_holdings():
    with pytest.raises(nport_gates.GateEvidenceError):
        nport_gates.check_field_quality({"holdings": []})


EQUITY = {"fund": {"series_name": "Equity"}, "holdings": [
    {"name": "A", "cusip": "1", "pct_value": 80.0, "asset_category": "EC"},
    {"name": "B", "cusip": "2", "pct_value": 20.0, "asset_category": "EC"},
]}
BOND = {"fund": {"series_name": "Bond"}, "holdings": [
    {"name": "A", "cusip": "1", "pct_value": 100.0, "asset_category": "DBT"},
    {"name": "B", "cusip": "2", "pct_value": -10.0, "value_usd": -10, "asset_category": "DE"},
]}


def test_classify_fund_detects_dominant_category_and_leverage():
    equity = nport_gates.classify_fund(EQUITY)
    assert equity["dominant_asset_category"] == "EC"
    assert equity["has_negatives"] is False
    bond = nport_gates.classify_fund(BOND)
    assert bond["dominant_asset_category"] == "DBT"
    assert bond["has_negatives"] is True
    assert bond["uses_leverage"] is True


def test_stratified_summary_groups_by_category():
    per_fund = [
        {**nport_gates.evaluate_fund(EQUITY, FILING), "classification": nport_gates.classify_fund(EQUITY)},
        {**nport_gates.evaluate_fund(BOND, FILING), "classification": nport_gates.classify_fund(BOND)},
    ]
    summary = nport_gates.stratified_summary(per_fund)
    assert summary["category_count"] == 2
    assert summary["categories"]["EC"]["funds"] == 1
    assert summary["categories"]["DBT"]["funds"] == 1
    assert summary["base"]["funds"] == 2


def test_nport_gate_report_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(
        cmd.nport, "search_fund_ciks",
        lambda query, limit: {"candidates": [{"cik": "1"}, {"cik": "2"}]},
    )
    monkeypatch.setattr(cmd.nport, "latest_fund_schedule", lambda cik: {"parsed": EQUITY, "filing": FILING})

    class Args:
        command = "nport-gate-report"
        query = "equity"
        sample = 5
        tolerance = 1.0

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "gate_report"
    assert result["sample"] == 2
    assert result["summary"]["G2_field_quality"]["ok"] is True
    assert result["stratified"]["category_count"] == 1


def test_nport_gate_check_command(monkeypatch):
    from observatory.commands import nport as cmd

    monkeypatch.setattr(
        cmd.nport, "latest_fund_schedule",
        lambda cik: {"parsed": GOOD, "filing": FILING},
    )
    monkeypatch.setattr(
        cmd.nport_gates, "evaluate_fund",
        lambda parsed, filing, tolerance=1.0: {"series_name": "Fund"},
    )
    monkeypatch.setattr(
        cmd.nport_gates, "summarize", lambda per_fund: {"G2_field_quality": {"ok": True}}
    )

    class Args:
        command = "nport-gate-check"
        cik = "12345"
        tolerance = 1.0

    result = cmd.run(Args(), parser=None)
    assert result["status"] == "gate_check"
    assert result["funds_evaluated"] == 1
    assert result["summary"]["G2_field_quality"]["ok"] is True
