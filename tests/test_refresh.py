import pytest

from observatory import refresh


def test_refresh_approved_summarizes_both_sources(monkeypatch):
    monkeypatch.setattr(
        refresh, "backfill_approved_13f",
        lambda since, through, batch_size, execute: {
            "eligible_filings": 5, "captured_filings": 2, "remaining_filings": 3},
    )
    monkeypatch.setattr(
        refresh, "backfill_approved_f02",
        lambda since, through, batch_size, execute: {
            "eligible_filings": 8, "captured_filings": 1, "remaining_filings": 7},
    )
    result = refresh.refresh_approved(since_days=7)
    assert result["f01"] == {"eligible": 5, "captured": 2, "remaining": 3}
    assert result["f02"] == {"eligible": 8, "captured": 1, "remaining": 7}
    assert "idempotent" in result["note"]


@pytest.mark.parametrize("days", [0, 31, True, "7"])
def test_refresh_validates_since_days(days):
    with pytest.raises(ValueError, match="since_days"):
        refresh.refresh_approved(days)
