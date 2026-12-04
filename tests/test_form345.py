from datetime import date
import hashlib

import pytest

from observatory import form345


SUBMISSION = b"""<SEC-DOCUMENT>sample.txt
<XML>
<ownershipDocument>
  <documentType>3</documentType>
  <periodOfReport>2025-01-01</periodOfReport>
  <issuer><issuerCik>0001067983</issuerCik><issuerName>Example Inc</issuerName></issuer>
  <reportingOwner><reportingOwnerId><rptOwnerCik>0000000001</rptOwnerCik></reportingOwnerId></reportingOwner>
  <nonDerivativeTable><nonDerivativeHolding>
    <securityTitle><value>Common Stock</value></securityTitle>
    <postTransactionAmounts><sharesOwnedFollowingTransaction><value>5</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
  </nonDerivativeHolding></nonDerivativeTable>
</ownershipDocument>
</XML>
</SEC-DOCUMENT>"""


def _filing(accession, form, filed="2025-02-14", accepted="2025-02-14T12:00:00.000Z"):
    return {
        "accession": accession,
        "form": form,
        "filing_date": filed,
        "report_date": "2025-01-01",
        "accepted": accepted,
        "url": "https://www.sec.gov/Archives/edgar/data/1067983/primary.xml",
    }


def test_history_dry_run_is_bounded_to_approved_issuers_and_resume_safe(monkeypatch):
    rows = [
        _filing("0001067983-25-000001", "3"),
        _filing("0001067983-25-000002", "4", filed="2025-02-15"),
        _filing("0001318605-25-000001", "4/A", filed="2025-02-16"),
    ]
    monkeypatch.setattr(
        form345, "fetch_json",
        lambda url: {"cik": int(url.rsplit("CIK", 1)[1].split(".json", 1)[0])},
    )
    monkeypatch.setattr(
        form345, "company_filings",
        lambda submissions, source, _start, _end: [
            row for row in rows
            if source == "F02" and row["accession"].startswith(f"{submissions['cik']:010d}-")
        ],
    )
    monkeypatch.setattr(form345, "_captured_f02_accessions", lambda: {rows[0]["accession"]})
    monkeypatch.setattr(form345, "_scope_excluded_f02_accessions", lambda: set())
    monkeypatch.setattr(
        form345, "_capture_form345_filing",
        lambda *_args: pytest.fail("dry run must not fetch or store originals"),
    )

    result = form345.backfill_approved_f02(date(2011, 10, 4), date(2026, 10, 4), batch_size=1)

    assert result["status"] == "sample_only"
    assert result["mode"] == "dry_run"
    assert result["eligible_filings"] == 3
    assert result["already_captured"] == 1
    assert result["selected_filings"] == 1
    assert result["remaining_filings"] == 2
    assert result["resume_safe"] is True
    assert result["approved_issuers"] == [
        {"cik": "0001067983", "name": "Berkshire Hathaway"},
        {"cik": "0001318605", "name": "Tesla"},
    ]
    assert result["planned_accession_sample"][0]["accession"] == rows[1]["accession"]


def test_history_dry_run_can_execute_only_the_requested_pending_batch(monkeypatch):
    rows = [_filing("0001067983-25-000001", "3"), _filing("0001318605-25-000001", "5")]
    monkeypatch.setattr(
        form345, "fetch_json",
        lambda url: {"cik": int(url.rsplit("CIK", 1)[1].split(".json", 1)[0])},
    )
    monkeypatch.setattr(
        form345, "company_filings",
        lambda submissions, _source, _start, _end: [
            row for row in rows if row["accession"].startswith(f"{submissions['cik']:010d}-")
        ],
    )
    monkeypatch.setattr(form345, "_captured_f02_accessions", lambda: set())
    monkeypatch.setattr(form345, "_scope_excluded_f02_accessions", lambda: set())
    captured = []
    status_updates = []

    def capture(cik, filing):
        captured.append((cik, filing["accession"]))
        return {"form": filing["form"], "issuer": filing["cik"], "observations": 2}

    monkeypatch.setattr(form345, "_capture_form345_filing", capture)
    monkeypatch.setattr(
        form345, "_set_f02_batch_status",
        lambda captured_count, excluded_count: status_updates.append((captured_count, excluded_count)),
    )

    result = form345.backfill_approved_f02(
        date(2011, 10, 4), date(2026, 10, 4), batch_size=1, execute=True
    )

    assert len(captured) == 1
    assert result["captured_filings"] == 1
    assert result["remaining_filings"] == 1
    assert result["captured_observations"] == 2
    assert status_updates == [(1, 0)]


