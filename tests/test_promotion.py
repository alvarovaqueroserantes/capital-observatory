from datetime import datetime, timezone

import pytest

from observatory import promotion

PLAN_ROW = (
    "0000919574-25-001652", "https://www.sec.gov/x", 19, "a" * 64,
    datetime(2025, 2, 26, 0, 48, 58, tzinfo=timezone.utc),
    datetime(2025, 2, 24, tzinfo=timezone.utc),
    77, "/ownershipDocument/nonDerivativeTable/nonDerivativeTransaction[1]",
    "transaction_record",
    {"transactionDate": {"value": "2025-02-24"}, "shares": {"value": "100"}},
    "sec-form4-xml-0.3.0",
)


class FakeResult:
    def __init__(self, rows=(), row=None):
        self._rows = rows
        self._row = row

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, plan_rows=(PLAN_ROW,), event_row=(101,), version_row=(201,), batch_rows=()):
        self.plan_rows = list(plan_rows)
        self.event_row = event_row
        self.version_row = version_row
        self.batch_rows = list(batch_rows)
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        text = query.strip()
        if text.startswith("SELECT d.source_id"):
            return FakeResult(rows=self.batch_rows)
        if text.startswith("SELECT d.native_id"):
            return FakeResult(rows=self.plan_rows)
        if text.startswith("INSERT INTO economic_event"):
            return FakeResult(row=self.event_row)
        if text.startswith("INSERT INTO event_version"):
            return FakeResult(row=self.version_row)
        return FakeResult()


def test_economic_date_prefers_transaction_over_expiration():
    parsed = {"expirationDate": {"value": "2028-01-20"}, "transactionDate": {"value": "2026-06-16"}}
    assert promotion.economic_date(parsed) == datetime(2026, 6, 16, tzinfo=timezone.utc)


def test_economic_date_falls_back_to_period_of_report():
    parsed = {"periodOfReport": "2026-06-30", "otherDate": "2001-01-01"}
    assert promotion.economic_date(parsed) == datetime(2026, 6, 30, tzinfo=timezone.utc)


def test_economic_date_falls_back_to_generic_date():
    assert promotion.economic_date({"exerciseDate": {"value": "2020-02-02"}}) == datetime(
        2020, 2, 2, tzinfo=timezone.utc
    )
    assert promotion.economic_date({"foo": 1}) is None


def test_first_iso_date_finds_nested_transaction_date():
    parsed = {"a": {"nested": {"transactionDate": {"value": "2025-02-24"}}}}
    assert promotion._first_iso_date(parsed) == datetime(2025, 2, 24, tzinfo=timezone.utc)
    assert promotion._first_iso_date({"nope": 1}) is None


def test_promotion_plan_summarizes_kinds(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(promotion, "connect", lambda: conn)
    plan = promotion.promotion_plan("F02", "0000919574-25-001652")
    assert plan["total"] == 1
    assert plan["counts_by_kind"] == {"insider_transaction": 1}
    assert plan["items"][0]["event_kind"] == "insider_transaction"
    assert "idempotent" in plan["note"]


def test_promote_requires_an_approved_decision_and_reviewer(monkeypatch):
    monkeypatch.setattr(promotion, "connect", lambda: FakeConnection(plan_rows=()))
    with pytest.raises(promotion.PromotionError, match="reviewer"):
        promotion.promote("F02", "0000919574-25-001652", "  ")
    result = promotion.promote("F02", "0000919574-25-001652", "operator")
    assert result["promoted"] == 0


def test_promote_writes_event_version_and_evidence(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(promotion, "connect", lambda: conn)
    result = promotion.promote("F02", "0000919574-25-001652", "operator")

    assert result["promoted"] == 1
    assert result["events"][0]["event_id"] == 101
    kinds = [query.strip().split()[0] for query, _ in conn.executed]
    assert "INSERT" in kinds
    event_query, event_params = next(
        (q, p) for q, p in conn.executed if q.strip().startswith("INSERT INTO economic_event")
    )
    assert event_params[0] == (
        "F02:0000919574-25-001652:"
        "/ownershipDocument/nonDerivativeTable/nonDerivativeTransaction[1]:transaction_record"
    )
    assert event_params[1] == "insider_transaction"
    version_query, version_params = next(
        (q, p) for q, p in conn.executed if q.strip().startswith("INSERT INTO event_version")
    )
    assert version_params[0] == 101
    assert '"reviewer": "operator"' in version_params[2]


def test_promote_is_idempotent_when_the_event_already_exists(monkeypatch):
    conn = FakeConnection(event_row=None)
    monkeypatch.setattr(promotion, "connect", lambda: conn)
    result = promotion.promote("F02", "0000919574-25-001652", "operator")
    assert result["promoted"] == 0
    assert result["skipped_existing"] == 1


@pytest.mark.parametrize(
    ("source_id", "accession", "message"),
    [("F03", "0000919574-25-001652", "source_id must be F01 or F02"),
     ("F02", "bad", "SEC format")],
)
def test_promotion_validates_input(source_id, accession, message):
    with pytest.raises(promotion.PromotionError, match=message):
        promotion.promotion_plan(source_id, accession)


BATCH_ROW = ("F02", "0000919574-25-001652", "https://www.sec.gov/x", 19, "a" * 64,
             datetime(2025, 2, 26, 0, 48, 58, tzinfo=timezone.utc),
             datetime(2025, 2, 24, tzinfo=timezone.utc), 77,
             "/ownershipDocument/nonDerivativeTable/nonDerivativeTransaction[1]",
             "transaction_record", {"transactionDate": {"value": "2025-02-24"}},
             "sec-form4-xml-0.3.0")


def test_batch_promote_promotes_planned_items(monkeypatch):
    conn = FakeConnection(batch_rows=[BATCH_ROW])
    monkeypatch.setattr(promotion, "connect", lambda: conn)
    result = promotion.batch_promote()
    assert result["planned"] == 1
    assert result["promoted"] == 1
    assert result["by_kind"] == {"insider_transaction": 1}


@pytest.mark.parametrize("sources", [("F03",), ()])
def test_batch_promote_validates_sources(sources):
    with pytest.raises(promotion.PromotionError, match="source_ids"):
        promotion.batch_promote(sources)


def test_batch_promote_requires_reviewer():
    with pytest.raises(promotion.PromotionError, match="reviewer"):
        promotion.batch_promote(reviewer=" ")
