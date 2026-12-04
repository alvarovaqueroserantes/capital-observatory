import pytest

from observatory import reconciliation

VERSIONS = [
    (1, "0000919574-25-001652", "https://www.sec.gov/x", "a" * 64,
     "text/plain", "2025-02-25", "second", "2025-02-26", "minute_proxy",
     "2025-02-24", "sec-form4-xml-0.3.0", None),
]
COUNTS = [
    ("filing_metadata", "sec-form4-xml-0.3.0", 1, 1),
    ("transaction_record", "sec-form4-xml-0.3.0", 2, 0),
    ("holding_record", "sec-form4-xml-0.3.0", 7, 5),
]
FLAGS = [("unreviewed_sample", 10), ("parser_mismatch", 2)]
DECISIONS = [("approved", "operator", "checked vs original", "2026-10-05T00:00:00Z")]


class FakeResult:
    def __init__(self, rows=()):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class FakeConnection:
    def __init__(self):
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))
        text = query.strip()
        if text.startswith("SELECT dv.document_version_id"):
            return FakeResult(VERSIONS)
        if text.startswith("SELECT o.field_name"):
            return FakeResult(COUNTS)
        if text.startswith("SELECT flag"):
            return FakeResult(FLAGS)
        if text.startswith("SELECT rd.review_status"):
            return FakeResult(DECISIONS)
        return FakeResult()


def _patch(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(reconciliation, "connect", lambda: conn)
    return conn


def test_reconcile_reports_versions_counts_flags_and_checklist(monkeypatch):
    conn = _patch(monkeypatch)
    report = reconciliation.reconcile("F02", "0000919574-25-001652")

    assert report["accession"] == "0000919574-25-001652"
    assert report["versions"][0]["sha256"] == "a" * 64
    assert report["observations"]["total"] == 10
    assert report["observations"]["transaction_rows"] == 2
    assert report["observations"]["holding_rows"] == 7
    assert report["flags"] == {"unreviewed_sample": 10, "parser_mismatch": 2}
    assert report["amendment_lineage_present"] is False

    states = {item["item"]: item["state"] for item in report["checklist"]}
    assert states["original stored with SHA-256"] == "pass"
    assert states["filing and public times recorded"] == "pass"
    assert states["approved review decision recorded"] == "pass"
    assert states["no parser mismatches"] == "attention"
    assert states["amendment lineage recorded"] == "not_applicable"
    assert states["no unreviewed observations"] == "pending"
    # Query is bounded to the requested accession.
    assert conn.executed[0][1] == ("F02", "0000919574-25-001652", "0000919574-25-001652:%")


def test_reconcile_requires_time_recorded_and_no_decision(monkeypatch):
    conn = _patch(monkeypatch)

    def handler(query, params=None):
        text = query.strip()
        if text.startswith("SELECT dv.document_version_id"):
            return FakeResult([(1, "acc", "u", "b" * 64, "text/plain", None, "unknown",
                                 "2025-02-26", "minute_proxy", None, "p", None)])
        if text.startswith("SELECT o.field_name"):
            return FakeResult([("filing_metadata", "p", 1, 0)])
        if text.startswith("SELECT flag"):
            return FakeResult([("unreviewed_sample", 1)])
        return FakeResult([])

    conn.execute = handler
    report = reconciliation.reconcile("F01", "0000919574-25-001652")
    states = {item["item"]: item["state"] for item in report["checklist"]}
    assert states["filing and public times recorded"] == "pending"
    assert states["approved review decision recorded"] == "pending"
    assert states["no parser mismatches"] == "pass"


@pytest.mark.parametrize(
    ("source_id", "accession", "message"),
    [
        ("F03", "0000919574-25-001652", "source_id must be F01 or F02"),
        ("F01", "bad", "SEC format"),
    ],
)
def test_reconcile_validates_input(source_id, accession, message):
    with pytest.raises(ValueError, match=message):
        reconciliation.reconcile(source_id, accession)