def test_scope_exclusions_are_counted_as_processed_for_resume(monkeypatch):
    class Result:
        def __init__(self, rows):
            self.rows = rows

        def fetchall(self):
            return self.rows

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query):
            if "scope_excluded" in query:
                return Result([("scope_excluded: accession=0001067983-12-034392; index_cik=0001067983; xml_issuer_cik=0000216539",)])
            return Result([("0001067983-25-000001",)])

    monkeypatch.setattr(form345, "connect", FakeConnection)

    assert form345._captured_f02_accessions() == {
        "0001067983-25-000001", "0001067983-12-034392"
    }


@pytest.mark.parametrize(
    "start,end,batch,message",
    [
        (date(2005, 12, 31), date(2026, 10, 4), 1, "before 2006"),
        (date(2011, 10, 4), date(2027, 1, 1), 1, "future"),
        (date(2012, 1, 1), date(2011, 1, 1), 1, "must not be later"),
        (date(2011, 10, 4), date(2026, 10, 4), 2001, "between 1 and 2000"),
    ],
)
def test_history_validates_date_window_and_batch_size(start, end, batch, message):
    with pytest.raises(ValueError, match=message):
        form345.backfill_approved_f02(start, end, batch_size=batch)


def test_capture_preserves_original_hash_proxy_times_and_unreviewed_rows(monkeypatch):
    stored = {}
    rows_inserted = []
    queries = []
    finishes = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=None):
            if query.lstrip().startswith("INSERT INTO observation"):
                queries.append(query)
                rows_inserted.append(params)

    monkeypatch.setattr(form345, "begin_run", lambda *_args: 7)
    monkeypatch.setattr(form345, "finish_run", lambda *args, **kwargs: finishes.append((args, kwargs)))
    monkeypatch.setattr(form345, "fetch_bytes", lambda *_args: SUBMISSION)
    monkeypatch.setattr(
        form345, "store_document",
        lambda **kwargs: stored.update(kwargs) or (11, True),
    )
    monkeypatch.setattr(form345, "connect", FakeConnection)

    filing = _filing("0001067983-25-000001", "3")
    result = form345._capture_form345_filing(1067983, filing)

    assert stored["native_id"] == filing["accession"]
    assert stored["url"].endswith("/000106798325000001/0001067983-25-000001.txt")
    assert stored["public_at"].isoformat() == "2025-02-14T12:01:00+00:00"
    assert stored["precision"] == "acceptance_plus_one_minute_proxy"
    assert stored["filed_time_precision"] == "filing_date_only"
    assert stored["period_end_at"].isoformat() == "2025-01-01T00:00:00+00:00"
    assert rows_inserted and all("unreviewed_sample" in query for query in queries)
    assert result["sha256"] == hashlib.sha256(SUBMISSION).hexdigest()
    assert "error" not in finishes[0][1]


def test_capture_rejects_xml_from_a_different_issuer_and_records_failure(monkeypatch):
    queries = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=None):
            queries.append((query, params))

    wrong_issuer = SUBMISSION.replace(b"0001067983", b"0001318605")
    monkeypatch.setattr(form345, "begin_run", lambda *_args: 8)
    monkeypatch.setattr(form345, "finish_run", lambda *_args, **_kwargs: pytest.fail("scope mismatch is a durable skip"))
    monkeypatch.setattr(form345, "fetch_bytes", lambda *_args: wrong_issuer)
    monkeypatch.setattr(form345, "store_document", lambda **_kwargs: pytest.fail("must validate before storing"))
    monkeypatch.setattr(form345, "connect", FakeConnection)

    result = form345._capture_form345_filing(1067983, _filing("0001067983-25-000001", "3"))

    assert result["status"] == "scope_excluded"
    assert result["xml_issuer_cik"] == "0001318605"
    assert any("status='skipped'" in query for query, _params in queries)
    assert any(
        any(isinstance(value, str) and "scope_excluded: accession=0001067983-25-000001" in value
            for value in params)
        for _query, params in queries if params
    )


def test_capture_rejects_xml_when_issuer_cik_is_missing(monkeypatch):
    finished = []
    submission = SUBMISSION.replace(
        b"<issuerCik>0001067983</issuerCik>", b""
    )
    monkeypatch.setattr(form345, "begin_run", lambda *_args: 9)
    monkeypatch.setattr(form345, "finish_run", lambda *args, **kwargs: finished.append((args, kwargs)))
    monkeypatch.setattr(form345, "fetch_bytes", lambda *_args: submission)
    monkeypatch.setattr(
        form345, "store_document",
        lambda **_kwargs: pytest.fail("must reject a filing with no issuer CIK before storing"),
    )

    with pytest.raises(ValueError, match="issuer CIK is missing or invalid"):
        form345._capture_form345_filing(1067983, _filing("0001067983-25-000001", "3"))

    assert finished[0][1]["error"] == "ValueError: SEC XML issuer CIK is missing or invalid"
