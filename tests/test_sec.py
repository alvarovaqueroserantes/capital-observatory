import pytest
from io import BytesIO

from observatory import sec
from observatory.sec import company_filings, recent_filings


def test_form_4_discovery_keeps_filing_identity_and_time():
    submissions = {"cik": "320193", "filings": {"recent": {
        "accessionNumber": ["0000320193-26-000001"],
        "form": ["4"], "primaryDocument": ["ownership.xml"],
        "filingDate": ["2026-10-01"], "reportDate": ["2026-09-30"],
        "acceptanceDateTime": ["2026-10-01T16:02:00.000Z"],
    }}}
    rows = recent_filings(submissions, "F02")
    assert len(rows) == 1
    assert rows[0]["accession"] == "0000320193-26-000001"
    assert rows[0]["accepted"] == "2026-10-01T16:02:00.000Z"
    assert rows[0]["url"].endswith("/000032019326000001/ownership.xml")


def test_rejects_unsafe_primary_document():
    submissions = {"cik": "320193", "filings": {"recent": {
        "accessionNumber": ["0000320193-26-000001"],
        "form": ["4"], "primaryDocument": ["../ownership.xml"],
        "filingDate": ["2026-10-01"], "reportDate": ["2026-09-30"],
        "acceptanceDateTime": ["2026-10-01T16:02:00.000Z"],
    }}}
    try:
        recent_filings(submissions, "F02")
    except ValueError:
        pass
    else:
        raise AssertionError("unsafe primary document accepted")


def _submissions_row(cik, accession, filed, form="13F-HR", period="2026-06-30"):
    return {
        "cik": str(cik),
        "filings": {"recent": {
            "accessionNumber": [accession], "form": [form],
            "primaryDocument": ["primary.xml"], "filingDate": [filed],
            "reportDate": [period], "acceptanceDateTime": [f"{filed}T12:00:00.000Z"],
        }},
    }


def test_company_filings_merges_relevant_sec_archive_shards(monkeypatch):
    submissions = _submissions_row(320, "0000000320-26-000002", "2026-08-01")
    submissions["filings"]["files"] = [{
        "name": "CIK0000000320-submissions-001.json",
        "filingFrom": "2013-01-01", "filingTo": "2019-12-31",
    }]
    archive = {
        "accessionNumber": ["0000000320-19-000001"], "form": ["13F-HR/A"],
        "primaryDocument": ["amendment.xml"], "filingDate": ["2019-06-01"],
        "reportDate": ["2019-03-31"], "acceptanceDateTime": ["2019-06-01T10:00:00.000Z"],
    }
    calls = []

    def fake_fetch_json(url):
        calls.append(url)
        return archive

    monkeypatch.setattr(sec, "fetch_json", fake_fetch_json)
    rows = company_filings(submissions, "F01", "2019-01-01", "2026-12-31")

    assert [row["accession"] for row in rows] == [
        "0000000320-19-000001", "0000000320-26-000002"
    ]
    assert rows[0]["form"] == "13F-HR/A"
    assert calls == ["https://data.sec.gov/submissions/CIK0000000320-submissions-001.json"]


def test_company_filings_ignores_malformed_primary_docs_outside_requested_window(monkeypatch):
    submissions = _submissions_row(320, "0000000320-26-000002", "2026-08-01")
    submissions["filings"]["files"] = [{
        "name": "CIK0000000320-submissions-001.json",
        "filingFrom": "2000-01-01", "filingTo": "2019-12-31",
    }]
    archive = {
        "accessionNumber": ["0000000320-00-000001", "0000000320-19-000001"],
        "form": ["13F-HR", "13F-HR"], "primaryDocument": ["", "primary.xml"],
        "filingDate": ["2000-05-15", "2019-06-01"],
        "reportDate": ["2000-03-31", "2019-03-31"],
        "acceptanceDateTime": ["2000-05-15T10:00:00.000Z", "2019-06-01T10:00:00.000Z"],
    }
    monkeypatch.setattr(sec, "fetch_json", lambda _url: archive)

    rows = company_filings(submissions, "F01", "2013-07-01", "2026-12-31")

    assert [row["accession"] for row in rows] == [
        "0000000320-19-000001", "0000000320-26-000002"
    ]


def test_company_filings_skips_archive_shards_outside_requested_window(monkeypatch):
    submissions = _submissions_row(320, "0000000320-26-000002", "2026-08-01")
    submissions["filings"]["files"] = [{
        "name": "CIK0000000320-submissions-001.json",
        "filingFrom": "2010-01-01", "filingTo": "2012-12-31",
    }]
    calls = []
    monkeypatch.setattr(sec, "fetch_json", lambda url: calls.append(url))

    rows = company_filings(submissions, "F01", "2013-07-01", "2026-12-31")

    assert [row["accession"] for row in rows] == ["0000000320-26-000002"]
    assert calls == []


def test_company_filings_rejects_untrusted_archive_filename():
    submissions = _submissions_row(320, "0000000320-26-000002", "2026-08-01")
    submissions["filings"]["files"] = [{
        "name": "../other-cik.json", "filingFrom": "2010-01-01", "filingTo": "2012-12-31",
    }]

    with pytest.raises(ValueError, match="filename is unsafe"):
        company_filings(submissions, "F01")


def test_sec_fetches_are_spaced_below_the_published_rate_limit(monkeypatch):
    clock = [1.0]
    waits = []
    requests = []

    class Response(BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    monkeypatch.setenv("SEC_USER_AGENT", "Capital Observatory contact test@example.com")
    monkeypatch.setattr(sec, "_LAST_SEC_REQUEST_AT", 0.0)
    monkeypatch.setattr(sec, "monotonic", lambda: clock[0])

    def fake_sleep(seconds):
        waits.append(seconds)
        clock[0] += seconds

    def fake_urlopen(request, timeout):
        requests.append((request.full_url, timeout))
        return Response(b"ok")

    monkeypatch.setattr(sec, "sleep", fake_sleep)
    monkeypatch.setattr(sec, "urlopen", fake_urlopen)

    assert sec.fetch_bytes("https://data.sec.gov/first") == b"ok"
    assert sec.fetch_bytes("https://data.sec.gov/second") == b"ok"

    assert waits == [sec.SEC_REQUEST_INTERVAL_SECONDS]
    assert len(requests) == 2
